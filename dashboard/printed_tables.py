"""Trends → As printed: any extracted table, laid out exactly as it was printed in its report (formerly the Table Explorer).

`content(pick, show)` is the tab: the report-and-table picker, the table's facts (its PDF pages, units, how it was read),
its cells as printed, the table drawn as graphs (dashboard/table_graphs.py), and what the table measures. `register(app,
repo, follow)` adds its callbacks through Trends' gated app. This is the place to check a number against the original page:
nothing here is joined, converted or corrected.

Over time follows a table *title* across every report that printed it; this tab shows one report's printing of a table.
It opens on the newest printing of the table picked on Over time (the `follow` store) and moves with that pick whenever it
changes; a table picked here (any report, any table) stays until it does. A table named in the address (?table=) wins on
first load.

Callbacks (Input -> what changes): refresh, a report opened in the picker, or the Over time pick -> the picker's tables and
the table shown (on first load, a table named in the address); a table picked (or refresh) -> its facts, what it measures and
its cells; the table -> its graphs.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlencode

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard import table_graphs as tg
from dashboard.components import CTRL_K, OPEN_PAGE, PICK_ONE, SORT_TABLE, callout, data_table, panel
from dashboard.sources_view import pdf_links, source_library, sources_list
from dashboard.state import REFRESH_STORE
from models import table_guide
from models.forecast import MIN_POINTS
from models.repository import AnalyticsRepository
from models.sources import Source, table_source
from models.table_shape import from_cells

HUB = "tables-table"
SEEN = "tables-followed"   # the Over time pick this tab last reacted to ({"key": title_key}); None until the first look

HOW = ("The As printed tab", [
    PICK_ONE, CTRL_K,
    "Open any table from any report, exactly as it was printed. The tab opens on the newest report's printing of the table picked on "
    "the Over time tab, and follows it when you pick another there. To see a different printing or table, use the picker: it lists "
    "the reports down the left (newest first); click one, then pick a table, or search by title or number. Under the picker: the table's facts (its PDF pages, with links to open "
    "the report there, its units and source note, and whether it was read from ruled lines or from the spacing of the text), its "
    "cells as printed, the table drawn as graphs, and what the table measures and how it changed over the years.",
    "Nothing here is joined, converted or corrected, so this is the place to check a number against the original page. To propose a "
    "correction, use Add data → Correct cells.", OPEN_PAGE, SORT_TABLE])


def content(pick: str = "", show: str = "") -> list:
    """The As printed tab: the picker, the table's facts and cells, its graphs, and what it measures.

    `pick` (a table id to open, from Trends' ``?table=``: the AI assistant's open_view buttons and old Table Explorer links)
    and `show` (a graph to bring up top) are untrusted: checked in the callbacks, ignored when unknown.
    """
    table = [
        html.Div(
            hub.command_hub(
                HUB,
                "Report · Table",
                title="Data directory",
                placeholder="Search this report's tables by title or table number",
                nav_label="Reports",
            ),
            className="card controls",
        ),
        html.Div(id="tables-meta"),
        panel("Values", data_table("tables-grid"),
              subtitle="Every cell's text exactly as it was extracted from the report, including any symbols, footnote marks or "
                       "spacing it was printed with. Nothing here has been rounded, renamed or corrected."),
    ]
    guide = [html.Div(id="tables-guide")]
    return [
        *table,
        html.Div([dcc.Store(id="tables-open", data=pick if isinstance(pick, str) else None), dcc.Store(id=SEEN),
                  tg.gallery("tables", show=show)]),
        *guide,
    ]


def how() -> tuple:
    """The As printed tab's step for Trends' About tab."""
    return HOW


def register(app: Dash, repo: AnalyticsRepository, follow: str) -> None:
    """Callbacks for the lazy report/table catalog, showing a table, and its graphs. `follow` is the id of the store holding
    the title_key picked on Over time (Trends' table picker), which this tab follows."""
    hub.register(app, HUB)

    def graphs_for(table_id, _filter_state):
        """The open table, read for the Graphs tab (one report's printing)."""
        table = repo.get_table(table_id) if isinstance(table_id, str) and table_id else None
        if table is None:
            return tg.Loaded(None, empty="Pick a report and a table on the Table tab to see its graphs here.")
        shape = from_cells(repo.get_chart_cells(table_id=table_id), title=table["title"] or "", table_number=table["table_number"],
                           units=table["units"] or "")
        return tg.Loaded(shape, "table")

    tg.register(app, repo, "tables", [Input(HUB, "data")], graphs_for, page="trends",
                name=lambda table_id: (lambda t: f"{t['report_id']} {t['table_number']}: {t['title']}" if t else "Table graph")(
                    repo.get_table(table_id) if isinstance(table_id, str) and table_id else None))

    @app.callback(
        Output(f"{HUB}-catalog", "data"),
        Output(HUB, "data"),
        Output(SEEN, "data"),
        Input(REFRESH_STORE, "data"),
        Input(f"{HUB}-browse", "data"),
        Input(follow, "data"),
        State(HUB, "data"),
        State("tables-open", "data"),
        State(SEEN, "data"),
    )
    def table_catalog(_refresh, browse, followed, current, opened, seen):
        """Reports down the side; the open report's tables in the grid (one report at a time). The table shown follows the
        Over time pick: on the first look and whenever that pick changes, its newest printing (unless the table shown is
        already a printing of it); a refresh keeps the table picked here. On first load, a table named in the address
        (?table=, from an assistant button or an old Table Explorer link) is opened instead, if it exists. Browsing a
        report only lists its tables. Every value is from the browser: checked before use."""
        reports = repo.get_filter_options()["reports"]
        if ctx.triggered_id == f"{HUB}-browse" and browse in reports:
            return _catalog(repo, reports, browse), no_update, no_update
        key = followed if isinstance(followed, str) and followed else None
        first = not isinstance(seen, dict)
        if first and isinstance(opened, str) and opened and repo.get_table(opened):
            current = opened
        elif first or key != seen.get("key"):
            current = _follow(repo, key, current)
        table = repo.get_table(current) if isinstance(current, str) and current else None
        report_id = table["report_id"] if table else (reports[-1] if reports else None)
        catalog = _catalog(repo, reports, report_id)
        if table is None:
            current = catalog["items"][0]["value"] if catalog["items"] else None  # first table of the newest report
        return catalog, current, {"key": key}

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
        table = repo.get_table(table_id) if table_id else None  # the store is the browser's: get_table refuses anything but text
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


def _follow(repo: AnalyticsRepository, title_key: Optional[str], current) -> Optional[str]:
    """The table to show for the Over time pick `title_key`: `current` when it's already a printing of that title (an older
    edition picked here, or one named in the address), otherwise the newest printing; `current` when there's nothing to follow."""
    if not title_key:
        return current
    table = repo.get_table(current) if isinstance(current, str) and current else None
    if table is not None and table.get("title_key") == title_key:
        return current
    return repo.get_newest_printing(title_key) or current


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
