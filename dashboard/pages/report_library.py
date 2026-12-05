"""Report Library: PDF reports published into the dashboard for everyone to read (models/documents.py).

Tabs: Annual reports (the Household Diary Study reports; root adds new ones and starts their extraction), User reports
(published by anyone; a star marks the ones no reviewer has read), Awaiting review (reviewers), Removed
(administrators and root), Template (the Word and Excel report templates, the rules, and a check of any PDF against
them: models/report_template.py), Publish (any signed-in account: a PDF from My files or uploaded), About.

Publishing a user report changes no data, so it isn't held for review: it appears straight away with "★ Unreviewed"
and reviewers get an alert (top bar, and the Awaiting review tab's count) until one marks it reviewed. Importing a
report's tables into the data is different: the extraction pipeline (models/report_import.py) only makes a draft change
request, which a reviewer approves like any data change.

Callbacks: lists (refresh / any change -> every table, the review count, pickers), select (User reports row -> the
detail panel), act (Mark reviewed / Remove / Delete / Restore -> the store, which checks permissions), publish (Publish ->
a user report), add annual (root: upload -> an annual report), extract (Extract tables -> a background job that saves a
draft request), poll (the job's progress). Role-dependent parts are always in the page (hidden when the role can't use
them) so every callback has its outputs; the store and the callbacks check permissions again either way.
"""
from __future__ import annotations

import base64
from typing import Optional

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard.auth import audit, current_user
from dashboard.components import OPEN_PAGE, SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages
from dashboard.sources_view import source_library, viewer_href
from dashboard.state import as_text, bump, current_repo, data_service, documents, library, picked_row
from models import indicators as ind
from models.documents import DocumentError
from models.library import LibraryError
from models.report_import import run_import
from models.report_template import RULES, check_bytes
from models.sources import USER_REPORT_PREFIX
from utils import jobs

PATH = "/library"
NAME = "Report Library"
ICON = "❏"
SECTION = "Explore"
# The old Overview page: its PDF library is the Annual reports tab here.
MOVED_FROM = ("/overview",)


def moved_to(path: str, args: dict) -> str:
    """The Report Library address for the old Overview page (any of its tabs)."""
    return PATH + "?tab=annual"


PERMISSION = "explore"
MAX_UPLOAD = 36 * 1024 * 1024  # bytes of a PDF (uploads arrive base64-encoded; MAX_REQUEST_MB must allow it)


def _linked(table):
    """A table whose markdown links open in the same tab (downloads still download; the viewer's Back button returns here)."""
    table.markdown_options = {"link_target": "_self", "html": False}
    return table


def _field(label: str, control, class_name: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control], className=class_name)


