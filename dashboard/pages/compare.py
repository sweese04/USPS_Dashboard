"""Follow one table's rows across every report that printed it."""
from __future__ import annotations

from typing import Callable, Optional

import plotly.graph_objects as go
import polars as pl
from dash import Dash, Input, Output, State, ctx, dcc, html

from dashboard import command_hub as hub
from dashboard import table_graphs as tg
from dashboard.components import (
    CHART_HOVER, CHART_TYPE, CTRL_K, LARGE_TABLE_PAGE, OPEN_PAGE, PICK_MANY, PICK_ONE, SAVE_CHART, Subpage, about_card, how_it_works, chart_type_picker, context_line, data_table, graph, page_header, panel, short_list, showing,
    subpages, table_columns,
)
from dashboard.library_view import register_save_chart, save_button
from dashboard.sources_view import markdown_pdf_link, source_library, source_line, sources_list
from dashboard.state import FILTER_STORE, STATE_INPUTS
from dashboard.theme import DIRECT_LABEL_LIMIT, GRID, SURFACE, color_map, empty_figure, end_labels, fit_axes, label_axes, restyle, short_label, value_axis_title
from models import table_guide
from models.repository import VALUE_MEASURE, AnalyticsRepository, HdsFilters
from models.sources import series_sources
from models.table_shape import from_cells

PATH = "/compare"
NAME = "Compare Across Years"
ICON = "↗"

DEFAULT_ROWS = 3
HUB = "compare-table"
# Topics in report order (chapters, then the appendix sections), for the hub's category list.
TOPIC_ORDER = [t.label for t in (*table_guide.TOPICS.values(), *table_guide.APPENDIX_SECTIONS.values())]


