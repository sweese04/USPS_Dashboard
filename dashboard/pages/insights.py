"""Future Insights: project any table row forward, and rank a category's rows by trend.

Formulas live in `models.forecast`; this page only picks the series, runs them
and draws the result. Every forecast carries the formula's back-test score and
an 80% likely range, so users can see how far to trust it.
"""
from __future__ import annotations

from typing import Optional

import plotly.graph_objects as go
from dash import Dash, Input, Output, State, callback_context, dcc, html, no_update

from dashboard import command_hub as hub
from dashboard import forecast_explain
from dashboard import table_graphs as tg
from dashboard.charts import forecast_figure
from dashboard.components import (
    CHART_HOVER, CHART_TYPE, CTRL_K, OPEN_PAGE, PICK_MANY, PICK_ONE, SAVE_CHART, SORT_TABLE, how_it_works,
    Subpage, about_card, bump_clicks, callout, chart_type_picker, context_line, data_table, graph, page_header, panel, short_list, showing,
    subpage_tab_id, subpages, table_columns,
)
from dashboard.library_view import register_save_chart, save_button
from dashboard.pages.compare import common_unit, measure_catalog, rows_catalog, split_group, topic_catalog
from dashboard.sources_view import source_library, source_line, sources_list
from dashboard.state import FILTER_STORE, STATE_INPUTS
from dashboard.theme import (
    CRITICAL, GOOD, GRID, INK, INK_MUTED, NEUTRAL, empty_figure, fit_axes, label_axes, restyle, short_label, value_axis_title,
)
from models import forecast as fc
from models.repository import ALL_ROWS, VALUE_MEASURE, AnalyticsRepository, HdsFilters
from models.sources import category_sources, series_sources
from models.table_shape import from_cells

PATH = "/insights"
NAME = "Future Insights"
ICON = "✦"

DEFAULT_ROWS = 3
DEFAULT_HORIZON = 5
FLAT_THRESHOLD = 1.0  # % (or points) of projected change treated as "no clear change"