def layout(tab: str = "", file: Optional[str] = None, **_kwargs) -> html.Div:
    """The library's tabs for this account (`?file=<id>` preselects one of your PDFs to publish)."""
    user = current_user()
    reviewer, manager, annual_admin = user.can("review"), user.can("manage_library"), user.can("publish_annual")
    my_pdfs = [{"label": f"{i.name} ({i.created_at[:10]})", "value": i.id} for i in library().recent(user, kind="report", limit=500)]
    chosen = next((o["value"] for o in my_pdfs if str(o["value"]) == str(file)), None)
    hidden = []  # role sections the account can't use: kept (hidden) so callbacks always have their components

    annual_admin_panel = html.Div([
        panel("Add an annual report", html.Div([
            dcc.Upload(html.Div(["Drop the report's PDF here, or ", html.Span("choose it from your computer", className="text-link")]),
                       id="lib-annual-upload", className="upload-zone", accept=".pdf", max_size=MAX_UPLOAD),
            html.Div(id="lib-annual-file", className="guide-text"),
            html.Div([_field("Edition id", dcc.Input(id="lib-annual-id", className="text-input", placeholder="FY2026")),
                      _field("Fiscal year", dcc.Input(id="lib-annual-year", type="number", className="text-input", placeholder="2026")),
                      _field("Title", dcc.Input(id="lib-annual-title", className="text-input", placeholder="2026 Household Diary Study"), "span-2")],
                     className="grid-3"),
            html.Button("Add to the annual reports", id="lib-annual-add", className="btn btn-primary", n_clicks=0),
            html.Div(id="lib-annual-msg"),
        ], className="form-stack"), subtitle="Root only. The report appears in Annual reports straight away; its tables join the data "
                                             "only after you extract them (below) and a reviewer approves the request."),
        panel("Extract tables from an annual report", html.Div([
            dcc.Dropdown(id="lib-annual-extract-pick", placeholder="Pick an annual report that hasn't been imported yet"),
            html.Button("Extract its tables", id="lib-annual-extract", className="btn btn-ghost", n_clicks=0),
        ], className="form-stack"), subtitle="Reads every captioned table from the PDF, with the pages it's on, the same way the "
                                             "original reports were read, and saves them as a draft change request for review."),
    ], className="stack")
    annual = [panel("Annual reports", _linked(data_table("lib-annual", page_size=50)),
                    subtitle="The Household Diary Study annual reports, newest first. Open one in the viewer or download it.")]
    if annual_admin:
        annual.append(annual_admin_panel)
    else:
        hidden.append(annual_admin_panel)

    user_reports = [
        panel("User reports", _linked(data_table("lib-user", page_size=50)),
              subtitle="Reports people have published, newest first. ★ means no reviewer has read it yet. Select a report to see "
                       "its details and what you can do with it."),
        html.Section([
            html.Div(id="lib-detail"),
            html.Div([
                html.Button("Mark as reviewed", id="lib-mark", className="btn btn-primary", n_clicks=0, hidden=True),
                html.Button("Extract its tables into the data", id="lib-extract", className="btn btn-ghost", n_clicks=0, hidden=True),
                dcc.ConfirmDialogProvider(html.Button("Delete permanently", id="lib-delete-btn", className="btn btn-danger", hidden=True),
                                          id="lib-delete", message="Delete this report permanently? It can't be undone."),
            ], className="filter-actions"),
            html.Div([_field("Remove from the library: why?", dcc.Input(id="lib-remove-reason", className="text-input",
                                                                         placeholder="e.g. replaced by a corrected version")),
                      html.Button("Remove from the library", id="lib-remove", className="btn btn-ghost", n_clicks=0)],
                     id="lib-remove-wrap", className="form-stack", hidden=True),
            html.Div(id="lib-action-msg"),
        ], className="card panel stack-sm"),
    ]
    review_section = html.Div([
        panel("Awaiting review", html.Div([
            _linked(data_table("lib-review", page_size=50)),
            html.Button("Mark the selected report as reviewed", id="lib-review-mark", className="btn btn-primary", n_clicks=0),
            html.Div(id="lib-review-msg"),
        ], className="stack-sm"), subtitle="Published user reports no reviewer has read yet, oldest first. Open one, read it, then "
                                           "select its row and mark it reviewed. Reviewing doesn't change it; it removes the star."),
    ])
    removed_section = html.Div([
        panel("Removed reports", html.Div([
            _linked(data_table("lib-removed", page_size=50)),
            html.Div([html.Button("Put the selected report back", id="lib-removed-restore", className="btn btn-ghost", n_clicks=0),
                      dcc.ConfirmDialogProvider(html.Button("Delete the selected report permanently", className="btn btn-danger"),
                                                id="lib-removed-delete", message="Delete this report permanently? It can't be undone.")],
                     className="filter-actions"),
            html.Div(id="lib-removed-msg"),
        ], className="stack-sm"), subtitle="Reports taken out of the library, with who removed them and why. They're kept until an "
                                           "administrator or root deletes them."),
    ])
    for section, allowed in ((review_section, reviewer), (removed_section, manager)):
        if not allowed:
            hidden.append(section)
    if not reviewer:
        hidden.append(html.Span(id="lib-badge-review"))

    publish = [panel("Publish a report", html.Div([
        dcc.RadioItems(id="lib-publish-source", options=[{"label": " A PDF from My files", "value": "files"},
                                                          {"label": " Upload a PDF", "value": "upload"}],
                       value="files", inline=True, className="option-list"),
        html.Div(dcc.Dropdown(id="lib-publish-file", options=my_pdfs, value=chosen,
                              placeholder="Pick one of your PDF reports" if my_pdfs else "You have no PDFs in My files yet"),
                 id="lib-publish-file-wrap"),
        html.Div([dcc.Upload(html.Div(["Drop a PDF here, or ", html.Span("choose one from your computer", className="text-link")]),
                             id="lib-publish-upload", className="upload-zone", accept=".pdf", max_size=MAX_UPLOAD),
                  html.Div(id="lib-publish-upload-name", className="guide-text")], id="lib-publish-upload-wrap", hidden=True),
        html.Div([_field("Title", dcc.Input(id="lib-publish-title", className="text-input", maxLength=200), "span-2"),
                  _field("Topic", dcc.Dropdown(id="lib-publish-topic", options=list(ind.TOPICS) + ["Other"], placeholder="Optional")),
                  _field("Summary (what it covers, for readers)", dcc.Textarea(id="lib-publish-summary", className="text-area", maxLength=2000), "span-2"),
                  _field("Year its data covers", dcc.Input(id="lib-publish-year", type="number", className="text-input", placeholder="Optional"))],
                 className="grid-3"),
        html.P(["Write reports with the ", dcc.Link("report template", href="/library?tab=template", className="text-link"),
                " and check them there first, so their tables can be read into the dashboard."], className="guide-text"),
        html.P("Publishing makes a copy everyone can read in User reports, marked ★ Unreviewed until a reviewer has read it. Only "
               "PDFs can be published: export anything else as a PDF first. The copy can't be edited; to correct it, publish a new "
               "version and remove the old one.", className="guide-text"),
        html.Button("Publish to the Report Library", id="lib-publish", className="btn btn-primary", n_clicks=0),
        dcc.Loading(html.Div(id="lib-publish-msg"), type="dot"),
    ], className="form-stack"))]

    template = [
        panel("Report templates", html.Div([
            html.Div([
                _template_card("Word report template", "A report with a title page, sections and example tables already in the right "
                               "format. Opens in Word, Google Docs or LibreOffice.", "/library/template/report", "HDS-report-template.docx"),
                _template_card("Excel tables template", "For reports that are mostly tables: one table per sheet, bordered and ready to "
                               "export to PDF.", "/library/template/tables", "HDS-tables-template.xlsx"),
                _template_card("Example PDF", "What a finished report looks like once exported. Every table in it extracts cleanly.",
                               "/library/template/example", "HDS-report-example.pdf", viewer="/viewer?example=1"),
            ], className="template-cards"),
            html.P("Download a template, write your report in it, export it as a PDF, check it below, then publish it. Reports that "
                   "follow the template have their tables read straight into the dashboard, each linked to its page.", className="guide-text"),
        ], className="stack-sm"), subtitle="Use these for every report you plan to publish, so its tables can be read reliably."),
        panel("The rules every table follows", html.Ol([html.Li([html.Span(rule), html.Span(f" {why}", className="rule-why")])
                                                         for rule, why in RULES], className="template-rules"),
              subtitle="The templates already follow them; keep to them when you add or change tables."),
        panel("Check a PDF before you publish it", html.Div([
            dcc.RadioItems(id="lib-check-source", options=[{"label": " A PDF from My files", "value": "files"},
                                                            {"label": " Upload a PDF", "value": "upload"}],
                           value="files", inline=True, className="option-list"),
            html.Div(dcc.Dropdown(id="lib-check-file", options=my_pdfs, placeholder="Pick one of your PDF reports"), id="lib-check-file-wrap"),
            html.Div(dcc.Upload(html.Div(["Drop a PDF here, or ", html.Span("choose one from your computer", className="text-link")]),
                                id="lib-check-upload", className="upload-zone", accept=".pdf", max_size=MAX_UPLOAD),
                     id="lib-check-upload-wrap", hidden=True),
            html.Div(id="lib-check-name", className="guide-text"),
            html.Button("Check it", id="lib-check", className="btn btn-primary", n_clicks=0),
            dcc.Store(id="lib-check-job"),
            dcc.Interval(id="lib-check-poll", interval=1500, disabled=True),
            html.Div(id="lib-check-result"),
        ], className="form-stack"), subtitle="Reads the PDF exactly as the dashboard will when its tables are imported, and lists every "
                                             "table it found, the page it's on, and anything to fix. Nothing is saved or published."),
    ]
    info = [how_it_works([
        ("Read a report", ["Annual reports lists the Household Diary Study reports; User reports lists reports people have published, "
                           "with ★ Unreviewed on any no reviewer has read yet. Each line has Open (the dashboard's PDF viewer) and "
                           "Download links.", SORT_TABLE, OPEN_PAGE]),
        ("See a user report's details", ["Click a report in User reports to show its details underneath: title, summary, who published it "
                                         "and when, whether it's been reviewed, topic, the year its data covers, pages and file, with Open and Download. The buttons under the details depend on your account:",
                                         ["Mark as reviewed (reviewers): takes the ★ off once you've read it.",
                                          "Remove from the library (its author, administrators and root): type why, then press the "
                                          "button. The report is hidden, not deleted, and the reason is kept.",
                                          "Extract its tables into the data (accounts that can propose changes): see step 5.",
                                          "Delete permanently (administrators and root): asks you to confirm first."]]),
        ("Write a report that reads cleanly: the Template tab", ["Download the Word report template or the Excel tables template, write "
                                                                 "your report in it, and export it as a PDF. The ten rules on the tab "
                                                                 "(a caption above each table, units under it, borders on every cell, …) "
                                                                 "are what let the dashboard read your tables.",
                                                                 "Check a PDF before you publish it: choose one of your PDFs in My files or "
                                                                 "upload one, and press Check it. A minute or so later you get a verdict, "
                                                                 "every table found (number, title, page, rows, values, units) and a list "
                                                                 "of what to fix. Nothing is saved or published."]),
        ("Publish a report: the Publish tab", ["Choose A PDF from My files (pick it from the list) or Upload a PDF (drop it on the box). "
                                               "Fill in the Title, and optionally the Topic, a Summary for readers and the year its data "
                                               "covers, then press Publish to the Report Library. It appears in User reports straight "
                                               "away, marked ★ Unreviewed, and reviewers get an alert in their top bar. You can also "
                                               "publish from My files: open a report there and choose Publish to the Report Library."]),
        ("Bring a report's tables into the data", ["Extract its tables into the data reads every captioned table in the PDF, with the "
                                                   "page it's on, and turns them into a draft request on the Requests page. Nothing "
                                                   "changes until you submit that request and a reviewer approves it. Reports made with "
                                                   "the template extract best."]),
        ("Reviewer and administrator tabs", [["Awaiting review (reviewers): every report still marked ★, with a count on the tab. "
                                              "Open one and read it, then click its row and press Mark the selected report as reviewed.",
                                              "Removed (administrators and root): reports taken out of the library, with why. Click "
                                              "one, then Put the selected report back, or Delete the selected report permanently.",
                                              "Annual reports, for root: Add an annual report (drop the PDF, give its edition id, "
                                              "fiscal year and title, then Add to the annual reports), and Extract tables from an "
                                              "annual report (pick it, then Extract its tables)."]]),
    ], page="the Report Library"), about_card("About the Report Library", [
        "PDF reports published into the dashboard for everyone to read. Annual reports are the Household Diary Study reports "
        "themselves; only the root account adds a new one. User reports are published by anyone from their own work, built in "
        "the dashboard or uploaded.",
        "A user report appears straight away, because publishing it doesn't change any data. Until a reviewer has read it, it "
        "carries a ★ Unreviewed star, and reviewers are alerted.",
        "A report's tables can be brought into the dashboard's data: the extraction reads every captioned table from the PDF, "
        "with the pages it's on, and saves a draft change request. Once a reviewer approves it, the tables appear across the "
        "dashboard, and their sources link straight to the report's pages.",
        "Published reports are kept until an administrator or root deletes them. Their authors, administrators and root can "
        "take one out of the library (it's kept, with the reason, under Removed).",
    ])]

    return html.Div([
        page_header(NAME, "Published reports: the annual Household Diary Study reports, and reports people have shared.", eyebrow="Explore"),
        dcc.Store(id="lib-changed", data=0),
        dcc.Store(id="lib-selected"),
        dcc.Store(id="lib-import-job"),
        dcc.Interval(id="lib-import-poll", interval=2000, disabled=True),
        html.Div(id="lib-import-status", role="status"),
        subpages("library", [
            Subpage("annual", "Annual reports", annual),
            Subpage("user", "User reports", user_reports),
            Subpage("review", "Awaiting review", [review_section], badge="lib-badge-review") if reviewer else None,
            Subpage("removed", "Removed", [removed_section]) if manager else None,
            Subpage("template", "Template", template),
            Subpage("publish", "Publish", publish),
            Subpage("about", "About", info),
        ], tab if tab else ("publish" if chosen else "")),
        html.Div(hidden, hidden=True),
    ], className="stack")


