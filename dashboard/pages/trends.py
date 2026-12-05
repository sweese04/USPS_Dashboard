"""Trends: follow any table's rows across the years, and project them forward.

The Insights tab (dashboard/insights_view.py, models/insights.py) watches every series of every table at once: when new data
is published it forecasts everything in the background and ranks what moved most, like a market's movers. Every other tab
follows one table, column and set of rows, picked once on the Over time tab:

- Insights: the ticker, the top movers and five graphs of what moved, by move, surprise against the forecast or change in
  the outlook, coloured green (rose) and red (fell); each opens its series on Over time (or its Topics graph).
- All series: every series ranked in one table, following the Insights tab's choices.
- Over time: the pickers, two switches ("Every report's value": every printing, to see where a later report restated a
  year; "Forecast": dashed projections with an 80% likely range, plus the formula, years ahead and the first year to learn
  from), and the graphs (`dashboard/table_graphs.py`): the picked rows' chart big on top (the gallery's lead chart), and
  every other way of drawing the table as cards below, over the years or, with Forecast on, as forecasts. Clicking a card
  brings it up top; changing a choice brings the picked rows' chart back.
- Values: every value on the chart with the report page it was printed on, the sources, how the values were picked,
  and, with Forecast on, the forecast values, how each formula did on recent years and the full working.
- Category tracker: every row of one of the table's row groups forecast and ranked by projected change; clicking a row
  opens it on Over time with Forecast on.
- As printed (dashboard/printed_tables.py, the old Table Explorer): one report's printing of a table, cells exactly as
  printed, with its graphs. It opens on the newest printing of the Over time pick and follows it; its own picker reaches
  any other printing or table.
- About.

Formulas live in `models.forecast` and their explanations in `dashboard/forecast_explain.py`; this page picks the
series, runs them and draws the results. The old Compare Across Years (/compare) and Future Insights (/insights) pages
were merged into this one: their addresses redirect here (`MOVED_FROM`, `moved_to`, installed by the app factory).

Callbacks (Input -> what changes): the Insights tab's (see dashboard/insights_view.py); the As printed tab's (see
dashboard/printed_tables.py); filters/refresh -> the table list; table -> its columns, rows and start years; any
Over time choice -> the graphs (the picked rows' chart and the table's other graphs; a card click swaps one up top) and
the Values tab (values, sources, method, forecast details); Forecast switch -> the forecast controls and the Values tab's
forecast section; table and column -> the tracker's categories; tracker choices -> its chart, table and working; tracker
row -> that row on Over time with Forecast on.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import urlencode

import plotly.graph_objects as go
import polars as pl
from dash import Dash, Input, Output, State, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard import forecast_explain, insights_view, printed_tables
from dashboard import table_graphs as tg
from dashboard.charts import forecast_figure
from dashboard.components import (
    CHART_HOVER, CHART_TYPE, CTRL_K, LARGE_TABLE_PAGE, OPEN_PAGE, PICK_MANY, PICK_ONE, SAVE_CHART, SORT_TABLE, Subpage, about_card,
    bump_clicks, callout, chart_type_picker, context_line, data_table, graph, how_it_works, page_header, panel, short_list, showing,
    subpage_tab_id, subpages, table_columns,
)
from dashboard.sources_view import markdown_pdf_link, source_library, source_line, sources_list
from dashboard.state import FILTER_STORE, STATE_INPUTS
from dashboard.theme import (
    CRITICAL, DIRECT_LABEL_LIMIT, GOOD, GRID, INK, INK_MUTED, NEUTRAL, SURFACE, color_map, empty_figure, end_labels, fit_axes, label_axes,
    restyle, short_label, value_axis_title,
)
from models import forecast as fc
from models import table_guide
from models.repository import ALL_ROWS, VALUE_MEASURE, AnalyticsRepository, HdsFilters
from models import table_links
from models.sources import category_sources, series_sources
from models.table_shape import from_cells

PATH = "/trends"
NAME = "Trends"
SECTION = "Explore"
ICON = "↗"

TABLE = "trends-table"          # the table picker (its choice is kept in session storage under this id)
DEFAULT_ROWS = 3
DEFAULT_HORIZON = 5
FLAT_THRESHOLD = 1.0            # % (or points) of projected change treated as "no clear change"
ON = "on"                       # the value of a ticked switch
# Topics in report order (chapters, then the appendix sections), for the table picker's category list.
TOPIC_ORDER = [t.label for t in (*table_guide.TOPICS.values(), *table_guide.APPENDIX_SECTIONS.values())]
FORMULAS = hub.catalog([], [
    hub.item(fc.AUTO, fc.AUTO_LABEL, description="Tests every formula against this row's own recent history and uses whichever one "
                                                 "predicted it most accurately.", badges=["Default"]),
    *(hub.item(f.key, f.label, description=f.description) for f in fc.FORMULAS.values()),
])
CAVEAT = (
    "Please read forecasts as a sense of direction, not a prediction. Every forecast starts in the year after the latest year "
    "covered by any report, so no year that the reports already cover is ever replaced by a guess; a row whose data stops earlier "
    "is projected across the gap. Projections only continue each row's past pattern, so they can't anticipate events such as the "
    "2020 pandemic, price changes or the Postal Service restating earlier figures. The shaded band is an 80% likely range, based on "
    "how far off the formula's one-year-ahead forecasts have been for that same row in the past. "
    f"Rows with fewer than {fc.MIN_POINTS} years of data are shown without a forecast, because too few points can't support one."
)

# The pages merged into this one: their old addresses (bookmarks, links in old notes) redirect here, tabs translated.
MOVED_FROM = ("/compare", "/insights", "/tables")
_OLD_TABS = {"/compare": {"chart": "chart", "graphs": "chart", "values": "values", "about": "about"},
             "/insights": {"forecast": "chart", "graphs": "chart", "details": "values", "category": "category", "about": "about"},
             "/tables": {"": "printed", "table": "printed", "graphs": "printed", "guide": "printed", "about": "printed"}}


def moved_to(path: str, args: dict) -> str:
    """The Trends address for an old /compare or /insights address (its query string is untrusted: only a known tab is
    translated, and pick/show are passed on for the page's own checks)."""
    params = {}
    tab = _OLD_TABS.get(path, {}).get(str(args.get("tab") or ""))
    if tab:
        params["tab"] = tab
    if path == "/insights" and tab != "category":
        params["forecast"] = ON
    if path == "/tables":  # the old Table Explorer: its ?pick= was a table id, which Trends' As printed tab takes as ?table=
        if args.get("pick"):
            params["table"] = str(args["pick"])[:200]
        return PATH + "?" + urlencode(params)
    for key in ("pick", "show"):
        if args.get(key):
            params[key] = str(args[key])[:200]
    return PATH + ("?" + urlencode(params) if params else "")


def _field(label: str, control, class_name: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label", htmlFor=control.id), control], className=class_name)


def _switch(switch_id: str, label: str, on: bool = False) -> dcc.Checklist:
    return dcc.Checklist(id=switch_id, options=[{"label": f" {label}", "value": ON}], value=[ON] if on else [])


def _horizon_slider(slider_id: str) -> dcc.Slider:
    return dcc.Slider(id=slider_id, min=1, max=10, step=1, value=DEFAULT_HORIZON, marks={i: str(i) for i in (1, 3, 5, 7, 10)})


def layout(tab: str = "", pick: str = "", show: str = "", forecast: str = "", measure: str = "", row: str = "", table: str = "",
           **_kwargs) -> html.Div:
    """Tabs: Insights, All series, Over time, Values, Category tracker, As printed, About.

    ``?pick=`` (a table to open), ``?measure=`` and ``?row=`` (its column and row: an insight's series), ``?show=`` (a graph to
    bring up top on the Graphs tab) and ``?forecast=on`` (open with forecasting on) come from the address, e.g. the AI
    assistant's open_view buttons and the insight cards: untrusted, checked in the callbacks against the table's own columns
    and rows (``forecast`` only ever switches forecasting on). ``?table=`` is a table id for the As printed tab (the assistant's
    buttons and old Table Explorer links), checked there.
    """
    forecasting = forecast == ON
    controls = html.Div([
        html.Div(
            [
                hub.command_hub(TABLE, "Table", title="Tables with a history", placeholder="Search tables printed in several reports or "
                                "covering several years", nav_label="Topics", shortcut=True, class_name="span-2"),
                hub.command_hub("trends-measure", "Column", title="Column", placeholder="Search this table's columns", persist=False),
                hub.command_hub("trends-rows", "Rows", title="Rows to follow", placeholder="Search the rows and pick as many as you like",
                                nav_label="Row groups", persist=False, class_name="span-2"),
                html.Div([html.Label("Show", className="field-label"),
                          _switch("trends-editions", "Every report's value"),
                          _switch("trends-forecast", "Forecast", forecasting)]),
            ],
            className="card controls grid-3",
        ),
        html.Div(
            [
                _field("Learn from years starting", dcc.Dropdown(id="trends-start", placeholder="Every available year")),
                hub.command_hub("trends-formula", "Formula", title="Forecast formula", placeholder="Search formulas", persist=False,
                                value=fc.AUTO, contents=FORMULAS),
                _field("Years ahead", _horizon_slider("trends-horizon")),
            ],
            id="trends-forecast-controls", className="card controls grid-3", hidden=not forecasting,
        ),
    ], className="stack")
    over_time = [
        dcc.Store(id="trends-open", data={"pick": str(pick)[:300], "measure": str(measure or "")[:300], "row": str(row or "")[:300]}
                  if isinstance(pick, str) and pick else None),
        dcc.Store(id="trends-opened"),  # set once the table picker has looked at the address (see table_options)
        tg.gallery("trends", controls=controls, show=show, lead_actions=chart_type_picker("trends-chart-type")),
    ]
    values = [
        context_line("trends-context"),
        panel("Values", _linked_table("trends-values"),
              subtitle="Every value on the chart, with the report it was taken from and the page it's printed on (opens the PDF "
                       "there). Select a column heading to sort by it."),
        panel("Sources", html.Div(id="trends-sources"),
              subtitle="The printed tables behind the chart, with their pages and links to open or download each report's PDF."),
        panel("How these numbers are put together", html.Div(id="trends-method"),
              subtitle="Exactly which printed values were used for the chart, and which were passed over."),
        html.Div(
            [
                callout(CAVEAT),
                html.Div(
                    [
                        panel("Forecast values", data_table("trends-forecast-table"),
                              subtitle="The forecast for each row and year, with the low and high ends of its 80% likely range."),
                        panel("How each formula did on recent years", data_table("trends-scores-table"),
                              subtitle="Each formula was asked to predict the last few known years using only the years before them. "
                                       "The average error shows how far off it was, so lower is better. Auto uses the formula with the "
                                       "lowest error."),
                    ],
                    className="grid-2",
                ),
                panel("How this forecast was calculated", html.Div(id="trends-explain"),
                      subtitle="For each row: the formula used, the numbers it was fitted with, how it was chosen over the "
                               "alternatives, and how its likely range was worked out."),
            ],
            id="trends-forecast-details", className="stack", hidden=not forecasting,
        ),
    ]
    category = [
        html.Div(
            [
                html.Div([html.Span("Table and column", className="field-label"), html.Div(id="trends-cat-table", className="tg-table-name")],
                         className="span-2"),
                _field("Category", dcc.Dropdown(id="trends-cat-group", clearable=False)),
                hub.command_hub("trends-cat-formula", "Formula", title="Forecast formula", placeholder="Search formulas", persist=False,
                                value=fc.AUTO, contents=FORMULAS, class_name="span-2"),
                _field("Years ahead", _horizon_slider("trends-cat-horizon")),
            ],
            className="card controls grid-3",
        ),
        panel(
            "Projected change by row",
            html.Div([graph("trends-cat-chart", height=360), html.Div(id="trends-cat-source-line")]),
            subtitle="How much each row is expected to change between its latest reported value and the final forecast year. Green "
                     "bars are rising, red bars are falling, and grey bars are rows without enough history to forecast.",
        ),
        panel(
            "Category tracker",
            html.Div([
                data_table("trends-cat-tracker"),
                html.Details([html.Summary("Show the sources: the printed tables and their pages", className="details-summary"),
                              html.Div(id="trends-cat-sources")], className="details-box"),
                html.Details([html.Summary("Show how the projected change is calculated", className="details-summary"),
                              html.P("For each row, the arithmetic behind its projected change, followed by the full working of its "
                                     "forecast.", className="guide-text"),
                              html.Div(id="trends-cat-explain")], className="details-box"),
            ]),
            subtitle="Every row in the category with its history, forecast and past accuracy. Select a row to open it on the Over time "
                     "tab with Forecast on, or select a column heading to sort by it.",
        ),
    ]
    return html.Div(
        [
            page_header(NAME, "Follow any table's rows across the years, and see where they're heading if the pattern continues."),
            dcc.Store(id="trends-pick"),
            subpages("trends", [
                Subpage("insights", "Insights", insights_view.tab()),
                Subpage("all", "All series", insights_view.table_tab()),
                Subpage("chart", "Over time", over_time),
                Subpage("values", "Values", values),
                Subpage("category", "Category tracker", category),
                Subpage("printed", "As printed", printed_tables.content(table, show if tab == "printed" else "")),
                Subpage("about", "About", _about()),
            ], tab),
        ],
        className="stack",
    )


def _about() -> list:
    """The About tab: how to use the page, then what it's for."""
    return [
        how_it_works([
            ("The Insights tab", ["Every series of every table (and every Topics line) is checked each time new data is published, the "
                                  "way a market reports its biggest movers. The status line says which data version the insights are "
                                  "for; while a new one is being worked out, the previous one stays on screen.",
                                  ["Rank by: the biggest move since the previous figure; the biggest surprise (how far the newest "
                                   "figure is from what the forecast, fitted to the earlier years, expected); or the biggest change in "
                                   "the outlook (how far next year's forecast moved since the last update).",
                                   "Show: rises, falls or both; every table or only the Topics graphs.",
                                   "Include: only the newest year's figures (on at first); flagged changes, which usually need checking "
                                   "first (a tenfold jump, a count that turned negative, or a previous figure close to zero); series "
                                   "that stopped years ago.",
                                   "Look for: words that must appear in the table, row or column."],
                                  "The controls sit on one line at the top. Under them, the colour key, the ticker and the cards show "
                                  "the biggest movers; each card's small graph is its history, the newest point, and next year's "
                                  "forecast with its likely range. Then five graphs: the biggest rises and falls, how everything moved "
                                  "(how many series changed by how much), which sections of the reports moved, whether the forecast saw "
                                  "each move coming, and the biggest Topics movers with next year's forecast. Click a card or ticker "
                                  "item to open that series on the Over time tab (a Topics line opens its graph); hover over a graph "
                                  "for the figures."]),
            printed_tables.how(),
            ("The All series tab", ["Every series the Insights tab found, ranked in one table with the same choices (change them on the "
                                    "Insights tab): its table and section, the change, the newest and previous figures, what the forecast "
                                    "expected, next year's forecast and any notes. Select a series to open it.", SORT_TABLE]),
            ("Pick a table", [PICK_ONE, CTRL_K,
                              "The Table picker lists every table with a history: printed in two or more reports, or covering "
                              f"{fc.MIN_POINTS} or more years in one. Each says how many reports printed it and whether it has enough "
                              "years to forecast. Choosing one fills the Column and Rows pickers and starts you off with its first "
                              "column and first few rows. The table you pick is used on every tab and remembered while the tab is open."]),
            ("Pick the column and rows", ["Column: the column to follow, one at a time.",
                                          "Rows: " + PICK_MANY + " Each row you pick is its own line on the chart."]),
            ("Show every report's value", ["Most years were printed by more than one report. Normally each year shows the value from "
                                           "the newest report that printed it. Tick “Every report's value” to add every printing, so "
                                           "you can see where an earlier figure was later changed."]),
            ("Forecast", ["Tick “Forecast” to continue each row past the latest reported year. Three more controls appear:",
                          ["Learn from years starting: leave it on “Every available year”, or pick a later year so the forecast "
                           "learns only from recent history.",
                           "Formula: Auto (the default) tests every formula on each row's own recent years and uses whichever "
                           "predicted them best. Pick a formula to use that one for every row; each card says what it does.",
                           "Years ahead: 1 to 10 years past the latest reported year."],
                          f"Rows with fewer than {fc.MIN_POINTS} years get no forecast, and a note under the chart says so."]),
            ("Read the big graph", ["Under the pickers, the big graph is the rows you picked. The years run along the bottom and the "
                                    "values up the side, in the table's units. Solid lines are the values the reports printed; with "
                                    "Forecast on, dashed lines are the forecast and the shaded band is the range the value is 80% likely "
                                    "to fall in. A gap means no report printed that year. The line under it names the printed table "
                                    "the numbers came from.", CHART_HOVER, CHART_TYPE, SAVE_CHART]),
            ("More graphs of the same table", ["Below the big graph, cards show the other ways of looking at the whole table: bars for "
                                               "every row and year, every column side by side, shares of a whole, the change since the "
                                               "first year, a heat map, one graph per row group, and with Forecast on, forecasts of "
                                               "every row. Only the graphs that make sense for the table are shown.",
                                               "Click a card (or press Enter on it) to move its graph up to the big view; the graph that "
                                               "was there drops into the card's place. Changing the table, column, rows or a switch "
                                               "brings your rows' graph back up top. The chart-type switch applies to your rows' graph."]),
            ("The Values tab", ["Everything on the chart, as numbers:",
                                ["Values: one line per value, with the year, the report it came from and a “Printed on” link to "
                                 "that page.",
                                 "Sources: every printed table behind the chart, with its pages.",
                                 "How these numbers are put together: how many values were used and how many older printings were "
                                 "passed over.",
                                 "With Forecast on: each row's forecast for every year ahead with its range, how each formula did "
                                 "when tested on recent years, and how each forecast was calculated."], SORT_TABLE, OPEN_PAGE]),
            ("Category tracker: rank a group of rows", ["It uses the table and column picked on Over time.",
                                                        ["Category: one of the table's row groups. Every row in it is forecast.",
                                                         "Formula and Years ahead: as for Forecast on Over time."],
                                                        "Projected change by row is a bar per row: how much it's expected to change "
                                                        "from its latest value to the last forecast year. Green rises, red falls, grey "
                                                        "has too little history. The table lists every row with its history, forecast "
                                                        "and past accuracy; click a row to open it on Over time with Forecast on."]),
        ], page="Trends"),
        about_card("About Trends", [
            "Follow any table that the Household Diary Study printed in more than one report, or that covers several years, with "
            "its values lined up by the year they describe rather than the report they appeared in, and see where each row is "
            "heading if its past pattern continues.",
            "Most tables are repeated each year, and each report usually reprints a few earlier years. This page puts all of those "
            "printings together, which makes it the right place to check a number or to see where the Postal Service later "
            "restated a year. Tables the FY2024 and FY2025 reports renamed or re-measured carry their older years over (converted "
            "to the newest layout where needed); the Values tab says how each such value was carried over.",
            "The Insights tab watches all of it at once: when new data is published it forecasts every series and ranks what moved "
            "most, like a market's biggest movers.",
            "Forecasts are switched on with one tick. Leave the formula on Auto unless you have a reason to prefer one: it tests "
            "every formula against each row's own history and uses the most accurate. The Category tracker answers questions like "
            "\"which kinds of bills are disappearing fastest?\" by forecasting and ranking every row of a group.",
        ]),
        panel("Colour key", insights_view.colour_key(),
              subtitle="What the colours on the Insights and All series tabs mean."),
        callout(CAVEAT),
    ]


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Run this page's default queries at startup."""
    repo.get_trend_tables(filters, min_years=fc.MIN_POINTS)
    repo.get_latest_data_year()


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:  # noqa: C901 (one page, many panels)
    """Callbacks for the Insights tab (dashboard/insights_view.py), the pickers, the chart and its numbers, the forecast switch,
    the Graphs tab and the Category tracker."""
    insights_view.register(app, repo)
    printed_tables.register(app, repo, TABLE)
    for hub_id in (TABLE, "trends-measure", "trends-rows", "trends-formula", "trends-cat-formula"):
        hub.register(app, hub_id)
    choices = [Input(TABLE, "data"), Input("trends-measure", "data"), Input("trends-rows", "data"), Input("trends-editions", "value"),
               Input("trends-forecast", "value"), Input("trends-start", "value"), Input("trends-formula", "data"),
               Input("trends-horizon", "value")]

    def graphs_for(title_key, measure, rows, editions, forecast, start, formula, horizon, chart_type, filter_state):
        """The graphs for the Over time choices: the picked rows' chart (the lead) and the whole table, every printing of it,
        over the years or as forecasts."""
        if not (isinstance(title_key, str) and title_key):
            return tg.Loaded(None, empty="Pick a table to see its graphs.")
        filters = HdsFilters.from_state(filter_state)
        info = repo.get_title_info(title_key)
        cells = repo.get_chart_cells(title_key=title_key, filters=filters)
        shape = from_cells(cells, title=info.get("title") or "", table_number=info.get("table_number") or "", units=info.get("units") or "")
        series = _series(repo, title_key, measure, rows, editions, forecast, start, formula, horizon, filters)
        lead = _lead(series, chart_type) if series is not None else None
        if _on(forecast):
            return tg.Loaded(shape, "forecast", start_year=_first_forecast_year(repo), lead=lead)
        return tg.Loaded(shape, "years", editions=_on(editions), lead=lead)

    tg.register(app, repo, "trends", [*choices, Input("trends-chart-type", "value")], graphs_for, page="trends",
                name=lambda key, _m, _r, _e, forecast, *_rest: (("Forecast: " if _on(forecast) else "") + _title(repo, key)) if key else "Trends graph")

    @app.callback(
        Output(f"{TABLE}-catalog", "data"),
        Output(TABLE, "data"),
        Output("trends-opened", "data"),
        *STATE_INPUTS,
        State(TABLE, "data"),
        State("trends-open", "data"),
        State("tables-open", "data"),
        State("trends-opened", "data"),
    )
    def table_options(filter_state, _refresh, current, opened, printed, done):
        """Filters -> every table with a history (keeping the current pick if it's still there). The first call opens a table
        named in the address by an assistant button or an insight card (?pick=, or the title of the As printed tab's ?table=,
        so both tabs agree). "First" is the trends-opened marker, not an empty trigger: on a full page load the shell's
        refresh can arrive first, and the address must still win then."""
        tables = repo.get_trend_tables(HdsFilters.from_state(filter_state), min_years=fc.MIN_POINTS)
        keys = tables["title_key"].to_list()
        wanted = opened.get("pick") if isinstance(opened, dict) else None
        if not wanted and isinstance(printed, str) and printed:
            wanted = (repo.get_table(printed) or {}).get("title_key")
        if done is not True and wanted in keys:
            current = wanted
        return topic_catalog(tables, _table_badges), current if current in keys else (keys[0] if keys else None), True

    @app.callback(
        Output("trends-measure-catalog", "data"),
        Output("trends-measure", "data"),
        Output("trends-rows-catalog", "data"),
        Output("trends-rows", "data"),
        Output("trends-start", "options"),
        Input(TABLE, "data"),
        State(FILTER_STORE, "data"),
        State("trends-open", "data"),
    )
    def series_options(title_key, filter_state, opened):
        """Table picked -> its columns and rows (first column, first few rows chosen; or the column and row an insight card
        named in the address, when they're this table's) and the years a forecast can learn from."""
        if not title_key or not isinstance(title_key, str):
            return [], None, [], [], []
        filters = HdsFilters.from_state(filter_state)
        options = repo.get_compare_options(title_key, filters)
        measures, rows = options["measures"], options["rows"]
        measure, picked = (measures[0] if measures else None), rows[:DEFAULT_ROWS]
        if isinstance(opened, dict) and opened.get("pick") == title_key:
            if opened.get("measure") in measures:
                measure = opened["measure"]
            if opened.get("row") in rows:
                picked = [opened["row"]]
        years = repo.get_points(title_key)["data_year"].unique().sort().to_list()
        return measure_catalog(options), measure, rows_catalog(options), picked, [{"label": str(y), "value": y} for y in years]

    @app.callback(Output("trends-forecast-controls", "hidden"), Output("trends-forecast-details", "hidden"), Input("trends-forecast", "value"))
    def forecast_switch(forecast):
        """Forecast ticked or unticked -> its controls on Over time and its section on Values appear or go."""
        hidden = not _on(forecast)
        return hidden, hidden

    @app.callback(
        Output("trends-values", "data"),
        Output("trends-values", "columns"),
        Output("trends-method", "children"),
        Output("trends-sources", "children"),
        Output("trends-forecast-table", "data"),
        Output("trends-forecast-table", "columns"),
        Output("trends-scores-table", "data"),
        Output("trends-scores-table", "columns"),
        Output("trends-explain", "children"),
        *choices,
        *STATE_INPUTS,
    )
    def update_values(title_key, measure, rows, editions, forecast, start, formula, horizon, filter_state, _refresh):
        """Over time choices -> the Values tab: every value (each linked to its PDF page), method and sources, and with
        Forecast on, the forecast values, back-test scores and working."""
        series = _series(repo, title_key, measure, rows, editions, forecast, start, formula, horizon, HdsFilters.from_state(filter_state))
        if series is None:
            return [], [], None, None, [], [], [], [], None
        available = source_library().available()
        records, columns = _values_table(series.shown, series.sources, available, series.y_title, frozenset(_household_tables(repo)))
        details = ([], [], [], [], None)
        if series.forecasting:
            details = (*_forecast_table(series.results, series.names, series.y_title), *_scores_table(series.results, series.names),
                       forecast_explain.explain({series.names[s]: r for s, r in series.results.items()}, percent=series.unit == "%"))
        return (records, columns, _method(series.shown, series.printings, series.df, measure, series.every, series.forecasting),
                sources_list(series.sources, available, intro="Each printing of this table that supplied a value on the chart, with the "
                                                              "pages it's on in its report. Open a report at that page to check the numbers."),
                *details)

    @app.callback(
        Output("trends-context", "children"),
        Input(TABLE, "data"),
        Input("trends-measure", "data"),
        Input("trends-rows", "data"),
        Input("trends-forecast", "value"),
        Input("trends-formula", "data"),
        Input("trends-horizon", "value"),
    )
    def context(title_key, measure, rows, forecast, formula, horizon):
        """Over time choices -> the "Showing: ..." line on the Values tab."""
        if not (title_key and rows):
            return "Pick a table and rows on the Over time tab to see their values here."
        extra = [f"forecast {_horizon(horizon)} years ahead", _formula_label(formula)] if _on(forecast) else []
        return showing(_title(repo, title_key), measure, short_list(rows if isinstance(rows, list) else [rows]), *extra)

    @app.callback(Output("trends-cat-table", "children"), Input(TABLE, "data"), Input("trends-measure", "data"))
    def picked_table(title_key, measure):
        """Table and column picked -> named on the Category tracker tab (the pickers are on Over time)."""
        if not (isinstance(title_key, str) and title_key):
            return "None yet: pick one on the Over time tab."
        info = repo.get_title_info(title_key)
        name = f"{info.get('table_number') or ''} · {info.get('title') or title_key}"
        return f"{name} · {measure}" if measure else name

    @app.callback(
        Output("trends-cat-group", "options"),
        Output("trends-cat-group", "value"),
        Input(TABLE, "data"),
        Input("trends-measure", "data"),
        State(FILTER_STORE, "data"),
        State("trends-cat-group", "value"),
    )
    def category_groups(title_key, measure, filter_state, current):
        """Table and column -> the row groups with two or more rows (keeping the current one if it's still there)."""
        if not (title_key and measure and isinstance(title_key, str) and isinstance(measure, str)):
            return [], None
        groups = repo.get_category_groups(title_key, measure, HdsFilters.from_state(filter_state))
        return groups, current if current in groups else (groups[0] if groups else None)

    @app.callback(
        Output("trends-cat-chart", "figure"),
        Output("trends-cat-tracker", "data"),
        Output("trends-cat-tracker", "columns"),
        Output("trends-cat-explain", "children"),
        Output("trends-cat-sources", "children"),
        Output("trends-cat-source-line", "children"),
        Input(TABLE, "data"),
        Input("trends-measure", "data"),
        Input("trends-cat-group", "value"),
        Input("trends-cat-formula", "data"),
        Input("trends-cat-horizon", "value"),
        *STATE_INPUTS,
    )
    def update_tracker(title_key, measure, group, formula, horizon, filter_state, _refresh):
        """Tracker choices -> projected change per row: chart, tracker table, working, sources and source line."""
        if not (title_key and measure and group and all(isinstance(v, str) for v in (title_key, measure, group))):
            message = "Pick a table and column on the Over time tab, and a category here, to rank its rows."
            return empty_figure(message), [], [], None, None, None
        filters = HdsFilters.from_state(filter_state)
        df = repo.get_group_series(title_key, measure, group, filters)
        unit = common_unit(df)
        results: dict[str, fc.ForecastResult] = {}
        rows = _tracker_rows(df, formula, horizon, _first_forecast_year(repo), results=results)
        for row in rows:
            row["_key"] = row["row"] if group == ALL_ROWS else f"{group} › {row['row']}"
        labels = {
            "row": group if group != ALL_ROWS else "Row", "latest_value": f"Latest ({value_axis_title(repo.get_title_info(title_key)['units'], unit)})",
            "forecast_year": "Forecast year", "forecast": "Forecast", "years": "Years of data", "span": "Data span", "latest_year": "Latest year",
            "yearly_change": "Avg. yearly change", "projected_change": "Change to forecast", "direction": "Direction", "formula": "Formula used",
            "past_error": "Past error",
        }
        columns = table_columns(_frame(rows), labels=labels, hidden=("_key", "_sort", "_points"))
        srcs = category_sources(repo, title_key, measure, filters)
        available = source_library().available()
        return (_tracker_figure(rows, group), rows, columns, _tracker_explain(rows, results, unit == "%"),
                sources_list(srcs, available, empty="Pick a table to see where its numbers come from."),
                source_line(srcs, available, "the sources below the tracker"))

    @app.callback(
        Output("trends-rows", "data", allow_duplicate=True),
        Output("trends-forecast", "value"),
        Output(subpage_tab_id("trends", "chart"), "n_clicks"),
        Input("trends-cat-tracker", "active_cell"),
        State("trends-cat-tracker", "derived_viewport_data"),
        State("trends-cat-tracker", "data"),
        State(subpage_tab_id("trends", "chart"), "n_clicks"),
        prevent_initial_call=True,
    )
    def open_row(active_cell, viewport, data, chart_clicks):
        """Tracker row clicked -> that row on the Over time tab with Forecast on (bumping the tab's clicks switches to it)."""
        rows = viewport or data or []
        if not isinstance(active_cell, dict) or not isinstance(active_cell.get("row"), int) or not 0 <= active_cell["row"] < len(rows):
            return no_update, no_update, no_update
        key = rows[active_cell["row"]].get("_key")
        if not isinstance(key, str) or not key:
            return no_update, no_update, no_update
        return [key], [ON], bump_clicks(chart_clicks)


# -- the table picker -----------------------------------------------------------


def topic_catalog(tables: pl.DataFrame, badges: Callable[[dict], list]) -> dict:
    """Hub catalog of title-linked tables, grouped by the topic of their newest edition.

    `tables` needs title_key, title, table_number and last_year (the newest report's fiscal year).
    """
    items = [
        hub.item(row["title_key"], row["title"] or "Untitled", category=table_guide.topic(row["last_year"], row["table_number"], row["title"]),
                 number=row["table_number"], badges=badges(row))
        for row in tables.iter_rows(named=True)
    ]
    counts: dict[str, int] = {}
    for entry in items:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    order = {label: i for i, label in enumerate(TOPIC_ORDER)}
    topics = sorted(counts, key=lambda label: (order.get(label, len(order)), label))
    return hub.catalog([hub.category(t, t, counts[t]) for t in topics], items)


def _table_badges(row: dict) -> list[str]:
    """How a table's history looks in the picker: its reports (or years, for one printing) and whether it can be forecast."""
    span = (f"{row['reports']} reports, FY{row['first_year']}–FY{row['last_year']}" if row["reports"] > 1
            else f"{row['max_years']} years in one report")
    return [span, "Can be forecast" if row["forecast_rows"] else f"Under {fc.MIN_POINTS} years: no forecast"]


def measure_catalog(options: dict) -> dict:
    """Hub catalog of a table's columns (from `get_compare_options`), most values first."""
    counts = options.get("measure_counts", {})
    return hub.catalog([], [hub.item(m, m, description=f"{counts[m]:,} values" if m in counts else None) for m in options["measures"]])


def rows_catalog(options: dict) -> dict:
    """Multi-select hub catalog of a table's rows, grouped by row group, longest history first."""
    years = options.get("row_years", {})
    return hub.grouped(options["rows"], badges={key: [f"{n} year{'s' if n != 1 else ''} of data"] for key, n in years.items()}, multi=True)


# -- the chart and its numbers ---------------------------------------------------


def common_unit(df: pl.DataFrame) -> str:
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


@dataclass
class _Series:
    """The Over time choices worked out once, for the graphs and the Values tab."""
    df: pl.DataFrame              # the newest printing of each year (what forecasts learn from)
    printings: pl.DataFrame       # every report's printing of each year
    shown: pl.DataFrame           # what the chart and values show: `printings` with "Every report's value", else `df`
    every: bool
    forecasting: bool
    unit: str
    y_title: str
    sources: list                 # models.sources.Source behind `shown`
    results: dict                 # row -> fc.ForecastResult (empty unless forecasting)
    names: dict                   # row -> its name on the chart (the shared row group left to the legend title)
    group: Optional[str]


def _series(repo: AnalyticsRepository, title_key, measure, rows, editions, forecast, start, formula, horizon,
            filters: HdsFilters) -> Optional[_Series]:
    """The picked rows' values (and forecasts) for the Over time choices, or None until a table, column and rows are picked."""
    if not (isinstance(title_key, str) and title_key and measure and rows):
        return None
    rows = rows if isinstance(rows, list) else [rows]
    every, forecasting = _on(editions), _on(forecast)
    df = repo.get_compare_series(title_key, rows, measure, filters)
    printings = repo.get_compare_series(title_key, rows, measure, filters, all_editions=True)
    if forecasting and isinstance(start, int):  # "Learn from years starting" (only used by forecasts)
        df, printings = df.filter(pl.col("data_year") >= start), printings.filter(pl.col("data_year") >= start)
    unit = common_unit(df)
    results = _forecasts(df, formula, horizon, _first_forecast_year(repo)) if forecasting else {}
    group, names = split_group(list(results) if results else df["series"].unique(maintain_order=True).to_list())
    return _Series(df, printings, printings if every else df, every, forecasting, unit,
                   _axis_title(repo.get_title_info(title_key), measure, unit),
                   series_sources(repo, title_key, rows, measure, filters, all_editions=every), results, names, group)


def _lead(series: _Series, chart_type) -> tg.Lead:
    """The picked rows' chart, as the graphs' lead (big on top, until a card is clicked)."""
    if series.forecasting:
        figure = forecast_figure(series.results, series.names, series.group, series.y_title, series.unit)
        if series.every:
            _add_printings(figure, _older_printings(series.printings, series.df), series.names)
        missing = [f"{series.names[s]}: {r.note}" for s, r in series.results.items() if r.note]
        note = callout(" ".join(missing), tone="warn") if missing else None
        blurb = ("Solid lines are the values the reports printed; dashed lines continue each row's past pattern, and the shaded band "
                 "is the range it's 80% likely to fall within. The numbers and the working are on the Values tab.")
    else:
        figure, note = _figure(series.shown, series.y_title, all_editions=series.every), None
        blurb = ("Each year shows the value from the newest report that printed it, because later reports include the Postal "
                 "Service's corrections." + (" Every report's value is shown, so you can see where a year was revised." if series.every
                                             else " Tick \"Every report's value\" to see every printing."))
    if _linked(series.shown):  # some years carried over from an older table (models/table_links.py)
        warn = callout(table_links.WARNING + " The Values tab says how each one was carried over.", tone="warn")
        note = html.Div([warn, note], className="stack-sm") if note else warn
    rows = short_list(list(series.names.values()))
    title = f"{rows}: {'forecast' if series.forecasting else 'over the years'}"
    return tg.Lead(restyle(figure, chart_type), title, blurb, label="Your forecast" if series.forecasting else "Your rows",
                   sources=series.sources, note=note, height=440)


def _linked(df: pl.DataFrame) -> bool:
    """Whether any value shown was carried over from an older table (renamed or converted)."""
    return not df.is_empty() and "link_how" in df.columns and df["link_how"].is_not_null().any()


def _household_tables(repo: AnalyticsRepository) -> set[str]:
    """The tables whose household counts converted older values (cited as sources, but not where a value was printed)."""
    build = repo.link_build
    return {h.table_id for h in build.households.values() if h.table_id} if build else set()


def _axis_title(info: dict, measure: str, unit: str) -> str:
    title = value_axis_title(info["units"], unit)
    return title if measure == VALUE_MEASURE else f"{measure} · {title}"


def _figure(df: pl.DataFrame, y_title: str, *, all_editions: bool) -> go.Figure:
    """The rows over the years: one line per row, or with every report's value, one thinner line per row and report."""
    if df.is_empty():
        return empty_figure()
    all_series = df["series"].unique(maintain_order=True).to_list()
    colors = color_map(all_series)
    group, names = split_group(all_series)
    unit = common_unit(df)
    suffix, prefix = ("%" if unit == "%" else ""), ("$" if unit == "$" else "")
    fig = go.Figure()
    for key, part in df.group_by(["series", "report_id"] if all_editions else ["series"], maintain_order=True):
        series = key[0]
        name = f"{names[series]} · {key[1]}" if all_editions else names[series]
        fig.add_trace(go.Scatter(
            x=part["data_year"].to_list(), y=part["value"].to_list(), customdata=part["report_id"].to_list(), name=short_label(name),
            legendgroup=series, mode="lines+markers", opacity=0.75 if all_editions else 1,
            line=dict(color=colors[series], width=1.5 if all_editions else 3),
            marker=dict(size=6 if all_editions else 9, line=dict(color=SURFACE, width=2)),
            hovertemplate=f"<b>{name}</b><br>%{{x}}: {prefix}%{{y:,}}{suffix}<br>{y_title}<br>From the %{{customdata}} report<extra></extra>",
        ))
    if not all_editions and len(all_series) <= DIRECT_LABEL_LIMIT:
        last = df.sort("data_year").group_by("series", maintain_order=True).agg(pl.col("data_year").last(), pl.col("value").last())
        end_labels(fig, [(names[s], x, y, colors[s]) for s, x, y in last.iter_rows()])
    fig.update_layout(hovermode="closest", yaxis=dict(gridcolor=GRID), xaxis=dict(dtick=2))
    fit_axes(fig, pad=0.04)
    return label_axes(fig, x_title="Year", y_title=y_title, legend_title=group or "Row", suffix=suffix, prefix=prefix)


def _older_printings(printings: pl.DataFrame, newest: pl.DataFrame) -> pl.DataFrame:
    """The printings the chart passed over: every report's value except the newest one for each row and year."""
    if printings.is_empty():
        return printings
    return printings.join(newest.select("series", "data_year", "report_id"), on=["series", "data_year", "report_id"], how="anti")


def _add_printings(fig: go.Figure, older: pl.DataFrame, names: dict[str, str]) -> None:
    """Earlier printings as hollow dots on a forecast chart, in each row's colour (a dot off the line is a revised year)."""
    colors = color_map(list(names))
    for (series,), part in older.group_by(["series"], maintain_order=True):
        if series not in names:
            continue
        fig.add_trace(go.Scatter(
            x=part["data_year"].to_list(), y=part["value"].to_list(), customdata=part["report_id"].to_list(), mode="markers",
            name=f"{short_label(names[series])} · earlier printings", legendgroup=series,
            marker=dict(size=8, symbol="circle-open", color=colors[series], line=dict(width=2)),
            hovertemplate=f"<b>{names[series]}</b><br>%{{x}}: %{{y:,}}<br>Earlier printing, from the %{{customdata}} report<extra></extra>",
        ))


def _linked_table(table_id: str):
    """A values table whose markdown links (to report PDFs) open in the same tab (the viewer's Back button returns here)."""
    table = data_table(table_id, page_size=LARGE_TABLE_PAGE)
    table.markdown_options = {"link_target": "_self", "html": False}
    return table


def _values_table(df: pl.DataFrame, srcs: list, available: set, y_title: str, skip: frozenset = frozenset()) -> tuple[list[dict], list[dict]]:
    """The chart's values as table records, each with a "Printed on" link to its report's page, and for values carried over
    from an older table, how (`skip`: tables cited only for a household count, never where a value was printed)."""
    linked = _linked(df)
    if not linked and "link_how" in df.columns:
        df = df.drop("link_how")
    columns = table_columns(df, labels={"value": y_title, "link_how": "How it was carried over"})
    records = df.to_dicts()
    page_of = {}
    for src in srcs:  # one printed table per report for a title, normally; the first part's page if it ran over several
        if src.table_id not in skip:
            page_of.setdefault(src.report_id, src)
    for record in records:
        src = page_of.get(record.get("report_id"))
        record["source_pdf"] = (markdown_pdf_link(src.report_id, src.page_start, src.report_id in available, src.pages.capitalize())
                                if src and src.from_pdf else "")
    if records:
        columns.append({"name": "Printed on", "id": "source_pdf", "presentation": "markdown"})
    return records, columns


def _method(shown: pl.DataFrame, printings: pl.DataFrame, newest: pl.DataFrame, measure: str, every: bool, forecasting: bool) -> html.Ul:
    """Which printed values the chart uses and how many were passed over (nothing is calculated, except the forecasts)."""
    if shown.is_empty():
        return html.P("No values have been published for these rows yet.", className="guide-text")
    reports = sorted(shown["report_id"].unique().to_list())
    n_rows = shown["series"].n_unique()
    lines = [html.Li(
        f"The chart shows {shown.height:,} value{'s' if shown.height != 1 else ''} for {n_rows} row{'s' if n_rows != 1 else ''} of the "
        f"\"{measure}\" column, covering the years {shown['data_year'].min()} to {shown['data_year'].max()}. They were taken from "
        f"{len(reports)} report{'s' if len(reports) != 1 else ''}: {', '.join(reports)}.")]
    if every:
        lines.append(html.Li("Every report's value is being shown, so a year printed by several reports appears once for each of them. "
                             "Where those values differ, the Postal Service restated the earlier figure in a later report, usually "
                             "because of revised survey weights or corrections."))
    else:
        passed = printings.height - newest.height
        lines.append(html.Li(
            "Reports often reprint earlier years for comparison, so each year uses the value from the newest report that printed "
            "it, since that report includes any later corrections. "
            + (f"{passed:,} older printing{'s' if passed != 1 else ''} of the same years {'were' if passed != 1 else 'was'} passed over. "
               "Tick \"Every report's value\" to see them." if passed else
               "None of the years shown here was printed by more than one report, so nothing was passed over.")))
    lines.append(html.Li("The values themselves are exactly as printed in the reports; nothing is averaged or rescaled. "
                         + ("The forecasts are fitted to the newest value for each year and are listed below." if forecasting else
                            "Tick \"Forecast\" on the Over time tab to project the rows forward.")))
    return html.Ul(lines, className="guide-list")


# -- forecasts -------------------------------------------------------------------


def _forecasts(df: pl.DataFrame, formula, horizon, start_year: Optional[int]) -> dict[str, fc.ForecastResult]:
    """Each row's forecast from its newest values (formula and horizon come from the browser: fc.forecast checks them)."""
    results = {}
    for (series,), part in df.group_by(["series"], maintain_order=True):
        values = part["value"].to_list()
        results[series] = fc.forecast(part["data_year"].to_list(), values, formula=formula or fc.AUTO, horizon=_horizon(horizon),
                                      bounds=fc.classify_bounds(values, common_unit(part)), start_year=start_year)
    return results


def _forecast_table(results: dict[str, fc.ForecastResult], names: dict[str, str], y_title: str) -> tuple[list[dict], list[dict]]:
    rows = [
        {"row": names[s], "year": year, "forecast": round(v, 2), "low": round(lo, 2), "high": round(hi, 2), "formula": r.label}
        for s, r in results.items()
        for year, v, lo, hi in zip(r.years, r.values, r.lower, r.upper)
    ]
    labels = {"row": "Row", "year": "Year", "forecast": f"Forecast ({y_title})", "low": "Likely low (80%)", "high": "Likely high (80%)",
              "formula": "Formula"}
    return rows, table_columns(_frame(rows), labels=labels)


def _scores_table(results: dict[str, fc.ForecastResult], names: dict[str, str]) -> tuple[list[dict], list[dict]]:
    rows = [
        {"row": names[s], "formula": score.label + ("  ✓ used" if score.key == r.key else ""),
         "mae": round(score.mae, 2) if score.mae is not None else None,
         "error_pct": f"{score.error_pct:.1f}%" if score.error_pct is not None else "n/a", "years_tested": score.holdout_years}
        for s, r in results.items()
        for score in r.scores
    ]
    labels = {"row": "Row", "formula": "Formula", "mae": "Avg. error (units)", "error_pct": "Error vs. level", "years_tested": "Years tested"}
    return rows, table_columns(_frame(rows), labels=labels)


def _tracker_rows(df: pl.DataFrame, formula, horizon, start_year: Optional[int], *, results: Optional[dict] = None) -> list[dict]:
    """One tracker row per series, largest projected rise first; `results`, if given, collects each ForecastResult."""
    rows = []
    for (series,), part in df.group_by(["series"], maintain_order=True):
        years, values = part["data_year"].to_list(), part["value"].to_list()
        bounds = fc.classify_bounds(values, common_unit(part))
        result = fc.forecast(years, values, formula=formula or fc.AUTO, horizon=_horizon(horizon), bounds=bounds, start_year=start_year)
        trend = fc.summarize_trend(years, values, bounds=bounds)
        if results is not None:
            results[series] = result
        points = trend.change_kind == "points" or trend.last_value == 0
        projected = shown = direction = None
        if result.ok:
            end = result.values[-1]
            projected = end - trend.last_value if points else 100 * (end - trend.last_value) / abs(trend.last_value)
            shown = f"{projected:+.1f} pts" if points else f"{projected:+.1f}%"
            direction = "→ flat" if abs(projected) < FLAT_THRESHOLD else ("↑ up" if projected > 0 else "↓ down")
        used = next((s for s in result.scores if s.key == result.key), None)
        rows.append({
            "row": series, "years": len(result.history_years), "span": f"{trend.first_year}–{trend.last_year}",
            "latest_year": trend.last_year, "latest_value": round(trend.last_value, 2), "yearly_change": _change_text(trend),
            "forecast_year": result.years[-1] if result.ok else None, "forecast": round(result.values[-1], 2) if result.ok else None,
            "projected_change": shown or "not enough data", "direction": direction or "—", "formula": result.label if result.ok else "—",
            "past_error": f"{used.error_pct:.1f}%" if used and used.error_pct is not None else "n/a", "_sort": projected, "_points": points,
        })
    rows.sort(key=lambda r: (r["_sort"] is None, -(r["_sort"] or 0)))
    return rows


def _tracker_explain(rows: list[dict], results: dict[str, fc.ForecastResult], percent: bool):
    """Each row's projected change worked out with its numbers, then its forecast's working; in the table's order."""
    if not rows:
        return None
    sections = []
    for row in rows:
        r = results[row["row"]]
        working = forecast_explain.change_working(row["row"], r.history_years[-1], r.history_values[-1],
                                                  r.years[-1] if r.ok else None, r.values[-1] if r.ok else None, row["_points"])
        sections.append(forecast_explain.series_section(row["row"], r, percent=percent, extra=[working]))
    return html.Div([
        html.P("Each row is forecast on its own, using the same formulas and back-test as the Over time tab. The change is measured "
               "from the row's latest reported value to its final forecast year. For shares, and for rows whose first or latest value "
               "is zero or below, it is given in percentage points, because a percent of a percent (or of zero) would be misleading. "
               f"Otherwise it is given as a percentage of the latest value. Changes smaller than {FLAT_THRESHOLD:g} are counted as flat.",
               className="guide-text"),
        *sections,
    ], className="fx-explain")


def _tracker_figure(rows: list[dict], group: str) -> go.Figure:
    if not rows:
        return empty_figure()
    ordered = sorted(rows, key=lambda r: (r["_sort"] is None, r["_sort"] if r["_sort"] is not None else 0))
    points = any("pts" in r["projected_change"] for r in rows)
    # Status colors, always paired with the signed value label on the bar.
    colors = [NEUTRAL if r["_sort"] is None else (GOOD if r["_sort"] >= 0 else CRITICAL) for r in ordered]
    fig = go.Figure(go.Bar(
        x=[r["_sort"] or 0 for r in ordered], y=[short_label(r["row"], 32) for r in ordered], orientation="h",
        marker=dict(color=colors, cornerradius=4),
        text=[r["projected_change"] if r["_sort"] is not None else "no forecast" for r in ordered],
        textposition="outside", cliponaxis=False, textfont=dict(color=INK, size=12),
        customdata=[[r["row"], r["projected_change"], r["formula"], r["forecast_year"] or "—", r["span"]] for r in ordered],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]} by %{customdata[3]}<br>Data %{customdata[4]} · %{customdata[2]}<extra></extra>",
    ))
    fig.update_layout(hovermode="closest", xaxis=dict(gridcolor=GRID, zeroline=True, zerolinecolor=INK_MUTED, zerolinewidth=1),
                      yaxis=dict(showgrid=False))
    fit_axes(fig, "x", pad=0.3, include_zero=True)  # room for the value printed outside each bar
    fig.update_yaxes(range=[-0.5, len(ordered) - 0.5], autorange=False)  # one slot per row, even after a smaller category
    end_year = max((r["forecast_year"] for r in rows if r["forecast_year"]), default=None)
    by = f" by {end_year}" if end_year else ""
    x_title = f"Projected change from the latest value{by} ({'percentage points' if points else '% of latest value'})"
    return label_axes(fig, x_title=x_title, y_title=group if group != ALL_ROWS else "Row", suffix="" if points else "%")


