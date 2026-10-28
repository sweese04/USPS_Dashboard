from __future__ import annotations

import atexit
import logging
import time
from functools import partial
from pathlib import Path
from typing import Optional

import dash
from dash import Dash, html

from auth.users import UserStore
from dashboard import auth, theme  # noqa: F401  (theme registers the Plotly template)
from dashboard.config import Settings, settings as default_settings
from dashboard.layout import build_shell, register_shell_callbacks
from dashboard.pages import PAGES, required_role
from models.repository import AnalyticsRepository, HdsFilters
from models.schema import ensure_schema
from utils.db import MEMORY_DB, DuckDBManager, QueryCache
from utils.mock_data import seed_mock_database

logger = logging.getLogger(__name__)
PACKAGE_DIR = Path(__file__).resolve().parent
# Inter for the UI; styles.css falls back to the system sans if it can't load.
FONT_CSS = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap"


def create_db(cfg: Settings) -> DuckDBManager:
    cache = QueryCache(max_entries=cfg.cache_max_entries, ttl_seconds=cfg.cache_ttl_seconds)
    common = dict(threads=cfg.duckdb_threads, memory_limit=cfg.duckdb_memory_limit, cache=cache)
    if cfg.use_mock_db:
        return DuckDBManager(MEMORY_DB, bootstrap=seed_mock_database, **common)
    return DuckDBManager(
        cfg.database_path,
        bootstrap=ensure_schema,  # empty tables until `python -m etl.load_hds` fills them
        read_only=cfg.duckdb_read_only,
        **common,
    )


def warm_cache(repo: AnalyticsRepository) -> None:
    """Fill the query cache for every page's default view, so the first visitor doesn't wait on it.

    Uses the filters the sidebar starts with (all reports, the full year range),
    so the cache keys match the first callbacks exactly.
    """
    started = time.perf_counter()
    try:
        options = repo.get_filter_options()
        lo, hi = options["min_year"], options["max_year"]
        filters = HdsFilters(year_min=int(lo) if lo is not None else None, year_max=int(hi) if hi is not None else None)
        for page in PAGES:
            if hasattr(page, "warm"):
                page.warm(repo, filters)
    except Exception:  # a cold cache only costs speed, never boot
        logger.exception("Cache warm-up failed")
        return
    logger.info("Cache warmed in %.0f ms", 1000 * (time.perf_counter() - started))


def create_app(cfg: Optional[Settings] = None, db: Optional[DuckDBManager] = None, users: Optional[UserStore] = None) -> Dash:
    cfg = cfg or default_settings
    db = db or create_db(cfg)
    atexit.register(db.close)
    repo = AnalyticsRepository(db)
    users = users or UserStore(cfg.users_db_path)

    app = Dash(
        __name__,
        title=cfg.app_name,
        use_pages=True,
        pages_folder="",
        assets_folder=str(PACKAGE_DIR / "assets"),
        external_stylesheets=[FONT_CSS],
        suppress_callback_exceptions=True,  # page components mount after the shell
        meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
    )

    auth.init_app(app, cfg, users)
    for order, page in enumerate(PAGES):
        role = required_role(page)  # checked on the server for the page and each of its callbacks
        dash.register_page(
            page.__name__, path=page.PATH, path_template=getattr(page, "PATH_TEMPLATE", None),
            name=page.NAME, title=f"{page.NAME} · {cfg.app_name}", order=order, layout=auth.guard_layout(page.layout, role),
        )
        page.register_callbacks(auth.RoleGatedApp(app, role), repo)

    dash.register_page(
        "not_found_404",
        layout=html.Div([html.H1("Page not found", className="page-title"), html.P("Pick a page from the sidebar.")]),
    )

    warm_cache(repo)
    app.layout = partial(build_shell, cfg, repo)  # callable: filter options refresh on reload
    register_shell_callbacks(app, db, repo)

    @app.server.get("/healthz")
    def healthz():
        return db.health()

    # Exposed for tests and tooling.
    app.db = db
    app.repo = repo
    app.users = users
    logger.info("App ready (%s data, %s)", cfg.data_mode, db.database_path)
    return app
