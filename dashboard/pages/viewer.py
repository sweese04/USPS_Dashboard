"""The dashboard's file viewer: PDFs in PDF.js (at a page), spreadsheets as a read-only preview. Not in the sidebar.

    /viewer?doc=FY2024&page=12     a source report (the PDFs the data came from), at a page
    /viewer?pub=7                  a report in the Report Library
    /viewer?file=31                one of your own My files items (a PDF, or a spreadsheet preview)
    /viewer?grave=40               a GraveYard file (administrators and root)
    /viewer?example=1              the report template's example PDF

Links to the viewer open in the same tab. Its Back button returns to wherever the person came from (browser history; the
fixed page named on the button when the viewer was opened directly), and Full screen fills the screen with the PDF
(dashboard/assets/viewer.js; Esc or the button leaves it). PDFs open fitted to the page width.

Every value in the address comes from the browser, so each is checked here before anything is shown: the source report
must be one the library knows, a My files item must be the signed-in user's own (LibraryStore), a library report must
be published (or the viewer an administrator), and GraveYard files need `manage_library`. The PDF itself is then loaded
by PDF.js (dashboard/viewer_route.py) from the same routes the Download buttons use, which check access again.
Layout only: no callbacks.
"""
from __future__ import annotations

from typing import Optional
from urllib.parse import quote

from dash import html

from dashboard import viewer_route
from dashboard.auth import audit, can, current_user
from dashboard.components import Subpage, callout, data_table, page_header, subpages
from dashboard.sources_view import library_as_graveyard, pdf_href, source_library
from dashboard.state import documents, library
from models.library import LibraryError

PATH = "/viewer"
NAME = "Viewer"
ICON = "▤"
SECTION = "Explore"
PERMISSION = "explore"
NAV = False
PREVIEW_ROWS = 500


def _int(value) -> Optional[int]:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _page(value) -> int:
    page = _int(value) or 1
    return min(max(page, 1), 99_999)


def _pdf_frame(pdf_url: str, page: int, title: str) -> html.Div:
    """PDF.js showing `pdf_url` at `page` (the browser's own viewer, in a new tab, if PDF.js isn't installed)."""
    if not viewer_route.installed():
        return callout(["The in-dashboard viewer isn't installed on this server (run scripts/fetch_pdfjs.py). ",
                        html.A("Open the PDF in your browser instead", href=f"{pdf_url}#page={page}", target="_blank", rel="noopener")])
    src = f"{viewer_route.VIEWER}?file={quote(pdf_url, safe='')}#page={page}&zoom=page-width"
    leave = html.Button("✕ Exit full screen", className="btn btn-primary viewer-exit-full", type="button", title="Leave full screen (Esc)")
    return html.Div([leave, html.Iframe(src=src, title=title, className="pdf-frame", allow="fullscreen")], className="pdf-stage card")


def _back(back: tuple[str, str]) -> html.A:
    """‹ Back: to the previous page in this tab (viewer.js), or to `back`'s page when the viewer was opened directly."""
    href, label = back
    return html.A("‹ Back", href=href, className="btn btn-ghost viewer-btn viewer-back", title=f"Back (or to {label.lstrip('‹ ')})")


def _actions(download_url: str, back: Optional[tuple[str, str]] = None, full_screen: bool = True) -> html.Div:
    """Back, Download, and (for a PDF) Full screen."""
    label = "⤓ Download the Word template" if download_url.endswith("/template/report") else "⤓ Download PDF"
    parts = [html.A(label, href=download_url, className="btn btn-primary viewer-btn")]
    if full_screen and viewer_route.installed():
        parts.append(html.Button("⛶ Full screen", className="btn btn-ghost viewer-btn viewer-full", type="button",
                                 title="Show the PDF on the whole screen (Esc to leave)"))
    if back:
        parts.insert(0, _back(back))
    return html.Div(parts, className="viewer-actions")


def _not_found(message: str) -> html.Div:
    return html.Div([page_header(NAME, "Files and reports, opened inside the dashboard."), callout(message, tone="warn")], className="stack")


