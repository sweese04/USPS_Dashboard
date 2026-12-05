"""The app factory: builds the data layer, the stores and the Dash app, and wires them together.

Start-up order matters and is spelled out in `create_app`:
1. data: the version store and a read-only DuckDB connection on the live version;
2. stores: users (SQLite), activity log (SQLite), change requests (SQLite);
3. HTTP hardening first, then sign-in, so refused requests never reach Dash;
4. pages, each with its layout and callbacks gated by the page's PERMISSION;
5. a cache warm-up so the first visitor doesn't wait.

Server-side state lives on objects made here and kept in `app.server.extensions`
(see dashboard/state.py), never in module globals.
"""
from __future__ import annotations

import atexit
import logging
import tempfile
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Optional

import dash
import duckdb
from dash import Dash, html
from flask import Response, redirect, request

from ai import guard
from auth.audit import AuditLog, attach_text_log
from auth.users import UserStore
from dashboard import auth, google_auth, privacy, security, sources_view, theme, viewer_route  # noqa: F401  (theme registers the Plotly template)
from dashboard.config import DATA_DIR, Settings, settings as default_settings
from dashboard.layout import build_shell, register_shell_callbacks
from dashboard.pages import PAGES, required_permission
from dashboard.assistant import ProposalStore
from models.publishing import DataService, start_history
from models.repository import AnalyticsRepository, HdsFilters
from models.documents import DocumentStore
from models.library import LibraryStore
from models.dashboard_layout import LayoutStore
from models.insights import InsightService
from models.retention import prune_uploads
from models.sources import SourceLibrary
from models.requests import RequestStore
from models.schema import ensure_schema
from utils.db import DuckDBManager, QueryCache
from utils.mock_data import seed_mock_database, write_mock_pdfs
from utils.versions import DataVersions

logger = logging.getLogger(__name__)
PACKAGE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class DataPaths:
    """Where the data files live: real data/ paths, or a throwaway temp folder in mock mode."""
    base: Path        # version 0: the extracted data (a seeded throwaway file in mock mode)
    versions: Path    # published versions
    workspace: Path   # change requests
    uploads: Path     # copies of uploaded spreadsheets
    pdfs: Path        # the report PDFs the data came from (stand-ins written at start-up in mock mode)


def data_paths(cfg: Settings) -> DataPaths:
    """The data file locations for `cfg` (the *_DIR / *_PATH settings override the defaults)."""
    if cfg.use_mock_db:
        home = Path(tempfile.mkdtemp(prefix="cx-mock-"))
        base = home / "mock.duckdb"
    else:
        home, base = DATA_DIR, Path(cfg.database_path)
    return DataPaths(
        base=base,
        versions=Path(cfg.versions_dir or home / "versions"),
        workspace=Path(cfg.workspace_db_path or home / "workspace.db"),
        uploads=Path(cfg.uploads_dir or home / "uploads"),
        pdfs=home / "pdf" if cfg.use_mock_db else Path(cfg.source_pdf_dir),
    )


def create_data(cfg: Settings) -> tuple[DuckDBManager, DataVersions, DataPaths]:
    """The version store, started if new, and the database opened on its live version (read-only)."""
    paths = data_paths(cfg)
    versions = DataVersions(paths.base, paths.versions, keep=cfg.versions_keep)
    if not versions.numbers():
        if cfg.use_mock_db:
            with duckdb.connect(str(paths.base)) as conn:
                seed_mock_database(conn)
                write_mock_pdfs(conn, paths.pdfs)
        elif not paths.base.exists():
            paths.base.parent.mkdir(parents=True, exist_ok=True)
            with duckdb.connect(str(paths.base)) as conn:
                ensure_schema(conn)  # empty tables: there's no extracted data yet
        start_history(versions)
    versions.prune()  # DATA_VERSIONS_KEEP may have been lowered since the last run
    cache = QueryCache(max_entries=cfg.cache_max_entries, ttl_seconds=cfg.cache_ttl_seconds)
    db = DuckDBManager(versions.current().path, read_only=True, threads=cfg.duckdb_threads, memory_limit=cfg.duckdb_memory_limit, cache=cache)
    return db, versions, paths


