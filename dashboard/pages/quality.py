"""What the extraction flagged for review, and every number a newer report changed.

Tabs: Issues (the extraction's flags, filtered by kind), Revisions (a newer report printed a different number for a year an
older report also printed; the newest one is used everywhere, so the older one is listed here: models/table_links.revisions),
Issue types, About.

Callbacks (Input -> what changes): filters -> issue counts; kinds picked -> the issue list; reports picked or the rounding
box -> the revisions list and its summary line.
"""
from __future__ import annotations

import polars as pl
from dash import Dash, Input, Output, dcc, html

from dashboard.components import (
    LARGE_TABLE_PAGE, OPEN_PAGE, SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages,
    table_columns,
)
from dashboard.sources_view import markdown_pdf_link, source_library
from dashboard.state import STATE_INPUTS, as_strings
from models import table_links
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/quality"
NAME = "Data Quality"
ICON = "◎"

# What each `hds_issues.kind` means, shown next to the counts.
KINDS = {
    "uncaptioned_grid": "A ruled box on the page with no \"Table\" caption above it. These are usually labels from a chart or a "
                        "highlighted callout rather than real tables, so they are recorded but not loaded as data.",
    "continuation": "A grid without its own caption that was joined to the table before it, because the table was split or ran "
                    "onto the next page. This is routine and usually needs no action.",
    "duplicate_table": "A reprinted copy of a table that had already been extracted from the same report. The copy was skipped so "
                       "its numbers aren't counted twice.",
    "text_fallback": "A captioned table that had no ruling lines, so it was read from the spacing of its text instead. Columns can "
                     "occasionally shift with this method, so it is worth comparing with the PDF.",
    "caption_without_table": "A \"Table\" caption with no table found underneath it. The table may be an image, or laid out in a way "
                             "the extraction couldn't recognize, so its numbers are missing from the dashboard.",
    "cell": "A cell that should hold one number but doesn't, for example because two values were printed so close together that "
            "they merged. The number in the dashboard may be wrong until someone checks it.",
    "no_values": "A table that was found but produced no numeric cells at all, so nothing from it can be charted.",
    "page_error": "A page of the PDF that couldn't be read at all. Any tables on it are missing from the dashboard.",
}
REVIEW_KINDS = ["cell", "caption_without_table", "text_fallback", "no_values", "page_error"]
NEWEST_REPORTS = 2  # the Revisions tab starts on the changes the newest reports made


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Issues (the list, filtered by kind), Revisions (numbers newer reports changed), Issue types (counts and what each
    means), About."""
    issues = [
        panel(
            "Issues",
            subtitle="Each flagged issue with its report, table and page. Open the report at that page to check it against the "
                     "original. Choose which kinds to show with the picker.",
            body=html.Div(
                [
                    dcc.Dropdown(
                        id="quality-kinds",
                        options=list(KINDS),
                        value=REVIEW_KINDS,
                        multi=True,
                        placeholder="Showing every kind of issue; pick kinds to narrow the list",
                    ),
                    _linked(data_table("quality-issues", page_size=LARGE_TABLE_PAGE)),
                ],
                className="stack",
            ),
        ),
    ]
    revisions = [
        panel(
            "Revisions",
            subtitle="Reports reprint earlier years, sometimes with a different number. The newest report's number is used everywhere; "
                     "each line here is a year where an older report printed something else. Open either report at its page to compare.",
            body=html.Div(
                [
                    html.Div([
                        html.Div([html.Label("Changed by", className="field-label", htmlFor="quality-rev-reports"),
                                  dcc.Dropdown(id="quality-rev-reports", multi=True, placeholder="Every report")], className="span-2"),
                        dcc.Checklist(id="quality-rev-rounding", options=[{"label": " Include rounding-sized changes (such as 19 against 20)",
                                                                           "value": "on"}], value=[], className="option-list"),
                    ], className="grid-3"),
                    html.Div(id="quality-rev-summary"),
                    _linked(data_table("quality-revisions", page_size=LARGE_TABLE_PAGE)),
                ],
                className="stack",
            ),
        ),
    ]
    types = [
        panel("Issue types", data_table("quality-summary"),
              subtitle="How many issues of each kind were found across all the reports, and what each kind means."),
    ]
    info = [
        how_it_works([
            ("Choose which kinds of issue to list", ["The box above the Issues list holds the kinds of issue being shown. It starts with "
                                                     "the kinds most likely to affect a number. Click the box to add another kind from the "
                                                     "list, or click the × on a kind to take it out. Empty the box to list every kind. "
                                                     "The list updates as you change it."]),
            ("Read the Issues list", ["One line per issue: the report and table it's in, the page, what kind of issue it is and a short "
                                      "description, with a link to open the report at that page.", SORT_TABLE, OPEN_PAGE]),
            ("The Revisions tab", ["Every year where a newer report printed a different number from an older one. The newest number is "
                                   "the one the dashboard uses, everywhere. It starts on the changes the two newest reports made; pick "
                                   "other reports under “Changed by”, or empty the box for every report. Rounding-sized changes (19 "
                                   "against 20) are hidden unless you tick the box.", "Each line gives the table, row, column and year, "
                                   "both numbers with their report, table and a link to the page, and, for numbers carried over from an "
                                   "older table when the FY2024 and FY2025 reports renamed or re-measured it, how that was done.", SORT_TABLE]),
            ("The Issue types tab", ["How many issues of each kind were found across all the reports, and what each kind means, so you "
                                     "can decide which kinds to look at."]),
            ("When you find a real error", ["Open the report at the page to compare the number with what was printed. If the dashboard's "
                                            "number is wrong, propose a fix with Add data → Correct cells (accounts that can propose "
                                            "changes); a reviewer approves it before it's published."]),
        ], page="Data Quality"),
        about_card("About Data Quality", [
            "Every problem the PDF extraction noticed while reading the reports, so that anyone can check the affected numbers "
            "against the original documents.",
            "Reading tables out of hundreds of PDF pages is never perfect. Instead of hiding the rough edges, the extraction records "
            "anything it wasn't sure about. Issue types counts each kind of issue and explains what it means. The Issues list starts "
            "with the kinds most likely to affect a number; routine notes such as tables that continue onto the next page are hidden "
            "by default but can be added back with the picker.",
            "If you find a real error, you can propose a correction on the Add data page so that a reviewer can approve the fix.",
            "Revisions lists the other kind of difference: two reports that printed different numbers for the same year. That isn't "
            "an extraction mistake (later reports correct earlier estimates, and FY2025's new survey restated several years), but "
            "it is worth knowing, because the newest number replaces the older one everywhere. New reports imported from the "
            "Report Library are checked the same way before a reviewer approves them.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Every problem the PDF extraction noticed, so the affected numbers can be checked against the reports."),
            subpages("quality", [
                Subpage("issues", "Issues", issues),
                Subpage("revisions", "Revisions", revisions),
                Subpage("types", "Issue types", types),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def _linked(table):
    """A table whose markdown links (to report PDFs) open in the same tab (the viewer's Back button returns here)."""
    table.markdown_options = {"link_target": "_self", "html": False}
    return table


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Run this page's default queries at startup."""
    repo.get_issue_summary(filters)
    repo.get_issues(filters, tuple(REVIEW_KINDS))


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the summary and the issue list."""
    @app.callback(
        Output("quality-summary", "data"),
        Output("quality-summary", "columns"),
        *STATE_INPUTS,
    )
    def update_summary(filter_state, _refresh):
        """Filters -> issue counts by type, with what each type means."""
        summary = repo.get_issue_summary(HdsFilters.from_state(filter_state))
        rows = [{**row, "meaning": KINDS.get(row["kind"], "")} for row in summary.to_dicts()]
        return rows, table_columns(summary) + [{"name": "Meaning", "id": "meaning"}]

    @app.callback(
        Output("quality-issues", "data"),
        Output("quality-issues", "columns"),
        Input("quality-kinds", "value"),
        *STATE_INPUTS,
    )
    def update_issues(kinds, filter_state, _refresh):
        """Types picked and filters -> the matching issues, each linked to its page of the report's PDF."""
        issues = repo.get_issues(HdsFilters.from_state(filter_state), tuple(as_strings(kinds)))
        available = source_library().available()
        rows = [{**r, "pdf": markdown_pdf_link(r["report"], r["page"], r["report"] in available, f"Open page {r['page']}") if r.get("page") else ""}
                for r in issues.to_dicts()]
        columns = table_columns(issues) + ([{"name": "In the PDF", "id": "pdf", "presentation": "markdown"}] if rows else [])
        return rows, columns


    @app.callback(
        Output("quality-rev-reports", "options"),
        Output("quality-rev-reports", "value"),
        *STATE_INPUTS,
    )
    def revision_reports(_filters, _refresh):
        """Data refreshed -> the reports that changed an earlier number (newest first), starting on the newest ones."""
        found = table_links.revisions(repo)
        changed = set(found["new_report"].to_list()) if not found.is_empty() else set()
        made = [r for r in reversed(list(repo.get_report_ids())) if r in changed]  # newest report first
        return [{"label": r, "value": r} for r in made], made[:NEWEST_REPORTS]

    @app.callback(
        Output("quality-revisions", "data"),
        Output("quality-revisions", "columns"),
        Output("quality-rev-summary", "children"),
        Input("quality-rev-reports", "value"),
        Input("quality-rev-rounding", "value"),
        *STATE_INPUTS,
    )
    def update_revisions(reports, rounding, _filters, _refresh):
        """Reports picked, rounding box -> the revisions they made, each with links to both printings."""
        found = table_links.revisions(repo)
        if found.is_empty():
            return [], [], callout("No report has printed a different number for a year another report also printed.")
        picked = [r for r in (reports or []) if isinstance(r, str)] if isinstance(reports, list) else []
        if picked:
            found = found.filter(pl.col("new_report").is_in(picked))
        small = found.filter(pl.col("rounding")).height
        if "on" not in as_strings(rounding):
            found = found.filter(~pl.col("rounding"))
        available = source_library().available()

        def printed_in(report, table, page):
            """"FY2025 Table 5.1, page 33", linked to that page when the report's PDF is on this server."""
            label = f"{report} Table {table}" + (f", page {page}" if page else "")
            return (markdown_pdf_link(report, page, report in available, label) if page else "") or label

        rows = [{
            "title": r["title"], "row": r["series"], "measure": r["measure"], "year": r["data_year"],
            "new": r["new_value"], "new_from": printed_in(r["new_report"], r["new_table"], r["new_page"]),
            "old": r["old_value"], "old_from": printed_in(r["old_report"], r["old_table"], r["old_page"]),
            "pct": round(r["pct"], 1) if r["pct"] is not None else None, "how": table_links.kind_label(r["old_how"] or r["new_how"]),
        } for r in found.sort(["title", "series", "measure", "data_year"]).iter_rows(named=True)]
        columns = [{"name": "Table", "id": "title"}, {"name": "Row", "id": "row"}, {"name": "Column", "id": "measure"},
                   {"name": "Year", "id": "year", "type": "numeric"}, {"name": "Number used", "id": "new", "type": "numeric"},
                   {"name": "Printed in", "id": "new_from", "presentation": "markdown"},
                   {"name": "Older number", "id": "old", "type": "numeric"}, {"name": "Printed in ", "id": "old_from", "presentation": "markdown"},
                   {"name": "Change (%)", "id": "pct", "type": "numeric"}, {"name": "Carried over", "id": "how"}]
        hidden = "" if "on" in as_strings(rounding) else f" {small:,} rounding-sized changes are hidden."
        summary = callout(f"{len(rows):,} numbers changed by {', '.join(picked) if picked else 'any report'}.{hidden}")
        return rows, columns if rows else [], summary