def layout(tab: str = "", pick: str = "", show: str = "", **_kwargs) -> html.Div:
    """Tabs: Over time (pickers and chart), Graphs (the whole table across reports), Values (the numbers and how they were
    picked), About.

    ``?pick=`` (a table to open, from the AI assistant's open_view buttons) and ``?show=`` (a graph to bring up top on the
    Graphs tab) are untrusted: checked in the callbacks, ignored when unknown.
    """
    over_time = [
        html.Div(
            [
                hub.command_hub(
                    HUB,
                    "Table",
                    title="Tables across reports",
                    placeholder="Search tables printed in two or more reports",
                    nav_label="Topics",
                    shortcut=True,
                    class_name="span-2",
                ),
                hub.command_hub("compare-measure", "Column", title="Column", placeholder="Search this table's columns", persist=False),
                hub.command_hub(
                    "compare-rows", "Rows", title="Rows to plot", placeholder="Search the rows and pick as many as you like",
                    nav_label="Row groups", persist=False, class_name="span-2",
                ),
                html.Div(
                    [
                        html.Label("Editions", className="field-label"),
                        dcc.Checklist(
                            id="compare-editions",
                            options=[{"label": " Show every report's value", "value": "all"}],
                            value=[],
                        ),
                    ]
                ),
            ],
            className="card controls grid-3",
        ),
        panel(
            "Over time",
            graph("compare-chart", height=380),
            subtitle="Each year shows the value from the newest report that printed it, because later reports include the Postal "
                     "Service's corrections. Tick \"Show every report's value\" to see every printing instead, which reveals where "
                     "earlier figures were later revised.",
            actions=html.Div([chart_type_picker("compare-chart-type"), save_button("compare")], className="panel-actions-row"),
        ),
        html.Div(id="compare-source-line"),
    ]
    graphs = [dcc.Store(id="compare-open", data=pick if isinstance(pick, str) else None), tg.gallery("compare", show=show, controls=html.Div(
        [
            html.Div([html.Span("Table", className="field-label"), html.Div(id="compare-tg-table", className="tg-table-name")]),
            html.Div([
                html.Label("Earlier printings", className="field-label"),
                dcc.Checklist(id="compare-tg-editions", options=[{"label": " Show them as hollow dots", "value": "all"}], value=[]),
            ]),
        ],
        className="card controls grid-2",
    ))]
    values = [
        context_line("compare-context"),
        panel("Values", _linked_table("compare-values"),
              subtitle="Every value on the chart, with the report it was taken from and the page it's printed on (opens the PDF "
                       "there). Select a column heading to sort by it."),
        panel("Sources", html.Div(id="compare-sources"),
              subtitle="The printed tables behind the chart, with their pages and links to open or download each report's PDF."),
        panel("How these numbers are put together", html.Div(id="compare-method"),
              subtitle="Exactly which printed values were used for the chart, and which were passed over."),
    ]
    info = [
        how_it_works([
            ("Pick a table", [PICK_ONE, CTRL_K,
                              "The Table picker lists only tables printed in two or more reports, grouped by topic. Choosing one fills the "
                              "Column and Rows pickers with that table's own columns and rows, and starts you off with its first column "
                              "and first few rows. The table you pick is remembered while the tab is open."]),
            ("Pick the column to follow", ["The Column picker lists the table's columns. You follow one column at a time; pick another "
                                           "and the chart and values redraw for it."]),
            ("Pick the rows", [PICK_MANY, "The Rows picker lists the table's rows, with its row groups down the left. Pick as many as "
                                          "you like: each row you pick becomes one line on the chart."]),
            ("Choose which printings to show", ["Most years were printed by more than one report. Normally each year shows the value from "
                                                "the newest report that printed it. Tick “Show every report's value” to draw every "
                                                "printing instead, so you can see where an earlier figure was later changed."]),
            tg.how_step("the table picked on the Over time tab, across every report that printed it,"),
            ("Earlier printings on the Graphs tab", ["Tick “Show them as hollow dots” to add every earlier report's value to the graphs "
                                                     "over time. The line keeps the newest value for each year; a hollow dot of the same "
                                                     "colour off the line marks a year a later report revised."]),
            ("Read the chart", ["The years run along the bottom and the values up the side, in the table's units (named on the axis). "
                                "Each row you picked is its own coloured line, named at its end, or in a legend when there are many. "
                                "A gap means no report printed that year.", CHART_HOVER, CHART_TYPE]),
            ("Save the chart and check its source", [SAVE_CHART, "The line under the chart names the newest printed table it uses, with "
                                                                 "a link to open that report at the page.", OPEN_PAGE]),
            ("The Values tab", ["Everything on the chart, as numbers:",
                                ["Showing: a one-line reminder of the table, column and rows you picked.",
                                 "Values: one line per value on the chart, with the year, the report it came from and a “Printed on” "
                                 "link to that page. Click a column heading to sort by it.",
                                 "Sources: every printed table behind the chart, with its pages.",
                                 "How these numbers are put together: how many values were used and how many older printings were "
                                 "passed over."]]),
        ], page="Compare Across Years"),
        about_card("About Compare Across Years", [
            "Follow any table that was printed in more than one report, with its values lined up by the year they describe rather "
            "than the report they appeared in.",
            "Most Household Diary Study tables are repeated each year, and each report usually reprints a few earlier years for "
            "comparison. This page puts all of those printings together so you can follow one row, such as advertising mail "
            "received, across the whole history of the study. Pick a table, the column you want to follow, and as many rows as you like.",
            "Unlike the Topics page, nothing here is joined across renamed tables or cleaned up: every value is exactly as printed, "
            "which makes this the right place to check a number or to see where the Postal Service later restated an earlier year.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Follow any table printed in more than one report, lined up by the year each value describes."),
            subpages("compare", [
                Subpage("chart", "Over time", over_time),
                Subpage("graphs", "Graphs", graphs),
                Subpage("values", "Values", values),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Run this page's default queries at startup."""
    repo.get_comparable_tables(filters)


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the table list, its columns and rows, the chart, and the Graphs tab."""
    for hub_id in (HUB, "compare-measure", "compare-rows"):
        hub.register(app, hub_id)

    def graphs_for(title_key, editions, filter_state):
        """The picked table across every report that printed it, read for the Graphs tab."""
        if not (isinstance(title_key, str) and title_key):
            return tg.Loaded(None, empty="Pick a table on the Over time tab to see its graphs here.")
        info = repo.get_title_info(title_key)
        cells = repo.get_chart_cells(title_key=title_key, filters=HdsFilters.from_state(filter_state))
        shape = from_cells(cells, title=info.get("title") or "", table_number=info.get("table_number") or "", units=info.get("units") or "")
        return tg.Loaded(shape, "years", editions="all" in (editions if isinstance(editions, list) else []))

    tg.register(app, repo, "compare", [Input(HUB, "data"), Input("compare-tg-editions", "value")], graphs_for, page="compare",
                name=lambda key, _editions: repo.get_title_info(key)["title"] if isinstance(key, str) and key else "Table graphs")

    @app.callback(Output("compare-tg-table", "children"), Input(HUB, "data"))
    def graphs_table(title_key):
        """Table picked -> its name above the Graphs tab (the picker itself is on the Over time tab)."""
        if not (isinstance(title_key, str) and title_key):
            return "None yet: pick one on the Over time tab."
        info = repo.get_title_info(title_key)
        return f"{info.get('table_number') or ''} · {info.get('title') or title_key}"

    @app.callback(Output("compare-context", "children"), Input(HUB, "data"), Input("compare-measure", "data"), Input("compare-rows", "data"))
    def context(title_key, measure, rows):
        """Over time choices -> the "Showing: ..." line on the Values tab."""
        if not (title_key and rows):
            return "Pick a table and rows on the Over time tab to see their values here."
        catalog = repo.get_title_catalog()
        match = catalog.filter(catalog["title_key"] == title_key)
        return showing(match["title"].item() if match.height else str(title_key), measure, short_list(rows))
    register_save_chart(app, "compare", "compare-chart", [State(HUB, "data")],
                        lambda key: repo.get_title_info(key)["title"] if key else "Compare chart", page="compare")

    @app.callback(
        Output(f"{HUB}-catalog", "data"),
        Output(HUB, "data"),
        *STATE_INPUTS,
        State(HUB, "data"),
        State("compare-open", "data"),
    )
    def table_options(filter_state, _refresh, current, opened):
        """Filters -> tables printed in 2+ reports (keeping the current pick if it's still there; on first load, a table named
        in the address by an assistant button)."""
        tables = repo.get_comparable_tables(HdsFilters.from_state(filter_state))
        catalog = topic_catalog(tables, lambda row: [f"{row['reports']} reports", f"FY{row['first_year']}–FY{row['last_year']}"])
        keys = tables["title_key"].to_list()
        if ctx.triggered_id is None and opened in keys:
            current = opened
        return catalog, current if current in keys else (keys[0] if keys else None)

    @app.callback(
        Output("compare-measure-catalog", "data"),
        Output("compare-measure", "data"),
        Output("compare-rows-catalog", "data"),
        Output("compare-rows", "data"),
        Input(HUB, "data"),
        State(FILTER_STORE, "data"),
    )
    def series_options(title_key, filter_state):
        """Table picked -> its columns and rows (first column, first few rows chosen)."""
        if not title_key:
            return [], None, [], []
        options = repo.get_compare_options(title_key, HdsFilters.from_state(filter_state))
        measures, rows = options["measures"], options["rows"]
        return measure_catalog(options), measures[0] if measures else None, rows_catalog(options), rows[:DEFAULT_ROWS]

    @app.callback(
        Output("compare-chart", "figure"),
        Output("compare-values", "data"),
        Output("compare-values", "columns"),
        Output("compare-method", "children"),
        Output("compare-sources", "children"),
        Output("compare-source-line", "children"),
        Input(HUB, "data"),
        Input("compare-measure", "data"),
        Input("compare-rows", "data"),
        Input("compare-editions", "value"),
        Input("compare-chart-type", "value"),
        *STATE_INPUTS,
    )
    def update_series(title_key, measure, rows, editions, chart_type, filter_state, _refresh):
        """Choices -> the chart, the values table (each value linked to its PDF page), the explanation, sources and source line."""
        if not (title_key and measure and rows):
            return empty_figure("Pick a table, a column and at least one row to draw the chart"), [], [], None, None, None
        all_editions = "all" in (editions or [])
        filters = HdsFilters.from_state(filter_state)
        df = repo.get_compare_series(title_key, rows, measure, filters, all_editions=all_editions)
        info = repo.get_title_info(title_key)
        srcs = series_sources(repo, title_key, rows, measure, filters, all_editions=all_editions)
        available = source_library().available()
        columns = table_columns(df, labels={"value": value_axis_title(info["units"], common_unit(df))})
        records = df.to_dicts()
        page_of = {}
        for src in srcs:  # one printed table per report for a title, normally; the first part's page if it ran over several
            page_of.setdefault(src.report_id, src)
        for record in records:
            src = page_of.get(record.get("report_id"))
            record["source_pdf"] = (markdown_pdf_link(src.report_id, src.page_start, src.report_id in available, f"{src.pages.capitalize()}")
                                    if src and src.from_pdf else "")
        if records:
            columns.append({"name": "Printed on", "id": "source_pdf", "presentation": "markdown"})
        figure = restyle(_figure(df, info, measure, all_editions=all_editions), chart_type)
        return (figure, records, columns, _method(repo, title_key, rows, measure, df, filter_state, all_editions),
                sources_list(srcs, available, intro="Each printing of this table that supplied a value on the chart, with the pages "
                                                    "it's on in its report. Open a report at that page to check the numbers."),
                source_line(srcs, available, "the Values tab"))


def _linked_table(table_id: str):
    """A values table whose markdown links (to report PDFs) open in the same tab (the viewer's Back button returns here)."""
    table = data_table(table_id, page_size=LARGE_TABLE_PAGE)
    table.markdown_options = {"link_target": "_self", "html": False}
    return table


def _method(repo: AnalyticsRepository, title_key: str, rows: list[str], measure: str, df, filter_state, all_editions: bool) -> html.Div:
    """Nothing here is calculated; say which printed values were picked, and how many were passed over."""
    if df.is_empty():
        return html.P("No values have been published for these rows yet.", className="guide-text")
    reports = sorted(df["report_id"].unique().to_list())
    lines = [
        html.Li(f"The chart shows {df.height:,} value{'s' if df.height != 1 else ''} for {df['series'].n_unique()} "
                f"row{'s' if df['series'].n_unique() != 1 else ''} of the \"{measure}\" column, covering the years "
                f"{df['data_year'].min()} to {df['data_year'].max()}. They were taken from {len(reports)} "
                f"report{'s' if len(reports) != 1 else ''}: {', '.join(reports)}."),
    ]
    if all_editions:
        lines.append(html.Li("Every report's value is being shown, so a year printed by several reports appears once for each of them. "
                             "Where those values differ, the Postal Service restated the earlier figure in a later report, usually "
                             "because of revised survey weights or corrections."))
    else:
        every = repo.get_compare_series(title_key, rows, measure, HdsFilters.from_state(filter_state), all_editions=True)
        restated = every.height - df.height
        lines.append(html.Li(
            "Reports often reprint earlier years for comparison, so each year uses the value from the newest report that printed "
            "it, since that report includes any later corrections. "
            + (f"{restated:,} older printing{'s' if restated != 1 else ''} of the same years "
               f"{'were' if restated != 1 else 'was'} passed over. Tick \"Show every report's value\" to see them."
               if restated else "None of the years shown here was printed by more than one report, so nothing was passed over.")
        ))
    lines.append(html.Li("The values themselves are exactly as printed in the reports. Nothing on this page is averaged, rescaled or "
                         "forecast; for forecasts, open the same table on Future Insights."))
    return html.Ul(lines, className="guide-list")


def topic_catalog(tables, badges: Callable[[dict], list]) -> dict:
    """Hub catalog of title-linked tables, grouped by the topic of their newest edition.

    `tables` needs title_key, title, table_number and last_year (the newest report's fiscal year).
    """
    items = [
        hub.item(
            row["title_key"],
            row["title"] or "Untitled",
            category=table_guide.topic(row["last_year"], row["table_number"], row["title"]),
            number=row["table_number"],
            badges=badges(row),
        )
        for row in tables.iter_rows(named=True)
    ]
    counts: dict[str, int] = {}
    for entry in items:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    order = {label: i for i, label in enumerate(TOPIC_ORDER)}
    topics = sorted(counts, key=lambda label: (order.get(label, len(order)), label))
    return hub.catalog([hub.category(t, t, counts[t]) for t in topics], items)


def measure_catalog(options: dict) -> dict:
    """Hub catalog of a table's columns (from `get_compare_options`), most values first."""
    counts = options.get("measure_counts", {})
    return hub.catalog([], [
        hub.item(m, m, description=f"{counts[m]:,} values" if m in counts else None)
        for m in options["measures"]
    ])


def rows_catalog(options: dict) -> dict:
    """Multi-select hub catalog of a table's rows, grouped by row group, longest history first."""
    years = options.get("row_years", {})
    badges = {key: [f"{n} year{'s' if n != 1 else ''} of data"] for key, n in years.items()}
    return hub.grouped(options["rows"], badges=badges, multi=True)


def common_unit(df) -> str:
    """'%' or '$' only when every plotted value carries it; mixed tables get no unit."""
    if "unit" not in df.columns or df.is_empty():
        return ""
    units = set(df["unit"].to_list())
    return units.pop() or "" if len(units) == 1 else ""


def split_group(series: list[str]) -> tuple[Optional[str], dict[str, str]]:
    """Common 'Group › ' prefix becomes the legend title; entries keep just the row."""
    groups = {s.split(" › ", 1)[0] for s in series if " › " in s}
    if len(groups) == 1 and all(" › " in s for s in series):
        group = groups.pop()
        return group, {s: s.split(" › ", 1)[1] for s in series}
    return None, {s: s for s in series}


def _figure(df, info: dict, measure: str, *, all_editions: bool) -> go.Figure:
    if df.is_empty():
        return empty_figure()
    all_series = df["series"].unique(maintain_order=True).to_list()
    colors = color_map(all_series)
    group, names = split_group(all_series)
    unit = common_unit(df)
    suffix = "%" if unit == "%" else ""
    prefix = "$" if unit == "$" else ""
    y_title = value_axis_title(info["units"], unit)
    if measure != VALUE_MEASURE:
        y_title = f"{measure} · {y_title}"
    fig = go.Figure()
    groups = ["series", "report_id"] if all_editions else ["series"]
    for key, part in df.group_by(groups, maintain_order=True):
        series = key[0]
        name = f"{names[series]} · {key[1]}" if all_editions else names[series]
        fig.add_trace(
            go.Scatter(
                x=part["data_year"].to_list(),
                y=part["value"].to_list(),
                customdata=part["report_id"].to_list(),
                name=short_label(name),
                legendgroup=series,
                mode="lines+markers",
                line=dict(color=colors[series], width=1.5 if all_editions else 3),
                marker=dict(size=6 if all_editions else 9, line=dict(color=SURFACE, width=2)),
                opacity=0.75 if all_editions else 1,
                hovertemplate=f"<b>{name}</b><br>%{{x}}: {prefix}%{{y:,}}{suffix}<br>{y_title}<br>From the %{{customdata}} report<extra></extra>",
            )
        )
    if not all_editions and len(all_series) <= DIRECT_LABEL_LIMIT:
        last = df.sort("data_year").group_by("series", maintain_order=True).agg(pl.col("data_year").last(), pl.col("value").last())
        end_labels(fig, [(names[s], x, y, colors[s]) for s, x, y in last.iter_rows()])
    fig.update_layout(hovermode="closest", yaxis=dict(gridcolor=GRID), xaxis=dict(dtick=2))
    fit_axes(fig, pad=0.04)
    return label_axes(fig, x_title="Year", y_title=y_title, legend_title=group or "Row", suffix=suffix, prefix=prefix)