def create_db(cfg: Settings) -> DuckDBManager:
    """Just the database manager (for scripts and tests that don't need the version store)."""
    return create_data(cfg)[0]


def warm_cache(repo: AnalyticsRepository) -> None:
    """Fill the query cache for every page's default view, so the first visitor doesn't wait on it.

    Uses the shell's fixed, empty filter state (every report and year: there are no filter
    controls any more), so the cache keys match the callbacks exactly.
    """
    started = time.perf_counter()
    try:
        filters = HdsFilters.from_state({})  # what every page callback gets from the shell's empty filter store
        for page in PAGES:
            if hasattr(page, "warm"):
                page.warm(repo, filters)
    except Exception:  # a cold cache only costs speed, never boot
        logger.exception("Cache warm-up failed")
        return
    logger.info("Cache warmed in %.0f ms", 1000 * (time.perf_counter() - started))


def install_router_check(server) -> None:
    """Answer a hand-made call to Dash's page router (the `_pages_content` callback, Dash's own code) whose address isn't
    text with "no change", instead of letting Dash fail with a 500: the router only ever gets a pathname starting with "/"
    and a query string (or nothing) from the browser's address bar."""

    @server.before_request
    def calm_router():
        """A router update whose pathname or search isn't what an address bar sends -> 204 (nothing changes)."""
        if request.method != "POST" or not request.path.endswith("/_dash-update-component"):
            return None
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not str(body.get("output", "")).startswith(".._pages_content.children"):
            return None
        values = {i.get("property"): i.get("value") for i in body.get("inputs") or [] if isinstance(i, dict)}
        path, search = values.get("pathname"), values.get("search")
        if isinstance(path, str) and path.startswith("/") and (search is None or isinstance(search, str)):
            return None
        return Response(status=204)


def install_moved_pages(server) -> None:
    """Redirect the addresses of pages that were merged into another (a page's MOVED_FROM) to their new address
    (`page.moved_to`), so bookmarks and old links keep working. Runs after sign-in is checked: signed out, the visitor
    signs in first and then lands here."""
    moved = {old: page for page in PAGES for old in getattr(page, "MOVED_FROM", ())}
    if not moved:
        return

    @server.before_request
    def redirect_moved_page():
        """A GET for a merged page's old path -> its new address."""
        page = moved.get(request.path)
        if page is not None and request.method == "GET":
            return redirect(page.moved_to(request.path, request.args.to_dict()))
        return None


