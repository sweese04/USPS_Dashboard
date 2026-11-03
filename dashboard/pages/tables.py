"""Browse any extracted table, laid out as it was printed in its report."""
from __future__ import annotations

import re

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard.components import callout, data_table, page_header, panel
from dashboard.state import REFRESH_STORE
from models import table_guide
from models.forecast import MIN_POINTS
from models.repository import AnalyticsRepository

PATH = "/tables"
NAME = "Table Explorer"
ICON = "▤"

HUB = "tables-table"


def layout(**_kwargs) -> html.Div:
    """The report/table picker, then the table's facts, background and cells."""
    return html.Div(
        [
            page_header(NAME, "Pick a report and one of its tables to see the extracted values."),
            html.Div(
                hub.command_hub(
                    HUB,
                    "Report · Table",
                    title="Data directory",
                    placeholder="Search this report's tables by title or number",
                    nav_label="Reports",
                    shortcut=True,
                ),
                className="card controls",
            ),
            html.Div(id="tables-meta"),
            panel("Values", data_table("tables-grid"), subtitle="Cell text exactly as extracted."),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the lazy report/table catalog and showing a table."""
    hub.register(app, HUB)

    @app.callback(
        Output(f"{HUB}-catalog", "data"),
        Output(HUB, "data"),
        Input(REFRESH_STORE, "data"),
        Input(f"{HUB}-browse", "data"),
        State(HUB, "data"),
    )
    def table_catalog(_refresh, browse, current):
        """Reports down the side; the open report's tables in the grid (one report at a time)."""
        reports = repo.get_filter_options()["reports"]
        if ctx.triggered_id == f"{HUB}-browse" and browse in reports:
            return _catalog(repo, reports, browse), no_update
        table = repo.get_table(current) if current else None
        report_id = table["report_id"] if table else (reports[-1] if reports else None)
        catalog = _catalog(repo, reports, report_id)
        if table is None:
            current = catalog["items"][0]["value"] if catalog["items"] else None  # first table of the newest report
        return catalog, current

    @app.callback(
        Output("tables-meta", "children"),
        Output("tables-grid", "data"),
        Output("tables-grid", "columns"),
        Input(HUB, "data"),
        Input(REFRESH_STORE, "data"),
    )
    def show_table(table_id, _refresh):
        """Table picked -> its facts, the About this table guide and its cells as printed."""
        table = repo.get_table(table_id) if table_id else None
        if table is None:
            return callout("No table selected. Load reports with `python -m etl.load_hds`."), [], []
        grid = repo.get_table_grid(table_id)
        if "Group" in grid.columns and not any(grid["Group"].to_list()):
            grid = grid.drop("Group")  # table has no row groups
        columns = [{"name": name.strip(), "id": name} for name in grid.columns]
        info = html.Div([_meta(table), _guide(table, repo.get_table_context(table_id))], className="stack")
        return info, grid.to_dicts(), columns


def _catalog(repo: AnalyticsRepository, reports: list[str], report_id) -> dict:
    counts = repo.get_report_table_counts()
    categories = [hub.category(r, r, counts.get(r, 0)) for r in reversed(reports)]  # newest first
    tables = repo.get_report_tables(report_id) if report_id else None
    items = [
        hub.item(
            row["table_id"],
            row["title"] or "Untitled",
            category=report_id,
            number=row["table_number"],
            page=row["page_start"],
            badges=[
                f"Part {row['part']}" if row["part"] > 1 else None,
                row["units"],
                {"text": "Whitespace layout", "tone": "warn"} if row["method"] == "text" else None,
            ],
        )
        for row in (tables.iter_rows(named=True) if tables is not None else ())
    ]
    return hub.catalog(categories, items, category=report_id, lazy=True)


def _meta(table: dict) -> html.Section:
    facts = [
        ("Units", table["units"]),
        ("Subtitle", table["subtitle"]),
        ("Pages", f"{table['page_start']}" + (f"–{table['page_end']}" if table["page_end"] != table["page_start"] else "")),
        ("Source note", table["notes"]),
        ("Read from", "ruled grid" if table["method"] == "lines" else "whitespace layout (check against the PDF)"),
    ]
    title = f"Table {table['table_number']}: {table['title'] or 'Untitled'}"
    if table["part"] > 1:
        title += f" (part {table['part']})"
    return panel(
        title,
        html.Dl([item for label, value in facts if value for item in (html.Dt(label), html.Dd(value))], className="facts"),
        subtitle=table["report_id"],
    )


def _guide(table: dict, context: dict) -> html.Section:
    """'About this table': what the table is, why USPS tracks it, how to read it, and its history."""
    # Extracted editions are named FY<year>, but tables added through Add data can belong to any edition
    # name ("Q1-update"), so fall back to the edition's recorded fiscal year rather than assume digits.
    found = re.search(r"\d{4}", table["report_id"])
    year = int(found.group()) if found else context.get("fiscal_year") or 0
    guide = table_guide.describe(year, table["table_number"], table["title"], table["units"], table["subtitle"], context["row_groups"])
    body = [
        html.Div(guide.section, className="guide-section"),
        html.P(guide.about, className="guide-lead"),
    ]
    if guide.why:
        body.append(html.P([html.Strong("Why it's tracked: "), guide.why], className="guide-text"))
    if guide.measures:
        body += [html.H3("What the numbers mean", className="guide-heading"), html.Ul([html.Li(m) for m in guide.measures], className="guide-list")]
    if guide.categories:
        body += [
            html.H3("Categories in this table", className="guide-heading"),
            html.Dl([item for name, why in guide.categories for item in (html.Dt(name), html.Dd(why))], className="guide-categories"),
        ]
    body += [html.H3("Across the reports", className="guide-heading"), html.Ul(_history(context), className="guide-list")]
    return panel("About this table", html.Div(body, className="guide"), subtitle="Background from the Household Diary Study guide (understanding_tables.md).")


def _history(context: dict) -> list:
    first, last = context["first_year"], context["last_year"]
    items = []
    if first is not None:
        items.append(html.Li(f"Values describe {first}." if first == last else f"Values describe {first}–{last}."))
    reports = context["reports"] or 0
    if reports >= 2:
        items.append(html.Li([
            f"Printed in {reports} reports (FY{context['first_report']}–FY{context['last_report']}). Follow it over time on ",
            dcc.Link("Compare Across Years", href="/compare"), ".",
        ]))
    else:
        items.append(html.Li("Printed only in this report under this title (USPS sometimes renames tables between editions)."))
    if context["max_row_years"] >= MIN_POINTS:
        items.append(html.Li([
            f"At least one row has {context['max_row_years']} years of data, enough to project forward on ",
            dcc.Link("Future Insights", href="/insights"), ".",
        ]))
    return items