# -- small helpers ---------------------------------------------------------------


def _on(value) -> bool:
    """Whether a switch (a dcc.Checklist's value, from the browser) is ticked."""
    return isinstance(value, list) and ON in value


def _horizon(value) -> int:
    """Years ahead from a slider (browser input), kept to 1-10."""
    try:
        return min(max(int(value), 1), 10)
    except (TypeError, ValueError):
        return DEFAULT_HORIZON


def _formula_label(formula) -> str:
    return fc.FORMULAS[formula].label if formula in fc.FORMULAS else fc.AUTO_LABEL


def _title(repo: AnalyticsRepository, title_key) -> str:
    """A table's title from its newest printing (the key itself when it's unknown)."""
    if not (isinstance(title_key, str) and title_key):
        return ""
    return repo.get_title_info(title_key).get("title") or title_key


def _first_forecast_year(repo: AnalyticsRepository) -> Optional[int]:
    """The year after the latest year any report covers (2026 when the data runs to 2025)."""
    latest = repo.get_latest_data_year()
    return latest + 1 if latest is not None else None


def _change_text(trend: fc.Trend) -> str:
    if trend.yearly_change is None:
        return "—"
    return f"{trend.yearly_change:+.1f} pts/yr" if trend.change_kind == "points" else f"{trend.yearly_change:+.1f}%/yr"


def _frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
