"""Sources in the dashboard: the report-PDF route, links that open a PDF at a table's page, and the shared source lists.

Routes (sign-in needed; registered by the app factory):

    /source-pdf/<key>                 a report's PDF in the browser (add #page=N to open it at a page)
    /source-pdf/<key>?download=1      the same file as a download
    /files/item/<id>/download         one of the signed-in user's own My files (reports built in the dashboard);
                                      ?inline=1 opens a PDF in the browser instead
    /library/<id>/pdf                 a report in the Report Library (?download=1 to download); removed reports only for
                                      administrators and root
    /files/graveyard/<id>/download    a file in the GraveYard (deleted accounts' files), for administrators and root only
    /library/template/<name>          the report templates (report = Word, tables = Excel, example = the example PDF)

People open PDFs in the dashboard's own viewer (/viewer, pages/viewer.py, PDF.js), which loads these addresses; the
links pages show go there (`viewer_href`), and "Download PDF" goes straight to the file.

`<key>` is a report id ("FY2024") or the key of a PDF that was never extracted (models.sources.SourceLibrary). It is
only ever compared with the library's own keys, and the file is found by the name recorded at extraction, so nothing
from the URL becomes a path. Opening and downloading are written to the activity log (once per file, not for each
range request a PDF viewer makes). My files downloads go through `LibraryStore.read_bytes`, which only returns the
signed-in user's own items.

Components: `pdf_href` / `pdf_links` (Open at page N, Download PDF), `sources_list` (one entry per printed table:
report, number, title, pages, years supplied, links; or the change request that added it), `source_line` (a one-line
summary under a chart). Pages pass the library's `available()` keys so links only appear for PDFs on this server.
"""
from __future__ import annotations

import io
import mimetypes
import re
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from dash import Dash, dcc, html
from flask import Response, abort, current_app, request, send_file

from dashboard.auth import audit, can, current_user
from models.library import LibraryError
from models.sources import KEY_RE, Source, SourceLibrary

PDF_ROUTE = "/source-pdf/"
SHOWN_SOURCES = 8  # a long list shows the newest this many; the rest fold into "Show the N older printed tables"


def source_library() -> SourceLibrary:
    """The app's `SourceLibrary`."""
    return current_app.extensions["cx_sources"]


def pdf_href(key: str, page: Optional[int] = None, download: bool = False) -> str:
    """The address of a report's PDF: in the browser (at `page`), or as a download."""
    href = PDF_ROUTE + quote(str(key), safe="")
    if download:
        return href + "?download=1"
    return href + (f"#page={int(page)}" if page else "")


def viewer_href(*, doc: Optional[str] = None, file: Optional[int] = None, pub: Optional[int] = None, grave: Optional[int] = None,
                page: Optional[int] = None) -> str:
    """The dashboard's PDF viewer (/viewer) for a source report (`doc`), a My files item (`file`), a Report Library report
    (`pub`) or a GraveYard file (`grave`), opened at `page`. The viewer page checks access again before showing anything."""
    if doc is not None:
        query = "doc=" + quote(str(doc), safe="")
    elif file is not None:
        query = f"file={int(file)}"
    elif pub is not None:
        query = f"pub={int(pub)}"
    else:
        query = f"grave={int(grave)}"
    return f"/viewer?{query}" + (f"&page={int(page)}" if page else "")


def pdf_links(key: str, page: Optional[int], available: bool, page_label: Optional[str] = None) -> list:
    """"Open at page N" (the dashboard's viewer, in a new tab) and "Download PDF", or a note that the PDF isn't on this server."""
    if not available:
        return [html.Span("The PDF isn't on this server", className="source-missing")]
    label = page_label or (f"Open at page {page}" if page else "Open the PDF")
    return [
        html.A([label, html.Span(" ↗", **{"aria-hidden": "true"})], href=viewer_href(doc=key, page=page), target="_blank", rel="noopener",
               className="source-link", title="Opens the report in the dashboard's viewer, in a new tab"),
        html.A("Download PDF", href=pdf_href(key, download=True), className="source-link", title="Saves the whole report to your computer"),
    ]


def _added_by(source: Source) -> list:
    """How a table that isn't from a PDF got into the data: the change request that added it."""
    if source.request_id is None:
        return [html.Span("Added to the data later" + (f" ({source.origin})" if source.origin and source.origin != "pdf" else ""),
                          className="source-meta")]
    text = f"Added through change request #{source.request_id}" + (f", published in data version {source.version}" if source.version else "")
    origin = source.origin.split(":", 1)[1] if ":" in (source.origin or "") else ""
    parts = [dcc.Link(text, href=f"/requests?id={source.request_id}", className="source-link") if can("contribute")
             else html.Span(text, className="source-meta")]
    if origin:
        parts.append(html.Span(f" from {origin}", className="source-meta"))
    return parts