def _template_card(title: str, text: str, href: str, filename: str, viewer: Optional[str] = None) -> html.Div:
    """One template to download (and, for the example, to open in the viewer)."""
    actions = [html.A("⤓ Download", href=href, className="btn btn-primary template-btn", title=filename)]
    if viewer:
        actions.append(dcc.Link("Open", href=viewer, className="btn btn-ghost template-btn"))
    return html.Div([html.H3(title, className="template-title"), html.P(text, className="guide-text"),
                     html.Div(filename, className="template-file"), html.Div(actions, className="template-actions")], className="template-card")


def _check_result(report: dict) -> html.Div:
    """A PDF check, for the person: the verdict, every table found (number, title, page, rows, values, units), and what to fix."""
    tables = report["tables"]
    if report["ready"]:
        verdict = callout(f"Ready: {len(tables)} table{'s' if len(tables) != 1 else ''} found on {report['pages']} pages, every one readable. "
                          "When this report is published, its tables can be brought into the dashboard.", tone="good")
    elif not tables:
        verdict = callout("No tables were found. Every table needs a caption like “Table 1.1 Title” directly above it and borders on "
                          "every cell (see the rules above), and the PDF must be exported, not scanned.", tone="warn")
    else:
        verdict = callout(f"{len(tables)} table(s) found, but some need fixing before they can be read reliably (below).", tone="warn")
    rows = [html.Tr([html.Td(t["table"]), html.Td(t["title"]), html.Td(t["pages"]), html.Td(t["rows"]), html.Td(t["values"]),
                     html.Td(t["units"] or "—"), html.Td(t["read_from"])]) for t in tables]
    table = html.Div(html.Table([html.Thead(html.Tr([html.Th(h) for h in ("Table", "Title", "Page", "Rows", "Values", "Units", "Read from")])),
                                 html.Tbody(rows)], className="preview-table"), className="preview-scroll") if rows else None
    problems = html.Ul([html.Li(([html.Strong("Must fix: ")] if p["serious"] else []) + [f"Page {p['page']}: " if p.get("page") else "", p["message"]],
                                className="problem") for p in sorted(report["problems"], key=lambda p: not p["serious"])],
                       className="problem-list") if report["problems"] else None
    return html.Div([verdict, table, html.H3("What to fix", className="subhead") if problems else None, problems], className="stack-sm")


