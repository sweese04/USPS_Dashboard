"""What the extraction flagged for review."""
from __future__ import annotations

from dash import Dash, Input, Output, dcc, html

from dashboard.components import (
    LARGE_TABLE_PAGE, OPEN_PAGE, SORT_TABLE, Subpage, about_card, data_table, how_it_works, page_header, panel, subpages, table_columns,
)
from dashboard.sources_view import markdown_pdf_link, source_library
from dashboard.state import STATE_INPUTS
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


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Issues (the list, filtered by kind), Issue types (counts and what each means), About."""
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
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Every problem the PDF extraction noticed, so the affected numbers can be checked against the reports."),
            subpages("quality", [
                Subpage("issues", "Issues", issues),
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
        issues = repo.get_issues(HdsFilters.from_state(filter_state), tuple(kinds or ()))
        available = source_library().available()
        rows = [{**r, "pdf": markdown_pdf_link(r["report"], r["page"], r["report"] in available, f"Open page {r['page']}") if r.get("page") else ""}
                for r in issues.to_dicts()]
        columns = table_columns(issues) + ([{"name": "In the PDF", "id": "pdf", "presentation": "markdown"}] if rows else [])
        return rows, columns
