"""Browse any extracted table, laid out as it was printed in its report."""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlencode

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard import table_graphs as tg
from dashboard.components import CTRL_K, OPEN_PAGE, PICK_ONE, SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages
from dashboard.sources_view import pdf_links, source_library, sources_list
from dashboard.state import REFRESH_STORE
from models import table_guide
from models.forecast import MIN_POINTS
from models.repository import AnalyticsRepository
from models.sources import Source, table_source
from models.table_shape import from_cells

PATH = "/tables"
NAME = "Table Explorer"
ICON = "▤"

HUB = "tables-table"


def layout(tab: str = "", pick: str = "", show: str = "", **_kwargs) -> html.Div:
    """Tabs: Table (the picker, the table's facts and its cells), Graphs (the table drawn as graphs), About this table (what it
    measures), About.

    ``?pick=`` (a table to open, from the AI assistant's open_view buttons) and ``?show=`` (a graph to bring up top on the
    Graphs tab) are untrusted: checked in the callbacks, ignored when unknown.
    """
    table = [
        html.Div(
            hub.command_hub(
                HUB,
                "Report · Table",
                title="Data directory",
                placeholder="Search this report's tables by title or table number",
                nav_label="Reports",
                shortcut=True,
            ),
            className="card controls",
        ),
        html.Div(id="tables-meta"),
        panel("Values", data_table("tables-grid"),
              subtitle="Every cell's text exactly as it was extracted from the report, including any symbols, footnote marks or "
                       "spacing it was printed with. Nothing here has been rounded, renamed or corrected."),
    ]
    guide = [html.Div(id="tables-guide")]
    info = [
        how_it_works([
            ("Open a report, then a table", [PICK_ONE, CTRL_K,
                                             "In this picker the reports run down the left, newest first, with how many tables each has. "
                                             "Click a report to list its tables on the right, then pick one; searching finds a table by "
                                             "its title or number within the open report. When you first arrive, the newest report's "
                                             "first table is open."]),
            ("Read the table's facts", ["The card above the cells names the table and its report, then lists what's known about it:",
                                        ["Printed in: the report's PDF file and the pages the table is on, with links to open it there or download it.",
                                         "Units, Subtitle and Source note, as printed with the table.",
                                         "Read from: whether the table was read from its ruled grid lines (most reliable) or from the "
                                         "spacing of the text (worth checking against the PDF)."], OPEN_PAGE]),
            ("Read the values", ["The Values card shows the table's cells laid out as they were printed: its columns across the top, its "
                                 "rows down the side, and a Group column when the table has row groups. Every cell is the text exactly as "
                                 "it was read from the PDF, so symbols and footnote marks are kept.", SORT_TABLE]),
            tg.how_step("the table open on the Table tab"),
            ("The About this table tab", ["Explains the open table: the section of the report it comes from, what it measures, what its "
                                          "numbers mean and how it changed over the years. It follows whichever table is open on the "
                                          "Table tab."]),
            ("Taking it further", ["To follow one of this table's rows across every report, open the same table on Trends (where you can also forecast it). "
                                   "To propose a correction to a cell, use Add data → Correct cells (accounts that can propose changes)."]),
        ], page="the Table Explorer"),
        about_card("About the Table Explorer", [
            "Open any table from any Household Diary Study report and see its values laid out as they were printed, along with an "
            "explanation of what the table measures and why the Postal Service tracks it (under About this table).",
            "Use the picker to choose a report, then one of its tables; you can also search by a table's title or number. Tables are "
            "shown exactly as they were extracted from the PDF, without any of the joining or cleaning the Topics page does, so this "
            "is the place to check a number against its original source.",
            "Tables marked \"Whitespace layout\" had no ruling lines in the PDF and were read from the spacing of the text, so they "
            "are worth comparing with the original page.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Any table from any Household Diary Study report, laid out exactly as it was printed."),
            subpages("tables", [
                Subpage("table", "Table", table),
                Subpage("graphs", "Graphs", [dcc.Store(id="tables-open", data=pick if isinstance(pick, str) else None),
                                             tg.gallery("tables", show=show)]),
                Subpage("guide", "About this table", guide),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the lazy report/table catalog, showing a table, and its Graphs tab."""
    hub.register(app, HUB)

    def graphs_for(table_id, _filter_state):
        """The open table, read for the Graphs tab (one report's printing)."""
        table = repo.get_table(table_id) if isinstance(table_id, str) and table_id else None
        if table is None:
            return tg.Loaded(None, empty="Pick a report and a table on the Table tab to see its graphs here.")
        shape = from_cells(repo.get_chart_cells(table_id=table_id), title=table["title"] or "", table_number=table["table_number"],
                           units=table["units"] or "")
        return tg.Loaded(shape, "table")

    tg.register(app, repo, "tables", [Input(HUB, "data")], graphs_for, page="tables",
                name=lambda table_id: (lambda t: f"{t['report_id']} {t['table_number']}: {t['title']}" if t else "Table graph")(
                    repo.get_table(table_id) if isinstance(table_id, str) and table_id else None))

    @app.callback(
        Output(f"{HUB}-catalog", "data"),
        Output(HUB, "data"),
        Input(REFRESH_STORE, "data"),
        Input(f"{HUB}-browse", "data"),
        State(HUB, "data"),
        State("tables-open", "data"),
    )
    def table_catalog(_refresh, browse, current, opened):
        """Reports down the side; the open report's tables in the grid (one report at a time). On first load, a table named in
        the address (?pick=, from an assistant button) is opened if it exists."""
        reports = repo.get_filter_options()["reports"]
        if ctx.triggered_id is None and isinstance(opened, str) and opened and repo.get_table(opened):
            current = opened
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
        Output("tables-guide", "children"),
        Output("tables-grid", "data"),
        Output("tables-grid", "columns"),
        Input(HUB, "data"),
        Input(REFRESH_STORE, "data"),
    )
    def show_table(table_id, _refresh):
        """Table picked -> its facts and cells as printed (Table tab), and the About this table guide (its own tab)."""
        table = repo.get_table(table_id) if table_id else None
        if table is None:
            return callout("No table is selected yet. Pick a report and a table above. If the list is empty, no reports have been "
                           "loaded; an administrator can load them with `python -m etl.load_hds`."), \
                callout("Pick a table on the Table tab to read what it measures here."), [], []
        grid = repo.get_table_grid(table_id)
        if "Group" in grid.columns and not any(grid["Group"].to_list()):
            grid = grid.drop("Group")  # table has no row groups
        columns = [{"name": name.strip(), "id": name} for name in grid.columns]
        meta = _meta(table, table_source(repo, table_id), source_library().available())
        return meta, _guide(table, repo.get_table_context(table_id)), grid.to_dicts(), columns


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


def _meta(table: dict, source: Optional[Source] = None, available: frozenset | set = frozenset()) -> html.Section:
    """The table's facts, and where it was printed: its report's PDF and pages, with links to open the PDF there or download it."""
    facts = [
        ("Units", table["units"]),
        ("Subtitle", table["subtitle"]),
        ("Pages", f"{table['page_start']}" + (f"–{table['page_end']}" if table["page_end"] != table["page_start"] else "")),
        ("Source note", table["notes"]),
        ("Read from", "the table's ruled grid lines, which is the most reliable method" if table["method"] == "lines"
         else "the spacing of the text, because the table had no ruling lines (worth checking against the PDF)"),
    ]
    title = f"Table {table['table_number']}: {table['title'] or 'Untitled'}"
    if table["part"] > 1:
        title += f" (part {table['part']})"
    printed = None
    if source is not None and source.from_pdf:
        printed = html.Div([html.Span(f"The {source.report_id} report ({source.source_file}), {source.pages}"),
                            html.Div(pdf_links(source.report_id, source.page_start, source.report_id in available), className="source-actions")],
                           className="source-printed")
    elif source is not None:
        printed = html.Div(sources_list([source], available).children, className="source-printed")
    items = [item for label, value in facts if value for item in (html.Dt(label), html.Dd(value))]
    if printed is not None:
        items = [html.Dt("Printed in"), html.Dd(printed), *items]
    return panel(title, html.Dl(items, className="facts"), subtitle=table["report_id"])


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
    body += [html.H3("Across the reports", className="guide-heading"), html.Ul(_history(context, table.get("title_key")), className="guide-list")]
    return panel("About this table", html.Div(body, className="guide"),
                 subtitle="What this table is, why the Postal Service tracks it, how to read its numbers, and where else it appears. "
                          "This background comes from the dashboard's guide to the Household Diary Study tables."),


def _history(context: dict, title_key: Optional[str]) -> list:
    """"Across the reports": the years the table covers, how many reports printed it, and links to it on Trends."""
    trends = f"/trends?{urlencode({'pick': title_key})}" if title_key else "/trends"
    first, last = context["first_year"], context["last_year"]
    items = []
    if first is not None:
        items.append(html.Li(f"The values in this table describe {first}." if first == last else f"The values in this table describe the years {first} to {last}."))
    reports = context["reports"] or 0
    if reports >= 2:
        items.append(html.Li([
            f"This table was printed in {reports} reports, from FY{context['first_report']} to FY{context['last_report']}. To follow "
            "its rows from one report to the next, open it on ",
            dcc.Link("Trends", href=trends), ".",
        ]))
    else:
        items.append(html.Li("This title appears only in this report. That doesn't always mean the table is new: the Postal Service "
                             "sometimes renames tables between editions, so the same measure may appear under a different title elsewhere."))
    if context["max_row_years"] >= MIN_POINTS:
        items.append(html.Li([
            f"At least one row has {context['max_row_years']} years of data, which is enough to project it forward on ",
            dcc.Link("Trends", href=f"{trends}&forecast=on" if title_key else "/trends?forecast=on"), " (with Forecast ticked).",
        ]))
    return items