def sources_list(sources: list[Source], available: set[str], *, intro: Optional[str] = None,
                 empty: str = "No values have been published for this yet, so there are no sources to show.") -> html.Div:
    """Every printed table behind a view (newest first; a long list folds its older entries away): report, number, title, pages
    and the years it supplied, with links to the PDF."""
    if not sources:
        return html.Div(html.P(empty, className="guide-text"))
    items = []
    for s in sorted(sources, key=lambda x: (-(x.years or (x.fiscal_year, x.fiscal_year))[1], -x.fiscal_year, x.table_id)):  # newest first
        facts = [f"{s.report_id} report", s.pages, f"years {s.year_span}" if s.years and s.years[0] != s.years[1] else
                 f"year {s.year_span}" if s.years else ""]
        actions = pdf_links(s.report_id, s.page_start, s.report_id in available) if s.from_pdf else _added_by(s)
        items.append(html.Li(
            [
                html.Div([html.Strong(s.label), html.Span(f" · {s.title}" if s.title else "", className="source-title")], className="source-head"),
                html.Div(" · ".join(f for f in facts if f), className="source-meta"),
                html.Div(actions, className="source-actions"),
            ],
            className="source-item",
        ))
    lead = [html.P(intro, className="guide-text")] if intro else []
    if len(items) <= SHOWN_SOURCES + 2:
        return html.Div([*lead, html.Ul(items, className="source-list")])
    older = items[SHOWN_SOURCES:]
    return html.Div([*lead, html.Ul(items[:SHOWN_SOURCES], className="source-list"),
                     html.Details([html.Summary(f"Show the {len(older)} older printed tables", className="details-summary"),
                                   html.Ul(older, className="source-list")], className="details-box")])


def source_line(sources: list[Source], available: set[str], where: str = "") -> html.Div:
    """One line under a chart: the newest printed table it uses, with its PDF links, and how many more there are."""
    if not sources:
        return html.Div()
    newest = max(sources, key=lambda s: (s.fiscal_year, (s.years or (0, 0))[1]))
    rest = len(sources) - 1
    head = f"Source: {newest.report_id} report, {newest.label}" + (f", {newest.pages}" if newest.pages else "")
    links = pdf_links(newest.report_id, newest.page_start, newest.report_id in available) if newest.from_pdf else _added_by(newest)
    more = [html.Span(f" · and {rest} more printed table{'s' if rest != 1 else ''}" + (f", listed under {where}" if where else ""),
                      className="source-meta")] if rest else []
    return html.Div([html.Span("⎙", className="source-icon", **{"aria-hidden": "true"}), html.Span(head, className="source-head-text"),
                     html.Span(links, className="source-actions"), *more], className="source-line")


def markdown_pdf_link(key: str, page: Optional[int], available: bool, label: Optional[str] = None) -> str:
    """A DataTable markdown cell linking to a report's PDF at a page ("" when it isn't on this server)."""
    if not available or not key:
        return ""
    return f"[{label or (f'Open page {page}' if page else 'Open')}]({viewer_href(doc=key, page=page)})"


# --- routes ---------------------------------------------------------------------------------------------------------


