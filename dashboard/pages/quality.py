"""What the extraction flagged for review."""
from __future__ import annotations

from dash import Dash, Input, Output, dcc, html

from dashboard.components import LARGE_TABLE_PAGE, data_table, page_header, panel, table_columns
from dashboard.state import STATE_INPUTS
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/quality"
NAME = "Data Quality"
ICON = "◎"

# What each `hds_issues.kind` means, shown next to the counts.
KINDS = {
    "uncaptioned_grid": "A ruled box with no 'Table' caption; usually chart data labels or callouts.",
    "continuation": "A grid without a caption joined to the table before it (split or multi-page table).",
    "duplicate_table": "A reprinted copy of a table already extracted; skipped.",
    "text_fallback": "A captioned table with no ruling lines, read from its whitespace layout.",
    "caption_without_table": "A caption with no table found under it.",
    "cell": "A cell that should hold one number but doesn't (e.g. two values merged).",
    "no_values": "A table that produced no data cells.",
    "page_error": "A page that failed to parse.",
}
REVIEW_KINDS = ["cell", "caption_without_table", "text_fallback", "no_values", "page_error"]


def layout(**_kwargs) -> html.Div:
    """Counts by issue type, and the issues themselves filtered by type."""
    return html.Div(
        [
            page_header(NAME, "Problems the PDF extraction flagged, for checking against the source reports."),
            panel("Issue types", data_table("quality-summary")),
            panel(
                "Issues",
                html.Div(
                    [
                        dcc.Dropdown(
                            id="quality-kinds",
                            options=list(KINDS),
                            value=REVIEW_KINDS,
                            multi=True,
                            placeholder="All issue types",
                        ),
                        data_table("quality-issues", page_size=LARGE_TABLE_PAGE),
                    ],
                    className="stack",
                ),
            ),
        ],
        className="stack",
    )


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
        """Types picked and filters -> the matching issues."""
        issues = repo.get_issues(HdsFilters.from_state(filter_state), tuple(kinds or ()))
        return issues.to_dicts(), table_columns(issues)