FORMULAS = hub.catalog([], [
    hub.item(fc.AUTO, fc.AUTO_LABEL, description="Tests every formula against this row's own recent history and uses whichever one predicted it most accurately.", badges=["Default"]),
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


def _field(label: str, control, class_name: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label", htmlFor=control.id), control], className=class_name)


def layout(tab: str = "", pick: str = "", show: str = "", **_kwargs) -> html.Div:
    """Five tabs: Forecast (pick and project), Graphs (every column's forecast at once), Forecast details (values, scores,
    working), Category tracker, About.

    ``?pick=`` (a table to open, from the AI assistant's open_view buttons) and ``?show=`` (a graph to bring up top on the
    Graphs tab) are untrusted: checked in the callbacks, ignored when unknown.
    """
    forecast = [
        html.Div(
            [
                hub.command_hub(
                    "fi-table", "Table", title="Tables that can be forecast", placeholder="Search tables with four or more years of data",
                    nav_label="Topics", shortcut=True, class_name="span-2",
                ),
                hub.command_hub("fi-measure", "Column", title="Column", placeholder="Search this table's columns", persist=False),
                hub.command_hub(
                    "fi-rows", "Rows", title="Rows to forecast", placeholder="Search the rows and pick as many as you like",
                    nav_label="Row groups", persist=False, class_name="span-2",
                ),
                _field("Learn from years starting", dcc.Dropdown(id="fi-start", placeholder="Every available year")),
                hub.command_hub(
                    "fi-formula", "Formula", title="Forecast formula", placeholder="Search formulas",
                    persist=False, value=fc.AUTO, contents=FORMULAS, class_name="span-2",
                ),
                _field(
                    "Years ahead",
                    dcc.Slider(id="fi-horizon", min=1, max=10, step=1, value=DEFAULT_HORIZON, marks={i: str(i) for i in (1, 3, 5, 7, 10)}),
                ),
            ],
            className="card controls grid-3",
        ),
        panel(
            "Projection", graph("fi-chart", height=420),
            subtitle="Solid lines are the values the reports printed. Dashed lines are the forecast, and the shaded band around each "
                     "one is the range the value is 80% likely to fall within. The numbers and the working are under Forecast details.",
            actions=html.Div([chart_type_picker("fi-chart-type"), save_button("fi")], className="panel-actions-row"),
        ),
        html.Div(id="fi-source-line"),
        html.Div(id="fi-notes"),
    ]
    details = [
        context_line("fi-context"),
        callout(CAVEAT),
        html.Div(
            [
                panel("Forecast values", data_table("fi-forecast-table"),
                      subtitle="The forecast for each row and year, with the low and high ends of its 80% likely range."),
                panel(
                    "How each formula did on recent years",
                    data_table("fi-scores-table"),
                    subtitle="Each formula was asked to predict the last few known years using only the years before them. The "
                             "average error shows how far off it was, so lower is better. Auto uses the formula with the lowest error.",
                ),
            ],
            className="grid-2",
        ),
        panel("Sources", html.Div(id="fi-sources"),
              subtitle="The printed tables the forecast learned from, with their pages and links to open or download each report's PDF."),
        panel(
            "How this forecast was calculated",
            html.Div(id="fi-explain"),
            subtitle="For each row: the formula used, the numbers it was fitted with, how it was chosen over the alternatives, and how "
                     "its likely range was worked out.",
        ),
    ]
    category = [
        html.Div(
            [
                hub.command_hub(
                    "fi-cat-table", "Table", title="Track a category: table", placeholder="Search tables with four or more years of data",
                    nav_label="Topics", class_name="span-2",
                ),
                hub.command_hub("fi-cat-measure", "Column", title="Column", placeholder="Search this table's columns", persist=False),
                _field("Category", dcc.Dropdown(id="fi-cat-group", clearable=False), "span-2"),
                hub.command_hub(
                    "fi-cat-formula", "Formula", title="Forecast formula", placeholder="Search formulas",
                    persist=False, value=fc.AUTO, contents=FORMULAS,
                ),
                _field(
                    "Years ahead",
                    dcc.Slider(id="fi-cat-horizon", min=1, max=10, step=1, value=DEFAULT_HORIZON, marks={i: str(i) for i in (1, 3, 5, 7, 10)}),
                ),
            ],
            className="card controls grid-3",
        ),
        panel(
            "Projected change by row",
            html.Div([graph("fi-cat-chart", height=360), html.Div(id="fi-cat-source-line")]),
            subtitle="How much each row is expected to change between its latest reported value and the final forecast year. Green "
                     "bars are rising, red bars are falling, and grey bars are rows without enough history to forecast.",
        ),
        panel(
            "Category tracker",
            html.Div([
                data_table("fi-cat-tracker"),
                html.Details(
                    [html.Summary("Show the sources: the printed tables and their pages", className="details-summary"),
                     html.Div(id="fi-cat-sources")],
                    className="details-box",
                ),
                html.Details(
                    [html.Summary("Show how the projected change is calculated", className="details-summary"),
                     html.P("For each row, the arithmetic behind its projected change, followed by the full working of its forecast.",
                            className="guide-text"),
                     html.Div(id="fi-cat-explain")],
                    className="details-box",
                ),
            ]),
            subtitle="Every row in the category with its history, forecast and past accuracy. Select a row to open its full forecast "
                     "on the Forecast tab, or select a column heading to sort by it.",
        ),
    ]
    info = [
        how_it_works([
            ("Forecast: pick what to project", [PICK_ONE, CTRL_K,
                                                ["Table lists the tables with at least four years of data, grouped by topic. Picking one "
                                                 "fills Column and Rows with that table's own and picks a starting column and rows.",
                                                 "Column: the column to forecast, one at a time.",
                                                 "Rows: as many rows as you like; each gets its own forecast line. " + PICK_MANY]]),
            ("Forecast: set how it's calculated", [["Learn from years starting: leave it on “Every available year”, or pick a later "
                                                    "year so the forecast learns only from recent history.",
                                                    "Formula: Auto (the default) tests every formula on each row's own recent years "
                                                    "and uses whichever predicted them best. Pick a formula to use that one for every row; "
                                                    "each card in the picker says what it does.",
                                                    "Years ahead: drag the slider to forecast 1 to 10 years past the latest reported year."],
                                                   "Every change redraws the chart straight away."]),
            ("Forecast: read the chart", ["Solid lines are the values the reports printed; dashed lines are the forecast; the shaded band "
                                          "around each dashed line is the range the value is 80% likely to fall in. Notes under the chart "
                                          "flag rows that didn't have enough years to forecast.", CHART_HOVER, CHART_TYPE, SAVE_CHART]),
            tg.how_step("the forecasts of the table picked on the Forecast tab (every column that has enough history, five years ahead "
                        "with the Auto formula)"),
            ("Columns that can't be forecast", [f"A forecast needs at least {fc.MIN_POINTS} years of values. On the Graphs tab, columns and "
                                                "rows with fewer are left out of the graphs and named in a note above the cards, instead "
                                                "of drawing an empty chart."]),
            ("The Forecast details tab", ["Everything behind the chart on the Forecast tab:",
                                          ["Forecast values: each row's forecast for every year ahead, with the low and high ends of its range.",
                                           "How each formula did on recent years: each formula predicted the last few known years from the "
                                           "years before them; the table shows how close each one came, as an average error (lower is better), so you can see how far to trust it.",
                                           "Sources: the printed tables the forecast learned from, with their pages.",
                                           "How this forecast was calculated: one section per row with its formula, fitted numbers and range."],
                                          SORT_TABLE, OPEN_PAGE]),
            ("Category tracker: rank a group of rows", [["Table and Column: as on the Forecast tab.",
                                                         "Category: one of the table's row groups. Every row in it is forecast.",
                                                         "Formula and Years ahead: as on the Forecast tab."],
                                                        "Projected change by row is a bar per row: how much it's expected to change from its "
                                                        "latest reported value to the last forecast year. Green bars rise, red bars fall, "
                                                        "grey bars are rows without enough history.",
                                                        "The Category tracker table lists every row with its history, forecast and past "
                                                        "accuracy. Click a row to open its full forecast on the Forecast tab. Under the "
                                                        "table, two folded sections show the sources and the arithmetic behind each row's change."]),
        ], page="Future Insights"),
        about_card("About Future Insights", [
            "Where any number in the Household Diary Study is heading if its past pattern continues, and which rows in a category "
            "are rising or falling fastest.",
            "Forecast projects one or more rows of any table forward, with a likely range. Forecast details lists the forecast "
            "values, how every formula did when tested on recent years, and a full record of how each forecast was calculated. "
            "Category tracker takes a group of related rows, such as every industry that sends bills, forecasts each one, and "
            "ranks them by how much they are expected to change, so you can see at a glance which parts of a category are "
            "growing and which are shrinking.",
            "Only tables with at least four years of data are offered, because a trend can't be judged from fewer points. To make "
            "a forecast learn only from recent years, choose a starting year under \"Learn from years starting\".",
        ]),
        about_card("Making a forecast", [
            "Choose a table, then the column and rows you want to project. You can pick several rows to compare their futures side "
            "by side. Leave the formula on Auto unless you have a reason to prefer one: Auto tests every formula against each row's "
            "own history and uses the most accurate.",
            "The shaded band around each forecast is the range the value is 80% likely to fall within. It widens further out "
            "because uncertainty builds up over time.",
        ]),
        about_card("Tracking a category", [
            "Choose a table and a category within it, and every row in that category is forecast and ranked by its projected "
            "change. This is the quickest way to answer questions like \"which kinds of bills are disappearing fastest?\". Select "
            "any row in the tracker table to open its full forecast on the Forecast tab.",
        ]),
        callout(CAVEAT),
    ]
    return html.Div(
        [
            page_header(NAME, "Where any number in the Household Diary Study is heading if its past pattern continues."),
            dcc.Store(id="fi-pick"),
            subpages("insights", [
                Subpage("forecast", "Forecast", forecast),
                Subpage("graphs", "Graphs", [dcc.Store(id="fi-open", data=pick if isinstance(pick, str) else None), tg.gallery("fi", show=show)]),
                Subpage("details", "Forecast details", details),
                Subpage("category", "Category tracker", category),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Run this page's default queries at startup."""
    repo.get_forecastable_tables(filters, min_years=fc.MIN_POINTS)
    repo.get_latest_data_year()


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    # -- shared table lists ---------------------------------------------------

    """Callbacks for both sections' pickers, forecasts and the tracker."""
    for hub_id in ("fi-table", "fi-cat-table", "fi-measure", "fi-rows", "fi-formula", "fi-cat-measure", "fi-cat-formula"):
        hub.register(app, hub_id)
    register_save_chart(app, "fi", "fi-chart", [State("fi-table", "data")],
                        lambda key: f"Forecast: {repo.get_title_info(key)['title']}" if key else "Forecast", page="insights")

    def graphs_for(title_key, filter_state):
        """The Forecast tab's table, every printing of it, read for the Graphs tab's forecasts."""
        if not (isinstance(title_key, str) and title_key):
            return tg.Loaded(None, empty="Pick a table on the Forecast tab to see its forecasts here.")
        info = repo.get_title_info(title_key)
        cells = repo.get_chart_cells(title_key=title_key, filters=HdsFilters.from_state(filter_state))
        shape = from_cells(cells, title=info.get("title") or "", table_number=info.get("table_number") or "", units=info.get("units") or "")
        return tg.Loaded(shape, "forecast", start_year=_first_forecast_year(repo))

    tg.register(app, repo, "fi", [Input("fi-table", "data")], graphs_for, page="insights",
                name=lambda key: f"Forecasts: {repo.get_title_info(key)['title']}" if isinstance(key, str) and key else "Forecasts")

    @app.callback(
        Output("fi-table-catalog", "data"),
        Output("fi-table", "data"),
        Output("fi-cat-table-catalog", "data"),
        Output("fi-cat-table", "data"),
        *STATE_INPUTS,
        Input("fi-pick", "data"),
        State("fi-table", "data"),
        State("fi-cat-table", "data"),
        State("fi-open", "data"),
    )
    def table_options(filter_state, _refresh, pick, current, current_cat, opened):
        """Filters -> forecastable tables for both sections; a tracker click only moves Section A."""
        tables = repo.get_forecastable_tables(HdsFilters.from_state(filter_state), min_years=fc.MIN_POINTS)
        keys = tables["title_key"].to_list()
        if _only_triggered("fi-pick"):
            # A tracker row was clicked: only Section A's table changes; the catalogs are already in the browser.
            if pick and pick["title_key"] in keys:
                return no_update, pick["title_key"], no_update, no_update
            return no_update, no_update, no_update, no_update
        catalog = topic_catalog(tables, lambda row: [f"Up to {row['max_years']} years", f"{row['rows']} forecastable rows"])
        default = keys[0] if keys else None
        if callback_context.triggered_id is None and opened in keys:  # first load with ?pick= from an assistant button
            current = opened
        return (
            catalog,
            current if current in keys else default,
            catalog,
            current_cat if current_cat in keys else default,
        )

    # -- Section A ------------------------------------------------------------

    @app.callback(
        Output("fi-measure-catalog", "data"),
        Output("fi-measure", "data"),
        Output("fi-rows-catalog", "data"),
        Output("fi-rows", "data"),
        Output("fi-start", "options"),
        Input("fi-table", "data"),
        Input("fi-pick", "data"),
        State(FILTER_STORE, "data"),
    )
    def series_options(title_key, pick, filter_state):
        """Section A table (or a tracker click) -> its columns, rows and start years."""
        if not title_key:
            return [], None, [], [], []
        filters = HdsFilters.from_state(filter_state)
        options = repo.get_compare_options(title_key, filters)
        measures, rows = options["measures"], options["rows"]
        measure, chosen = (measures[0] if measures else None), rows[:DEFAULT_ROWS]
        if pick and pick.get("title_key") == title_key:
            measure = pick["measure"] if pick["measure"] in measures else measure
            chosen = [pick["row"]] if pick["row"] in rows else chosen
        years = repo.get_cells_by_data_year(filters)["data_year"].to_list()
        return measure_catalog(options), measure, rows_catalog(options), chosen, [{"label": str(y), "value": y} for y in years]

    @app.callback(
        Output("fi-chart", "figure"),
        Output("fi-notes", "children"),
        Output("fi-forecast-table", "data"),
        Output("fi-forecast-table", "columns"),
        Output("fi-scores-table", "data"),
        Output("fi-scores-table", "columns"),
        Output("fi-explain", "children"),
        Input("fi-table", "data"),
        Input("fi-measure", "data"),
        Input("fi-rows", "data"),
        Input("fi-start", "value"),
        Input("fi-formula", "data"),
        Input("fi-horizon", "value"),
        Input("fi-chart-type", "value"),
        *STATE_INPUTS,
    )
    def update_forecast(title_key, measure, rows, start, formula, horizon, chart_type, filter_state, _refresh):
        """Section A choices -> forecast chart, notes, values, back-test scores and the working."""
        if not (title_key and measure and rows):
            return empty_figure("Pick a table, a column and at least one row to see a forecast"), None, [], [], [], [], None
        filters = HdsFilters.from_state(filter_state)
        df = repo.get_compare_series(title_key, rows, measure, filters)
        if start:
            df = df.filter(df["data_year"] >= start)
        info = repo.get_title_info(title_key)
        unit = common_unit(df)
        y_title = value_axis_title(info["units"], unit)
        if measure != VALUE_MEASURE:
            y_title = f"{measure} · {y_title}"

        start_year = _first_forecast_year(repo)
        results = {}
        for (series,), part in df.group_by(["series"], maintain_order=True):
            values = part["value"].to_list()
            results[series] = fc.forecast(
                part["data_year"].to_list(),
                values,
                formula=formula or fc.AUTO,
                horizon=horizon or DEFAULT_HORIZON,  # fc.forecast validates and clamps it (it comes from the browser)
                bounds=fc.classify_bounds(values, common_unit(part)),  # each row's own unit
                start_year=start_year,
            )
        group, names = split_group(list(results))
        notes = [f"{names[s]}: {r.note}" for s, r in results.items() if r.note]
        notes_box = callout(" ".join(notes), tone="warn") if notes else None
        return (
            restyle(forecast_figure(results, names, group, y_title, unit), chart_type),
            notes_box,
            *_forecast_table(results, names, y_title),
            *_scores_table(results, names),
            forecast_explain.explain({names[s]: r for s, r in results.items()}, percent=unit == "%"),
        )

    # -- Section B ------------------------------------------------------------

    @app.callback(
        Output("fi-cat-measure-catalog", "data"),
        Output("fi-cat-measure", "data"),
        Input("fi-cat-table", "data"),
        State(FILTER_STORE, "data"),
    )
    def category_measures(title_key, filter_state):
        """Section B table -> its columns."""
        if not title_key:
            return [], None
        options = repo.get_compare_options(title_key, HdsFilters.from_state(filter_state))
        measures = options["measures"]
        return measure_catalog(options), measures[0] if measures else None

    @app.callback(
        Output("fi-cat-group", "options"),
        Output("fi-cat-group", "value"),
        Input("fi-cat-table", "data"),
        Input("fi-cat-measure", "data"),
        State(FILTER_STORE, "data"),
        State("fi-cat-group", "value"),
    )
    def category_groups(title_key, measure, filter_state, current):
        """Section B table and column -> row groups with two or more rows."""
        if not (title_key and measure):
            return [], None
        groups = repo.get_category_groups(title_key, measure, HdsFilters.from_state(filter_state))
        return groups, current if current in groups else (groups[0] if groups else None)

    @app.callback(
        Output("fi-cat-chart", "figure"),
        Output("fi-cat-tracker", "data"),
        Output("fi-cat-tracker", "columns"),
        Output("fi-cat-explain", "children"),
        Input("fi-cat-table", "data"),
        Input("fi-cat-measure", "data"),
        Input("fi-cat-group", "value"),
        Input("fi-cat-formula", "data"),
        Input("fi-cat-horizon", "value"),
        *STATE_INPUTS,
    )
    def update_tracker(title_key, measure, group, formula, horizon, filter_state, _refresh):
        """Section B choices -> projected change per row: chart, tracker table and working."""
        if not (title_key and measure and group):
            return empty_figure("Pick a table, a column and a category to rank its rows"), [], [], None
        df = repo.get_group_series(title_key, measure, group, HdsFilters.from_state(filter_state))
        info = repo.get_title_info(title_key)
        unit = common_unit(df)
        results: dict[str, fc.ForecastResult] = {}
        rows = _tracker_rows(df, formula or fc.AUTO, horizon or DEFAULT_HORIZON, unit, _first_forecast_year(repo), results=results)
        for row in rows:
            row["_key"] = row["row"] if group == ALL_ROWS else f"{group} › {row['row']}"
            row["_title_key"], row["_measure"] = title_key, measure
        labels = {
            "row": group if group != ALL_ROWS else "Row",
            "latest_value": f"Latest ({value_axis_title(info['units'], unit)})",
            "forecast_year": "Forecast year",
            "forecast": "Forecast",
            "years": "Years of data",
            "span": "Data span",
            "latest_year": "Latest year",
            "yearly_change": "Avg. yearly change",
            "projected_change": "Change to forecast",
            "direction": "Direction",
            "formula": "Formula used",
            "past_error": "Past error",
        }
        columns = table_columns(_frame(rows), labels=labels, hidden=("_key", "_title_key", "_measure", "_sort", "_points"))
        return _tracker_figure(rows, group), rows, columns, _tracker_explain(rows, results, unit == "%")

    @app.callback(
        Output("fi-pick", "data"),
        Output(subpage_tab_id("insights", "forecast"), "n_clicks"),
        Input("fi-cat-tracker", "active_cell"),
        State("fi-cat-tracker", "derived_viewport_data"),
        State("fi-cat-tracker", "data"),
        State(subpage_tab_id("insights", "forecast"), "n_clicks"),
        prevent_initial_call=True,
    )
    def open_in_forecast(active_cell, viewport, data, forecast_clicks):
        """Tracker row clicked -> open that row on the Forecast tab (bumping the tab's clicks switches to it)."""
        rows = viewport or data or []
        if not active_cell or active_cell.get("row") is None or active_cell["row"] >= len(rows):
            return None, no_update
        row = rows[active_cell["row"]]
        return {"title_key": row["_title_key"], "measure": row["_measure"], "row": row["_key"]}, bump_clicks(forecast_clicks)

    @app.callback(
        Output("fi-sources", "children"),
        Output("fi-source-line", "children"),
        Input("fi-table", "data"),
        Input("fi-measure", "data"),
        Input("fi-rows", "data"),
        *STATE_INPUTS,
    )
    def forecast_sources(title_key, measure, rows, filter_state, _refresh):
        """Forecast choices -> the printed tables behind the history (Forecast details) and a source line under the chart."""
        srcs = series_sources(repo, title_key, rows if isinstance(rows, list) else [rows] if rows else [], measure,
                              HdsFilters.from_state(filter_state))
        available = source_library().available()
        return (sources_list(srcs, available, empty="Pick a table and rows on the Forecast tab to see where their numbers come from."),
                source_line(srcs, available, "Forecast details"))

    @app.callback(
        Output("fi-cat-sources", "children"),
        Output("fi-cat-source-line", "children"),
        Input("fi-cat-table", "data"),
        Input("fi-cat-measure", "data"),
        *STATE_INPUTS,
    )
    def tracker_sources(title_key, measure, filter_state, _refresh):
        """Category tracker table and column -> every printing it forecasts from, and a source line under its chart."""
        srcs = category_sources(repo, title_key, measure, HdsFilters.from_state(filter_state))
        available = source_library().available()
        return sources_list(srcs, available, empty="Pick a table to see where its numbers come from."), source_line(srcs, available, "the sources below the tracker")

    @app.callback(
        Output("fi-context", "children"),
        Input("fi-table", "data"),
        Input("fi-measure", "data"),
        Input("fi-rows", "data"),
        Input("fi-formula", "data"),
        Input("fi-horizon", "value"),
    )
    def forecast_context(title_key, measure, rows, formula, horizon):
        """Forecast tab choices -> the "Showing: ..." line on Forecast details."""
        if not (title_key and rows):
            return "Pick a table and rows on the Forecast tab to see their numbers here."
        catalog = repo.get_title_catalog()
        match = catalog.filter(catalog["title_key"] == title_key)
        title = match["title"].item() if match.height else title_key
        formula_label = "Auto" if formula in (None, fc.AUTO) else fc.FORMULAS[formula].label if formula in fc.FORMULAS else "Auto"
        return showing(title, measure, short_list(rows), f"{_horizon_value(horizon)} years ahead", formula_label)


def _horizon_value(value) -> int:
    """Years ahead from the slider (browser input), kept to 1-10."""
    try:
        return min(max(int(value), 1), 10)
    except (TypeError, ValueError):
        return DEFAULT_HORIZON


# -- figures and tables --------------------------------------------------------


def _forecast_table(results: dict[str, fc.ForecastResult], names: dict[str, str], y_title: str):
    rows = [
        {"row": names[s], "year": year, "forecast": round(v, 2), "low": round(lo, 2), "high": round(hi, 2), "formula": r.label}
        for s, r in results.items()
        for year, v, lo, hi in zip(r.years, r.values, r.lower, r.upper)
    ]
    labels = {"row": "Row", "year": "Year", "forecast": f"Forecast ({y_title})", "low": "Likely low (80%)", "high": "Likely high (80%)", "formula": "Formula"}
    return rows, table_columns(_frame(rows), labels=labels)


def _scores_table(results: dict[str, fc.ForecastResult], names: dict[str, str]):
    rows = []
    for s, r in results.items():
        for score in r.scores:
            rows.append(
                {
                    "row": names[s],
                    "formula": score.label + ("  ✓ used" if score.key == r.key else ""),
                    "mae": round(score.mae, 2) if score.mae is not None else None,
                    "error_pct": f"{score.error_pct:.1f}%" if score.error_pct is not None else "n/a",
                    "years_tested": score.holdout_years,
                }
            )
    labels = {"row": "Row", "formula": "Formula", "mae": "Avg. error (units)", "error_pct": "Error vs. level", "years_tested": "Years tested"}
    return rows, table_columns(_frame(rows), labels=labels)


def _tracker_rows(df, formula: str, horizon: int, unit: str, start_year: Optional[int] = None, *, results: Optional[dict] = None) -> list[dict]:
    """One tracker row per series; `results`, if given, collects each series' ForecastResult (for the working)."""
    rows = []
    for (series,), part in df.group_by(["series"], maintain_order=True):
        years, values = part["data_year"].to_list(), part["value"].to_list()
        bounds = fc.classify_bounds(values, common_unit(part))
        result = fc.forecast(years, values, formula=formula, horizon=horizon, bounds=bounds, start_year=start_year)
        trend = fc.summarize_trend(years, values, bounds=bounds)
        if results is not None:
            results[series] = result
        projected = direction = None
        if result.ok:
            end = result.values[-1]
            if trend.change_kind == "points" or trend.last_value == 0:
                projected = end - trend.last_value
                shown = f"{projected:+.1f} pts"
            else:
                projected = 100 * (end - trend.last_value) / abs(trend.last_value)
                shown = f"{projected:+.1f}%"
            direction = "→ flat" if abs(projected) < FLAT_THRESHOLD else ("↑ up" if projected > 0 else "↓ down")
        used = next((s for s in result.scores if s.key == result.key), None)
        rows.append(
            {
                "row": series,
                "years": len(result.history_years),
                "span": f"{trend.first_year}–{trend.last_year}",
                "latest_year": trend.last_year,
                "latest_value": round(trend.last_value, 2),
                "yearly_change": _change_text(trend),
                "forecast_year": result.years[-1] if result.ok else None,
                "forecast": round(result.values[-1], 2) if result.ok else None,
                "projected_change": shown if result.ok else "not enough data",
                "direction": direction or "—",
                "formula": result.label if result.ok else "—",
                "past_error": f"{used.error_pct:.1f}%" if used and used.error_pct is not None else "n/a",
                "_sort": projected,
                "_points": trend.change_kind == "points" or trend.last_value == 0,
            }
        )
    rows.sort(key=lambda r: (r["_sort"] is None, -(r["_sort"] or 0)))
    return rows


def _tracker_explain(rows: list[dict], results: dict[str, fc.ForecastResult], percent: bool):
    """Each row's projected change worked out with its numbers, then its forecast's working; in the table's order."""
    if not rows:
        return None
    sections = []
    for row in rows:
        r = results[row["row"]]
        working = forecast_explain.change_working(
            row["row"], r.history_years[-1], r.history_values[-1],
            r.years[-1] if r.ok else None, r.values[-1] if r.ok else None, row["_points"],
        )
        sections.append(forecast_explain.series_section(row["row"], r, percent=percent, extra=[working]))
    return html.Div(
        [
            html.P(
                "Each row is forecast on its own, using the same formulas and back-test as the section above. The change is measured "
                "from the row's latest reported value to its final forecast year. For shares, and for rows whose first or latest value "
                "is zero or below, it is given in percentage points, because a percent of a percent (or of zero) would be misleading. "
                f"Otherwise it is given as a percentage of the latest value. Changes smaller than {FLAT_THRESHOLD:g} are counted as flat.",
                className="guide-text",
            ),
            *sections,
        ],
        className="fx-explain",
    )


def _tracker_figure(rows: list[dict], group: str) -> go.Figure:
    if not rows:
        return empty_figure()
    ordered = sorted(rows, key=lambda r: (r["_sort"] is None, r["_sort"] if r["_sort"] is not None else 0))
    points = any("pts" in r["projected_change"] for r in rows)
    # Status colors, always paired with the signed value label on the bar.
    colors = [NEUTRAL if r["_sort"] is None else (GOOD if r["_sort"] >= 0 else CRITICAL) for r in ordered]
    fig = go.Figure(
        go.Bar(
            x=[r["_sort"] or 0 for r in ordered],
            y=[short_label(r["row"], 32) for r in ordered],
            orientation="h",
            marker=dict(color=colors, cornerradius=4),
            text=[r["projected_change"] if r["_sort"] is not None else "no forecast" for r in ordered],
            textposition="outside", cliponaxis=False, textfont=dict(color=INK, size=12),
            customdata=[[r["row"], r["projected_change"], r["formula"], r["forecast_year"] or "—", r["span"]] for r in ordered],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]} by %{customdata[3]}<br>Data %{customdata[4]} · %{customdata[2]}<extra></extra>",
        )
    )
    fig.update_layout(hovermode="closest", xaxis=dict(gridcolor=GRID, zeroline=True, zerolinecolor=INK_MUTED, zerolinewidth=1), yaxis=dict(showgrid=False))
    fit_axes(fig, "x", pad=0.3, include_zero=True)  # room for the value printed outside each bar
    fig.update_yaxes(range=[-0.5, len(ordered) - 0.5], autorange=False)  # one slot per row, even after a smaller category
    end_year = max((r["forecast_year"] for r in rows if r["forecast_year"]), default=None)
    by = f" by {end_year}" if end_year else ""
    x_title = f"Projected change from the latest value{by} ({'percentage points' if points else '% of latest value'})"
    return label_axes(fig, x_title=x_title, y_title=group if group != ALL_ROWS else "Row", suffix="" if points else "%")


# -- helpers -------------------------------------------------------------------


def _first_forecast_year(repo: AnalyticsRepository) -> Optional[int]:
    """The year after the latest year any report covers (2026 when the data runs to 2025)."""
    latest = repo.get_latest_data_year()
    return latest + 1 if latest is not None else None


def _only_triggered(component_id: str) -> bool:
    triggered = callback_context.triggered
    return bool(triggered) and all(t["prop_id"].startswith(component_id + ".") for t in triggered)


def _change_text(trend: fc.Trend) -> str:
    if trend.yearly_change is None:
        return "—"
    return f"{trend.yearly_change:+.1f} pts/yr" if trend.change_kind == "points" else f"{trend.yearly_change:+.1f}%/yr"


def _frame(rows: list[dict]):
    import polars as pl

    return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