def create_app(cfg: Optional[Settings] = None, users: Optional[UserStore] = None) -> Dash:
    """Build the whole app. `users` lets tests pass their own UserStore; everything else comes from `cfg`."""
    cfg = cfg or default_settings
    db, versions, paths = create_data(cfg)
    atexit.register(db.close)
    repo = AnalyticsRepository(db)
    users = users or UserStore(cfg.users_db_path)
    users.prune_sessions()  # ended sessions' addresses and browsers are kept 30 days
    activity = AuditLog(cfg.audit_db_path, auth.app_secret(cfg))
    activity.prune(cfg.audit_retention_days)
    attach_text_log(cfg.audit_text_log, cfg.audit_retention_days)  # the log's out-of-band copy, appended across restarts
    data = DataService(db, versions, RequestStore(paths.workspace, audit=activity), repo, audit=activity, imports_dir=paths.uploads / "imports")
    documents = DocumentStore(paths.workspace, paths.uploads / "published", audit=activity)  # the Report Library
    library = LibraryStore(paths.workspace, paths.uploads / "library", quota_bytes=cfg.library_quota_mb * 1024 * 1024, audit=activity)
    layouts = LayoutStore(paths.workspace, audit=activity)  # each person's own Dashboard
    insights = InsightService(paths.versions.parent / "insights", repo, version=lambda: data.version)  # Trends → Insights
    pruned = prune_uploads(paths.uploads, cfg.uploads_retention_days)  # old upload copies and AI chat attachments (not My files)
    if pruned:
        activity.record("uploads pruned", category="security", username="system",
                        detail={**pruned, "older_than_days": cfg.uploads_retention_days})

    app = Dash(
        __name__,
        title=cfg.app_name,
        use_pages=True,
        pages_folder="",
        assets_folder=str(PACKAGE_DIR / "assets"),
        assets_ignore=r"(^|[\\/])welcome\.(js|css)$",  # the retired Welcome lobby's entrance (pages/welcome.py); kept, not loaded
        # Fonts are self-hosted in assets/fonts/, which Dash loads with the other assets (no external stylesheets).
        suppress_callback_exceptions=True,  # page components mount after the shell
        meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
    )

    security.init_app(app.server, cfg)  # first, so cross-site and oversized requests are refused before anything else runs
    security.trust_scripts_from(app.server, app.index)  # the CSP allows only the inline scripts of Dash's own page
    auth.init_app(app, cfg, users, activity)
    google_auth.init_app(app, cfg, users)  # Google sign-in and Drive; inert until GOOGLE_CLIENT_ID/SECRET are set
    privacy.init_app(app, cfg)  # the public privacy notice at /privacy
    sources_view.init_app(app, SourceLibrary(paths.pdfs, repo, documents=documents))  # /source-pdf, /library/<id>/pdf, downloads
    viewer_route.init_app(app)  # /pdfjs/: the PDF.js viewer the /viewer page embeds (sign-in needed)
    app.server.extensions.update(cx_data=data, cx_repo=repo, cx_uploads=paths.uploads, cx_library=library, cx_documents=documents,
                                 cx_imports=paths.uploads / "imports", cx_proposals=ProposalStore(),  # the assistant's prepared changes
                                 cx_turns=guard.TurnLog(),  # each AI chat's last turn, for confirmations
                                 cx_layouts=layouts, cx_insights=insights)
    app.server.before_request(data.sync)  # pick up versions published or rolled back by another process
    for order, page in enumerate(PAGES):
        permission = required_permission(page)  # checked on the server for the page and each of its callbacks
        dash.register_page(
            page.__name__, path=page.PATH, path_template=getattr(page, "PATH_TEMPLATE", None),
            name=page.NAME, title=f"{page.NAME} · {cfg.app_name}", order=order, layout=auth.guard_layout(page.layout, permission),
        )
        page.register_callbacks(auth.PermissionGatedApp(app, permission), repo)
    install_moved_pages(app.server)
    install_router_check(app.server)  # Dash's page router gets only what an address bar can send

    dash.register_page(
        "not_found_404",
        layout=html.Div([html.H1("Page not found", className="page-title"), html.P("Pick a page from the sidebar.")]),
    )

    warm_cache(repo)
    if cfg.insights_on_start:
        insights.ensure()  # scans every series in the background, once per data version
    app.layout = partial(build_shell, cfg, repo)  # callable: filter options refresh on reload
    register_shell_callbacks(app, data, repo)

    @app.server.get("/healthz")
    def healthz():
        """Uptime check. Public, but only administrators see details (file paths, table names, cache stats)."""
        health = db.health()
        return health if auth.can("audit") else {"ok": health["ok"]}

    # Exposed for tests and tooling.
    app.db = db
    app.repo = repo
    app.users = users
    app.audit = activity
    app.data = data
    app.library = library
    app.layouts = layouts
    app.insights = insights
    app.documents = documents
    app.sources = app.server.extensions["cx_sources"]
    activity.record("server started", category="security", username="system", detail={"data": cfg.data_mode, "version": data.version})
    logger.info("App ready (%s data, version %s: %s)", cfg.data_mode, data.version, db.database_path)
    return app