def init_app(app: Dash, library: SourceLibrary) -> None:
    """Register the report-PDF route and the My files download route (both need a session: require_login runs first)."""
    server = app.server
    server.extensions["cx_sources"] = library

    @server.get(PDF_ROUTE + "<key>")
    def source_pdf(key: str):
        """A report's PDF, in the browser or (?download=1) as a download."""
        if not can("explore"):
            audit("open source PDF", category="security", target=key[:64], outcome="denied", detail={"needs": "explore"})
            abort(403)
        doc = library.document(key) if KEY_RE.fullmatch(key or "") else None
        download = request.args.get("download") == "1"
        if doc is None or not doc.available:
            audit("download source PDF" if download else "open source PDF", category="report", target=key[:64], outcome="failed",
                  detail={"reason": "unknown report" if doc is None else "file not on this server"})
            return Response("That report's PDF isn't available on this server.", status=404, mimetype="text/plain")
        rng = request.headers.get("Range", "")
        if not rng or rng.startswith("bytes=0-"):  # a PDF viewer then asks for more pieces; log the file once
            audit("download source PDF" if download else "open source PDF", category="report", target=doc.key,
                  detail={"file": doc.filename, "report": doc.report_id})
        return send_file(doc.path, mimetype="application/pdf", as_attachment=download, download_name=doc.filename,
                         conditional=True, max_age=3600)

    @server.get("/library/<int:doc_id>/pdf")
    def library_pdf(doc_id: int):
        """A Report Library report, in the browser or (?download=1) as a download. Removed ones only for administrators and root."""
        store = current_app.extensions["cx_documents"]
        doc = store.get(doc_id)
        download = request.args.get("download") == "1"
        visible = doc is not None and can("explore") and (doc.published or can("manage_library"))
        path = store.file(doc) if visible else None
        if path is None:
            audit("download library report" if download else "open library report", category="report", target=str(doc_id),
                  outcome="failed", detail={"reason": "not found, removed or file missing"})
            return Response("That report isn't in the library.", status=404, mimetype="text/plain")
        rng = request.headers.get("Range", "")
        if not rng or rng.startswith("bytes=0-"):
            audit("download library report" if download else "open library report", category="report",
                  target=f"{doc.category} {doc.id}: {doc.title}", detail={"reviewed": doc.reviewed})
        return send_file(path, mimetype="application/pdf", as_attachment=download, download_name=_safe_name(doc.filename, doc.title),
                         conditional=True, max_age=3600)

    @server.get("/library/template/<name>")
    def report_template(name: str):
        """A report template to download (Word, Excel), or the example PDF (?inline=1 opens it in the browser). Fixed list only."""
        from models.report_template import TEMPLATES, TEMPLATES_DIR

        if not can("explore") or name not in TEMPLATES:
            abort(404)
        filename, mimetype = TEMPLATES[name]
        path = TEMPLATES_DIR / filename
        if not path.is_file():
            return Response("The templates aren't installed on this server (run scripts/build_report_template.py).", status=404, mimetype="text/plain")
        inline = name == "example" and request.args.get("inline") == "1"
        if not inline:
            audit("download report template", category="report", target=filename)
        return send_file(path, mimetype=mimetype, as_attachment=not inline, download_name=filename, max_age=3600)

    @server.get("/files/graveyard/<int:item_id>/download")
    def graveyard_file(item_id: int):
        """A GraveYard file (a deleted account's), for administrators and root only; PDFs can open in the browser (?inline=1)."""
        from models.library import LibraryError as _LibraryError

        try:
            grave = library_as_graveyard()
            item, data = current_app.extensions["cx_library"].read_bytes(grave, item_id)
        except _LibraryError:
            audit("download GraveYard file", category="security" if not can("manage_library") else "files", target=str(item_id),
                  outcome="denied" if not can("manage_library") else "failed")
            return Response("That file isn't in the GraveYard.", status=404, mimetype="text/plain")
        name = _download_name(item)
        is_pdf = name.lower().endswith(".pdf") and data.startswith(b"%PDF-")
        inline = is_pdf and request.args.get("inline") == "1"
        audit("download GraveYard file", category="files", target=f"{item.kind} {item.id}: {item.name}", detail={"inline": inline})
        mime = "application/pdf" if is_pdf else (mimetypes.guess_type(name)[0] or "application/octet-stream")
        return send_file(io.BytesIO(data), mimetype=mime, as_attachment=not inline, download_name=name, max_age=0)

    @server.get("/files/item/<int:item_id>/download")
    def my_file(item_id: int):
        """One of the signed-in user's own My files items (LibraryStore refuses anyone else's), as a download."""
        user = current_user()
        try:
            item, data = current_app.extensions["cx_library"].read_bytes(user, item_id)
        except LibraryError:
            audit("download file", category="files", target=str(item_id), outcome="failed", detail={"reason": "not found or not yours"})
            return Response("That file isn't in your My files.", status=404, mimetype="text/plain")
        name = _download_name(item)
        is_pdf = name.lower().endswith(".pdf") and data.startswith(b"%PDF-")
        inline = is_pdf and request.args.get("inline") == "1"
        audit("download file", category="files", target=f"{item.kind} {item.id}: {item.name}", detail={"inline": inline})
        mime = "application/pdf" if is_pdf else (mimetypes.guess_type(name)[0] or "application/octet-stream")
        return send_file(io.BytesIO(data), mimetype=mime, as_attachment=not inline, download_name=name, max_age=0)


def library_as_graveyard():
    """The GraveYard account to act as, for the signed-in administrator or root (LibraryError for anyone else)."""
    from dashboard.auth import user_store

    return current_app.extensions["cx_library"].as_graveyard(current_user(), user_store().graveyard())


def _safe_name(filename: str, title: str) -> str:
    """A download name for a library report: its original file name, else its title as a .pdf."""
    name = Path(filename or "").name
    if name.lower().endswith(".pdf"):
        return name
    return (re.sub(r"[^\w .()-]+", "_", title or "report").strip() or "report") + ".pdf"


def _download_name(item) -> str:
    """A file name for a My files item: its original name for uploads, else its name plus the right extension."""
    original = (item.meta or {}).get("filename")
    if original:
        return Path(str(original)).name
    base = re.sub(r"[^\w .()-]+", "_", item.name).strip() or "file"
    return base if base.lower().endswith(".pdf") or item.kind != "report" else base + ".pdf"


def report_files(user, limit: int = 200) -> list:
    """The signed-in user's reports in My files (newest first), for the Overview's PDF library."""
    return current_app.extensions["cx_library"].recent(user, kind="report", limit=limit)