def _links(view: str, download: str) -> dict:
    return {"open": f"[Open]({view})", "download": f"[Download]({download})"}


def _columns(spec: list[tuple[str, str]]) -> list[dict]:
    return [{"name": n, "id": i, **({"presentation": "markdown"} if i in ("open", "download") else {})} for n, i in spec]


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for the lists, selection, review and removal, publishing, annual reports, table extraction and the Template tab."""
    register_template_callbacks(app)

    @app.callback(
        Output("lib-annual", "data"), Output("lib-annual", "columns"),
        Output("lib-user", "data"), Output("lib-user", "columns"),
        Output("lib-review", "data"), Output("lib-review", "columns"),
        Output("lib-badge-review", "children"),
        Output("lib-removed", "data"), Output("lib-removed", "columns"),
        Output("lib-annual-extract-pick", "options"),
        Input("lib-changed", "data"),
        Input("refresh-token", "data"),
    )
    def lists(_changed, _refresh):
        """Any change or Refresh data -> every list, the reviewers' count and the extraction picker."""
        store, user = documents(), current_user()
        extracted = {d.report_id: d for d in source_library().documents(verify=False) if d.report_id and d.category == "annual"}
        annual_rows = [{
            "edition": d.report_id or "—", "year": d.fiscal_year, "title": d.title, "pages": d.page_count,
            "status": "In the data" if d.report_id else "Not extracted",
            **(_links(viewer_href(doc=d.key), f"/source-pdf/{d.key}?download=1") if d.available else {"open": "", "download": "Not on this server"}),
        } for d in extracted.values()]
        unextracted_files = [d for d in source_library().documents(verify=False) if d.status == "not extracted"]
        annual_rows += [{"edition": "—", "year": None, "title": d.title, "pages": None, "status": "Never extracted (no data)",
                         **_links(viewer_href(doc=d.key), f"/source-pdf/{d.key}?download=1")} for d in unextracted_files]
        pending = [d for d in store.list("annual") if d.report_id not in extracted]
        annual_rows += [{"edition": d.report_id, "year": d.fiscal_year, "title": d.title, "pages": d.pages,
                         "status": "Waiting for its tables to be imported" if d.meta.get("imported_request") else "Added; tables not imported yet",
                         **_links(viewer_href(pub=d.id), f"/library/{d.id}/pdf?download=1")} for d in pending]
        annual_rows.sort(key=lambda r: -(r["year"] or 0))
        annual_cols = _columns([("Edition", "edition"), ("Year", "year"), ("Title", "title"), ("Pages", "pages"), ("Status", "status"),
                                ("Open", "open"), ("Download", "download")])

        def user_row(d):
            """One user report as a table row (★ until a reviewer has read it)."""
            return {"id": d.id, "title": ("★ " if not d.reviewed else "") + d.title, "author": d.author, "published": d.published_at[:10],
                    "review": f"Reviewed by {d.reviewed_by}" if d.reviewed_by else "★ Unreviewed", "topic": d.topic, "pages": d.pages,
                    **_links(viewer_href(pub=d.id), f"/library/{d.id}/pdf?download=1")}
        user_cols = _columns([("Title", "title"), ("Author", "author"), ("Published", "published"), ("Review", "review"), ("Topic", "topic"),
                              ("Pages", "pages"), ("Open", "open"), ("Download", "download")])
        user_rows = [user_row(d) for d in store.list("user")]
        review_rows = sorted([user_row(d) for d in store.list("user", unreviewed_only=True)], key=lambda r: r["published"]) if user.can("review") else []
        count = store.unreviewed_count() if user.can("review") else 0
        removed_rows = [{"id": d.id, "title": d.title, "category": "Annual" if d.category == "annual" else "User", "author": d.author,
                         "removed": (d.removed_at or "")[:10], "by": d.removed_by, "reason": d.removed_reason,
                         **_links(viewer_href(pub=d.id), f"/library/{d.id}/pdf?download=1")}
                        for d in store.list(include_removed=True) if not d.published] if user.can("manage_library") else []
        removed_cols = _columns([("Title", "title"), ("Category", "category"), ("Author", "author"), ("Removed", "removed"), ("By", "by"),
                                 ("Why", "reason"), ("Open", "open"), ("Download", "download")])
        picks = [{"label": f"{d.report_id} · {d.title}", "value": d.id} for d in pending if not d.meta.get("imported_request")]
        return (annual_rows, annual_cols, user_rows, user_cols, review_rows, user_cols, (str(count) if count else ""),
                removed_rows, removed_cols, picks)

    @app.callback(Output("lib-selected", "data"), Input("lib-user", "active_cell"), State("lib-user", "derived_viewport_data"),
                  prevent_initial_call=True)
    def select(active, rows):
        """User reports row clicked -> that report is selected."""
        row = picked_row(active, rows)
        return row.get("id") if row else no_update

    @app.callback(
        Output("lib-detail", "children"), Output("lib-mark", "hidden"), Output("lib-remove-wrap", "hidden"),
        Output("lib-delete-btn", "hidden"), Output("lib-extract", "hidden"),
        Input("lib-selected", "data"), Input("lib-changed", "data"),
    )
    def detail(selected, _changed):
        """Selected report -> its details, and the actions this account may take on it."""
        doc, user = documents().get(selected), current_user()
        if doc is None or not doc.published:
            return callout("Select a report in the list above to see its details."), True, True, True, True
        facts = [("Published", f"{doc.published_at[:10]} by {doc.author}"),
                 ("Review", f"Reviewed by {doc.reviewed_by} on {(doc.reviewed_at or '')[:10]}" if doc.reviewed_by else "★ Not reviewed yet"),
                 ("Topic", doc.topic), ("Year its data covers", doc.fiscal_year), ("Pages", doc.pages), ("File", doc.filename)]
        if doc.meta.get("imported_request"):
            facts.append(("Tables", f"Sent for review as change request #{doc.meta['imported_request']}"))
        body = html.Div([
            html.H3(doc.title, className="subhead"),
            html.P(doc.summary, className="guide-text") if doc.summary else None,
            html.Dl([p for k, v in facts if v for p in (html.Dt(k), html.Dd(str(v)))], className="facts"),
            html.Div([dcc.Link("Open in the viewer", href=viewer_href(pub=doc.id), className="source-link"),
                      html.A("Download PDF", href=f"/library/{doc.id}/pdf?download=1", className="source-link")], className="source-actions"),
        ], className="stack-sm")
        can_remove = doc.author_id == user.id or user.can("manage_library")
        can_extract = user.can("contribute") and not doc.meta.get("imported_request")
        return body, not (user.can("review") and not doc.reviewed), not can_remove, not user.can("manage_library"), not can_extract

    @app.callback(
        Output("lib-changed", "data"), Output("lib-action-msg", "children"), Output("lib-review-msg", "children"),
        Output("lib-removed-msg", "children"),
        Input("lib-mark", "n_clicks"), Input("lib-remove", "n_clicks"), Input("lib-delete", "submit_n_clicks"),
        Input("lib-review-mark", "n_clicks"), Input("lib-removed-restore", "n_clicks"), Input("lib-removed-delete", "submit_n_clicks"),
        State("lib-selected", "data"), State("lib-remove-reason", "value"),
        State("lib-review", "active_cell"), State("lib-review", "derived_viewport_data"),
        State("lib-removed", "active_cell"), State("lib-removed", "derived_viewport_data"),
        State("lib-changed", "data"),
        prevent_initial_call=True,
    )
    def act(_m, _r, _d, _rm, _rs, _rd, selected, reason, review_cell, review_rows, removed_cell, removed_rows, changed):
        """Mark reviewed / Remove / Delete / Restore -> done by the store (which checks this account may), and every list refreshes."""
        store, user, trigger = documents(), current_user(), ctx.triggered_id
        if not (ctx.triggered and ctx.triggered[0]["value"]):
            return no_update, no_update, no_update, no_update

        def picked(cell, rows):
            """The id of the row selected in a table (None when nothing is)."""
            return picked_row(cell, rows).get("id")

        messages = {"lib-action-msg": no_update, "lib-review-msg": no_update, "lib-removed-msg": no_update}
        where = {"lib-mark": "lib-action-msg", "lib-remove": "lib-action-msg", "lib-delete": "lib-action-msg",
                 "lib-review-mark": "lib-review-msg", "lib-removed-restore": "lib-removed-msg", "lib-removed-delete": "lib-removed-msg"}[trigger]
        try:
            if trigger in ("lib-mark", "lib-review-mark"):
                doc = store.mark_reviewed(user, selected if trigger == "lib-mark" else picked(review_cell, review_rows))
                messages[where] = callout(f"“{doc.title}” is marked as reviewed.", tone="good")
            elif trigger == "lib-remove":
                doc = store.remove(user, selected, reason)
                messages[where] = callout(f"“{doc.title}” is out of the library. Administrators can still find it under Removed.", tone="good")
            elif trigger in ("lib-delete", "lib-removed-delete"):
                target = selected if trigger == "lib-delete" else picked(removed_cell, removed_rows)
                store.delete(user, target)
                messages[where] = callout("The report has been deleted permanently.", tone="good")
            elif trigger == "lib-removed-restore":
                doc = store.restore(user, picked(removed_cell, removed_rows))
                messages[where] = callout(f"“{doc.title}” is back in the library.", tone="good")
        except DocumentError as exc:
            messages[where] = callout(str(exc), tone="warn")
            return no_update, *messages.values()
        return bump(changed), *messages.values()

    @app.callback(Output("lib-publish-file-wrap", "hidden"), Output("lib-publish-upload-wrap", "hidden"), Input("lib-publish-source", "value"))
    def publish_source(source):
        """From My files or Upload -> show that picker."""
        return source == "upload", source != "upload"

    @app.callback(Output("lib-publish-upload-name", "children"), Input("lib-publish-upload", "filename"))
    def upload_name(name):
        """A PDF dropped -> its name under the drop zone."""
        return f"Ready to publish: {name}" if name else None

    @app.callback(Output("lib-annual-file", "children"), Input("lib-annual-upload", "filename"))
    def annual_name(name):
        """An annual report's PDF dropped -> its name under the drop zone."""
        return f"Ready to add: {name}" if name else None

    @app.callback(
        Output("lib-publish-msg", "children"), Output("lib-changed", "data", allow_duplicate=True),
        Input("lib-publish", "n_clicks"),
        State("lib-publish-source", "value"), State("lib-publish-file", "value"), State("lib-publish-upload", "contents"),
        State("lib-publish-upload", "filename"), State("lib-publish-title", "value"), State("lib-publish-summary", "value"),
        State("lib-publish-topic", "value"), State("lib-publish-year", "value"), State("lib-changed", "data"),
        prevent_initial_call=True,
    )
    def publish(n, source, file_id, contents, filename, title, summary, topic, year, changed):
        """Publish -> a user report from one of your PDFs or an upload (the store checks it's a PDF and that you may publish)."""
        if not n:
            return no_update, no_update
        user = current_user()
        try:
            if source == "upload":
                data = _decode(contents)
                if data is None or len(data) > MAX_UPLOAD:  # the widget's limit only runs in the browser
                    raise DocumentError(f"Please upload a PDF no larger than {MAX_UPLOAD // 2**20} MB.")
                name = str(filename or "report.pdf")
            else:
                item, data = library().read_bytes(user, file_id)  # only your own files
                name = (item.meta or {}).get("filename") or f"{item.name}.pdf"
            doc = documents().publish(user, data, filename=name, title=title or "", summary=summary or "", topic=topic or "",
                                      category="user", fiscal_year=_year(year), meta={"source": source, "data_version": data_service().version})
        except (DocumentError, LibraryError) as exc:
            return callout(str(exc), tone="warn"), no_update
        return (html.Div([callout(f"“{doc.title}” is published in User reports, marked ★ Unreviewed until a reviewer reads it.", tone="good"),
                          dcc.Link("Open it in the viewer", href=viewer_href(pub=doc.id), className="source-link")],
                         className="stack-sm"), bump(changed))

    @app.callback(
        Output("lib-annual-msg", "children"), Output("lib-changed", "data", allow_duplicate=True),
        Input("lib-annual-add", "n_clicks"),
        State("lib-annual-upload", "contents"), State("lib-annual-upload", "filename"), State("lib-annual-id", "value"),
        State("lib-annual-year", "value"), State("lib-annual-title", "value"), State("lib-changed", "data"),
        prevent_initial_call=True,
    )
    def add_annual(n, contents, filename, report_id, year, title, changed):
        """Add to the annual reports (root) -> the PDF joins Annual reports, ready for its tables to be extracted."""
        if not n:
            return no_update, no_update
        report_id, title = as_text(report_id, 40), as_text(title, 200)  # text boxes; anything else came from elsewhere
        if report_id.strip().upper().startswith(USER_REPORT_PREFIX):
            return callout(f"Edition ids starting with {USER_REPORT_PREFIX} are kept for user reports. Use one such as FY2026.", tone="warn"), no_update
        if (report_id or "").strip() in {d.report_id for d in source_library().documents(verify=False) if d.report_id}:
            return callout(f"The edition {report_id} is already in the data. Use a new id.", tone="warn"), no_update
        data = _decode(contents)
        try:
            if data is None or len(data) > MAX_UPLOAD:
                raise DocumentError(f"Please upload the report's PDF (at most {MAX_UPLOAD // 2**20} MB).")
            doc = documents().publish(current_user(), data, filename=str(filename or "report.pdf"), title=title or f"{report_id} report",
                                      category="annual", fiscal_year=_year(year), report_id=(report_id or "").strip())
        except DocumentError as exc:
            return callout(str(exc), tone="warn"), no_update
        return callout(f"{doc.report_id} is in Annual reports. Next, extract its tables so a reviewer can approve them into the data.",
                       tone="good"), bump(changed)

    @app.callback(
        Output("lib-import-job", "data"), Output("lib-import-poll", "disabled"), Output("lib-import-status", "children"),
        Input("lib-extract", "n_clicks"), Input("lib-annual-extract", "n_clicks"),
        State("lib-selected", "data"), State("lib-annual-extract-pick", "value"),
        prevent_initial_call=True,
    )
    def extract(_n_user, _n_annual, selected, annual_pick):
        """Extract tables -> a background job reads the PDF and saves a draft change request (needs `contribute`; annual: root)."""
        if not (ctx.triggered and ctx.triggered[0]["value"]):
            return no_update, no_update, no_update
        user, store = current_user(), documents()
        doc = store.get(annual_pick if ctx.triggered_id == "lib-annual-extract" else selected)
        refused = None
        if doc is None or not doc.published:
            refused = "Pick a report first."
        elif not user.can("contribute"):
            refused = "Only Analyst, Reviewer and Root accounts can bring tables into the data."
        elif doc.category == "annual" and not user.can("publish_annual"):
            refused = "Only the root account can import an annual report's tables."
        elif doc.meta.get("imported_request"):
            refused = f"This report's tables were already sent for review (change request #{doc.meta['imported_request']})."
        if refused:
            audit("extract report tables", category="security" if "Only" in refused else "data", target=str(getattr(doc, "id", "")),
                  outcome="denied" if "Only" in refused else "failed", detail={"reason": refused})
            return no_update, True, callout(refused, tone="warn")
        path = store.file(doc)
        if path is None:
            return no_update, True, callout("The report's PDF is missing from storage.", tone="warn")
        report_id = doc.report_id if doc.category == "annual" else f"{USER_REPORT_PREFIX}{doc.id}"
        year = doc.fiscal_year or int(doc.published_at[:4])
        try:
            job = jobs.submit(run_import, doc=doc, path=path, report_id=report_id, fiscal_year=year, user=user,
                              imports_dir=current_app_imports(), repo=current_repo(), requests=data_service().requests, documents=store,
                              owner=user.id)
        except jobs.Busy as exc:
            return no_update, True, callout(str(exc), tone="warn")
        audit("extract report tables", category="data", target=f"{doc.category} {doc.id}: {doc.title}", detail={"report_id": report_id})
        return ({"id": job, "title": doc.title}, False,
                callout(f"Reading the tables of “{doc.title}”. A long report takes a few minutes; you can keep working.", tone="info"))

    @app.callback(
        Output("lib-import-status", "children", allow_duplicate=True), Output("lib-import-poll", "disabled", allow_duplicate=True),
        Output("lib-changed", "data", allow_duplicate=True),
        Input("lib-import-poll", "n_intervals"), State("lib-import-job", "data"), State("lib-changed", "data"),
        prevent_initial_call=True,
    )
    def poll(_n, job, changed):
        """Every 2 s while extracting -> its progress; when done, a link to the draft request."""
        if not isinstance(job, dict):
            return no_update, True, no_update
        state = jobs.status(str(job.get("id")), owner=current_user().id)
        if state["state"] == "running":
            return callout(f"Reading the tables of “{job.get('title')}” ({state.get('seconds', 0)} s so far)…", tone="info"), False, no_update
        if state["state"] == "done":
            r = state["result"]
            flags = ([callout(f"⚑ This report prints a different number for {r['revisions']:,} year(s) that earlier reports also printed. "
                              "Once approved, its numbers replace the older ones everywhere. The request lists examples; check them "
                              "against both PDFs.", tone="warn")] if r.get("revisions") else []) + \
                    ([callout(f"⚑ {r['renamed']} table(s) look like an older table under a new title. The request names them; their "
                              "history won't join up with the older table until a link is added.", tone="warn")] if r.get("renamed") else [])
            return (html.Div([callout(f"Found {r['tables']} tables ({r['values']:,} values, {r['issues']} issues to check). They're saved as draft "
                                      f"change request #{r['request_id']}: open it, check it against the PDF, and submit it for review.", tone="good"),
                              *flags,
                              dcc.Link(f"Open request #{r['request_id']} →", href=f"/requests?id={r['request_id']}", className="text-link")],
                             className="stack-sm"), True, bump(changed))
        if state["state"] == "failed":
            return callout(f"The tables couldn't be read: {state.get('error', 'unknown error')}", tone="warn"), True, bump(changed)
        return callout("That extraction is no longer running.", tone="warn"), True, no_update