def layout(doc: Optional[str] = None, file: Optional[str] = None, pub: Optional[str] = None, grave: Optional[str] = None,
           page: Optional[str] = None, example: Optional[str] = None, **_kwargs) -> html.Div:
    """The file named by the address, after checking the signed-in user may see it."""
    at = _page(page)
    if example:
        return html.Div([
            page_header("Report template: example", "What a report made with the template looks like once it's exported as a PDF. "
                        "Every table in it extracts cleanly.", eyebrow="Report Library"),
            _actions("/library/template/report", ("/library?tab=template", "‹ Templates")),
            _pdf_frame("/library/template/example?inline=1", at, "Report template example"),
        ], className="stack viewer-page")
    if doc:
        found = source_library().document(doc)
        if found is None or not found.available:
            return _not_found("That report's PDF isn't available on this server.")
        title = f"{found.report_id} report" if found.report_id else found.title
        facts = " · ".join(x for x in (found.title if found.report_id else "", found.filename,
                                        f"{found.page_count} pages" if found.page_count else "", f"page {at}" if page else "") if x)
        return html.Div([
            page_header(title, facts or "A Household Diary Study report.", eyebrow="Report PDF"),
            _actions(pdf_href(found.key, download=True), ("/library?tab=annual", "‹ Report Library")),
            _pdf_frame(pdf_href(found.key), at, title),
        ], className="stack viewer-page")
    if pub:
        store = documents()
        found = store.get(pub)
        if found is None or not (found.published or can("manage_library")):
            return _not_found("That report isn't in the Report Library.")
        badge = None if found.reviewed else html.Span("★ Unreviewed", className="unreviewed-badge", title="No reviewer has read this report yet")
        facts = [f"Published by {found.author} on {found.published_at[:10]}"] + ([f"reviewed by {found.reviewed_by}"] if found.reviewed_by else []) \
            + ([f"{found.pages} pages"] if found.pages else []) + ([] if found.published else ["removed from the library"])
        return html.Div([
            page_header(found.title, " · ".join(facts), eyebrow="Report Library · " + ("Annual report" if found.category == "annual" else "User report")),
            html.Div([badge, html.P(found.summary, className="guide-text") if found.summary else None], className="viewer-summary") if badge or found.summary else None,
            _actions(f"/library/{found.id}/pdf?download=1", ("/library" + ("?tab=annual" if found.category == "annual" else "?tab=user"), "‹ Report Library")),
            _pdf_frame(f"/library/{found.id}/pdf", at, found.title),
        ], className="stack viewer-page")
    if file or grave:
        item_id = _int(file or grave)
        try:
            owner = library_as_graveyard() if grave else current_user()
            item, data = library().read_bytes(owner, item_id)
        except LibraryError:
            if grave and not can("manage_library"):
                audit("open GraveYard file", category="security", target=str(grave), outcome="denied", detail={"needs": "manage_library"})
            return _not_found("That file isn't available: it may have been deleted, or it isn't yours to open.")
        base = f"/files/graveyard/{item.id}/download" if grave else f"/files/item/{item.id}/download"
        back = ("/users?tab=graveyard", "‹ GraveYard") if grave else ("/files", "‹ My files")
        eyebrow = "GraveYard" if grave else "My files"
        if data.startswith(b"%PDF-"):
            return html.Div([
                page_header(item.name, f"{item.kind_label} · {item.size / 2**20:.1f} MB", eyebrow=eyebrow),
                _actions(base, back),
                _pdf_frame(f"{base}?inline=1", at, item.name),
            ], className="stack viewer-page")
        if item.kind == "sheet":
            return html.Div([
                page_header(item.name, "A read-only preview of the spreadsheet. Download it to edit it, or open it in Add data.", eyebrow=eyebrow),
                html.Div([_back(back), html.A("⤓ Download", href=base, className="btn btn-primary viewer-btn")], className="viewer-actions"),
                _sheet_preview(item, data),
            ], className="stack viewer-page")
        return _not_found("This kind of file can't be shown in the viewer. Download it instead.")
    return _not_found("Nothing was chosen to open. Open a file from My files, the Report Library or a table's sources.")


def _sheet_preview(item, data: bytes) -> html.Div:
    """Each sheet's first rows as a read-only table, one tab per sheet."""
    from models import tabular

    name = (item.meta or {}).get("filename") or item.name
    try:
        sheets = tabular.read_upload(str(name), data)
    except Exception as exc:  # noqa: BLE001 (any reader error: say so instead of failing the page)
        return callout(f"The spreadsheet couldn't be read for a preview: {exc}", tone="warn")
    if not sheets:
        return callout("The spreadsheet is empty.")
    tabs = []
    for i, (sheet, rows) in enumerate(list(sheets.items())[:20]):
        width = max((len(r) for r in rows), default=0)
        records = [{f"c{j}": (r[j] if j < len(r) else "") for j in range(width)} for r in rows[:PREVIEW_ROWS]]
        table = data_table(f"viewer-sheet-{i}", page_size=50)
        table.data, table.columns = records, [{"name": _column_letter(j), "id": f"c{j}"} for j in range(width)]
        more = html.P(f"Showing the first {PREVIEW_ROWS} of {len(rows)} rows.", className="guide-text") if len(rows) > PREVIEW_ROWS else None
        tabs.append(Subpage(f"sheet-{i}", str(sheet)[:40] or f"Sheet {i + 1}", [html.Div([more, table], className="card panel stack-sm")]))
    return subpages("viewer-sheets", tabs, label="Sheets")


def _column_letter(index: int) -> str:
    """A spreadsheet column letter: 0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def register_callbacks(_app, _repo) -> None:
    """The viewer is layout only: PDF.js and the preview tables need no server callbacks."""