def register_template_callbacks(app: Dash) -> None:
    """The Template tab: My files or upload, and the PDF check (a background job only its owner can read)."""

    @app.callback(Output("lib-check-file-wrap", "hidden"), Output("lib-check-upload-wrap", "hidden"), Input("lib-check-source", "value"))
    def check_source(source):
        """From My files or Upload -> show that picker."""
        return source == "upload", source != "upload"

    @app.callback(Output("lib-check-name", "children"), Input("lib-check-upload", "filename"))
    def check_name(name):
        """A PDF dropped -> its name under the drop zone."""
        return f"Ready to check: {name}" if name else None

    @app.callback(
        Output("lib-check-job", "data"), Output("lib-check-poll", "disabled"), Output("lib-check-result", "children"),
        Input("lib-check", "n_clicks"),
        State("lib-check-source", "value"), State("lib-check-file", "value"), State("lib-check-upload", "contents"),
        prevent_initial_call=True,
    )
    def start_check(n, source, file_id, contents):
        """Check it -> read the PDF in the background the way the import pipeline will (nothing is saved)."""
        if not n:
            return no_update, no_update, no_update
        user = current_user()
        try:
            if source == "upload":
                data = _decode(contents)
                if data is None or len(data) > MAX_UPLOAD:
                    raise ValueError(f"Please upload a PDF no larger than {MAX_UPLOAD // 2**20} MB.")
            else:
                _item, data = library().read_bytes(user, file_id)  # only your own files
        except (ValueError, LibraryError) as exc:
            return None, True, callout(str(exc), tone="warn")
        try:
            job = jobs.submit(check_bytes, data, owner=user.id)
        except jobs.Busy as exc:
            return None, True, callout(str(exc), tone="warn")
        audit("check report against template", category="report", target=str(file_id if source != "upload" else "upload"),
              detail={"bytes": len(data)})
        return {"id": job}, False, callout("Reading the PDF… a long report takes a minute or two.", tone="info")

    @app.callback(
        Output("lib-check-result", "children", allow_duplicate=True), Output("lib-check-poll", "disabled", allow_duplicate=True),
        Input("lib-check-poll", "n_intervals"), State("lib-check-job", "data"),
        prevent_initial_call=True,
    )
    def poll_check(_n, job):
        """Every 1.5 s while checking -> progress; then the verdict, the tables found and what to fix."""
        if not isinstance(job, dict):
            return no_update, True
        state = jobs.status(str(job.get("id")), owner=current_user().id)
        if state["state"] == "running":
            return callout(f"Reading the PDF… ({state.get('seconds', 0)} s so far)", tone="info"), False
        if state["state"] == "done":
            return _check_result(state["result"]), True
        if state["state"] == "failed":
            return callout(f"The PDF couldn't be checked: {state.get('error', 'unknown error')}", tone="warn"), True
        return callout("That check is no longer running.", tone="warn"), True


def current_app_imports():
    """Where report extractions are stored (models/report_import.py)."""
    from flask import current_app

    return current_app.extensions["cx_imports"]


def _decode(contents) -> Optional[bytes]:
    """A dcc.Upload data URL's bytes, or None."""
    try:
        return base64.b64decode(str(contents).split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        return None


def _year(value) -> Optional[int]:
    """A year from a number box (browser input), or None."""
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 1900 < year < 2200 else None
