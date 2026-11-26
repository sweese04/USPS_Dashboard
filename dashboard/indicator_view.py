"""One indicator as it's shown: chosen lines, forecasts, chart, table, sources and caveats.

Shared by the indicator page (`pages/topic_detail.py`), the PDF reports
(`report_pdf.py`) and the AI write-ups, so a PDF or a write-up always matches
what the page shows for the same choices.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import polars as pl
from dash import dcc, html

from dashboard.components import table_columns
from dashboard.sources_view import sources_list
from dashboard.charts import forecast_figure
from dashboard.theme import empty_figure, restyle
from models import forecast as fc
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters
from models.sources import stitched_sources

HORIZON = 5
FORECAST_CAVEAT = ("Forecasts are drawn as dashed lines, with a shaded band showing the range the value is 80% likely to fall within. "
                   "They simply continue each line's past pattern, so they can't foresee new events such as price changes, new "
                   "technology or a recession. Treat them as a sense of direction rather than a prediction.")


def unit_phrase(unit: str) -> str:
    """An axis title for use mid-sentence ("Billions of pieces" -> "billions of pieces"); acronyms such as "USPS" are left alone."""
    unit = (unit or "").strip() or "the units shown"
    return unit[0].lower() + unit[1:] if len(unit) > 1 and unit[1].islower() else unit


@dataclass
class View:
    """An indicator computed for one set of choices (lines, forecast on/off, filters)."""
    indicator: ind.Indicator
    df: pl.DataFrame                      # every line of the indicator, for the filters given
    chosen: list[str]                     # lines shown, in the indicator's order, that have data
    results: dict[str, fc.ForecastResult] = field(default_factory=dict)  # history (+ forecast when on) per chosen line
    notes: list[str] = field(default_factory=list)                        # forecast warnings
    forecast: bool = False
    sources: list = field(default_factory=list)                           # models.sources.Source: the printed tables behind the chosen lines

    @property
    def caveats(self) -> list[str]:
        """The indicator's own note, plus the forecast caveat when forecasts are shown."""
        out = [self.indicator.note] if self.indicator.note else []
        return out + ([FORECAST_CAVEAT] if self.forecast else [])

    def lines(self) -> dict[str, tuple[list[int], list[float]]]:
        """name -> (years, values) of the reported history, as charted."""
        return {n: (r.history_years, r.history_values) for n, r in self.results.items()}

    @property
    def linked(self) -> bool:
        """Whether any value shown was carried over from an older table (renamed or converted: models/table_links.py)."""
        df = self.shown
        return not df.is_empty() and "link_how" in df.columns and df["link_how"].is_not_null().any()

    @property
    def converted(self) -> bool:
        """Whether any value shown was divided by a household count."""
        df = self.shown
        return not df.is_empty() and "link_hh_table" in df.columns and (df["link_how"].str.contains("households").fill_null(False)).any()

    @property
    def shown(self) -> pl.DataFrame:
        """The rows of the chosen lines."""
        if self.df is None or self.df.is_empty() or not self.chosen:
            return pl.DataFrame(schema=ind.EMPTY_SCHEMA)
        return self.df.filter(pl.col("line").is_in(self.chosen))


def compute(repo: AnalyticsRepository, indicator: ind.Indicator, lines: Optional[list[str]], forecast: bool, filters: HdsFilters) -> View:
    """Everything the page, PDF and write-up need for `indicator`.

    `lines` are the line names picked in the page's hub (None: every shown line);
    names that aren't lines of the indicator, or have no data under `filters`, are dropped.
    With `forecast` off, each result holds only the history (`ok` is False).
    """
    df = ind.load(repo, indicator, filters)
    by_line = {key[0]: part.sort("data_year") for key, part in df.partition_by("line", as_dict=True).items()} if not df.is_empty() else {}
    wanted = lines if lines is not None else [line.name for line in indicator.shown_lines]
    chosen = [n for n in wanted if n in by_line]
    view = View(indicator, df, chosen, forecast=forecast)
    view.sources = stitched_sources(repo, df.filter(pl.col("line").is_in(chosen))) if chosen else []
    latest = repo.get_latest_data_year() if forecast else None
    for name in chosen:
        part = by_line[name]
        years, values = part["data_year"].to_list(), part["value"].to_list()
        if forecast:
            bounds = fc.PERCENT if indicator.percent else fc.classify_bounds(values)
            result = fc.forecast(years, values, horizon=HORIZON, bounds=bounds, start_year=latest + 1 if latest else None)
            if result.note:
                view.notes.append(f"{name}: {result.note}")
        else:
            result = fc.ForecastResult("", "", [int(y) for y in years], [float(v) for v in values])
        view.results[name] = result
    return view


def figure(view: View, chart_type: Optional[str] = None, empty_message: str = "There is no data to show for this graph"):
    """The indicator's chart (history, plus dashed forecasts and bands when on) in `chart_type`."""
    if view.indicator is None or not view.chosen:
        return empty_figure(empty_message)
    ind_ = view.indicator
    fig = forecast_figure(view.results, {n: n for n in view.chosen}, None, ind_.unit, "%" if ind_.percent else "", legend_title="")
    return restyle(fig, chart_type)


def table(view: View):
    """One row per year (newest first), one column per chosen line: (rows, DataTable columns)."""
    df = view.df.filter(pl.col("line").is_in(view.chosen))
    if df.is_empty():
        return [], []
    wide = df.pivot(on="line", index="data_year", values="value", aggregate_function="first").sort("data_year", descending=True)
    ordered = [n for n in view.chosen if n in wide.columns]
    wide = wide.select("data_year", *ordered)
    suffix = " (%)" if view.indicator.percent else ""
    return wide.to_dicts(), table_columns(wide, labels={"data_year": "Year", **{n: n + suffix for n in ordered}})


def comparison(view: View):
    """The "Printed and converted" table: one row per line and year (newest first): the value drawn, the number as printed,
    where it was printed, and how it was carried over ("As printed" for values used unchanged). (rows, DataTable columns)."""
    df = view.shown
    if df.is_empty():
        return [], []
    suffix = " (%)" if view.indicator.percent else ""
    rows = []
    for r in df.sort(["data_year", "line"], descending=[True, False]).iter_rows(named=True):
        rows.append({
            "year": r["data_year"], "line": r["line"], "drawn": r["value"], "printed": r.get("printed"),
            "where": f"{r['report_id']} Table {r['table_number']}" if r.get("report_id") else "",
            "how": r.get("link_how") or "As printed.",
        })
    labels = {"year": "Year", "line": "Line", "drawn": f"Value drawn{suffix}", "printed": "As printed", "where": "Printed in",
              "how": "How it was carried over"}
    return rows, [{"name": labels[k], "id": k, **({"type": "numeric"} if k in ("year", "drawn", "printed") else {})} for k in labels]


def households_used(view: View, counts: dict) -> list[dict]:
    """The household counts this view's converted values were divided by: [{year, millions, source}] oldest first (`counts`
    is models.table_links.households(repo))."""
    df = view.shown
    if df.is_empty() or "link_how" not in df.columns:
        return []
    years = sorted(set(df.filter(pl.col("link_how").str.contains("million households").fill_null(False))["data_year"].to_list()))
    return [{"year": y, "millions": round(counts[y].millions, 1), "source": counts[y].source} for y in years if y in counts]


def source_rows(df: pl.DataFrame) -> list[tuple[str, int, int, list[str]]]:
    """(table number, first year, last year, reports) for every table that supplied values."""
    if df.is_empty():
        return []
    by_table = df.group_by("table_number").agg(
        pl.col("data_year").min().alias("y0"), pl.col("data_year").max().alias("y1"), pl.col("report_id").unique().sort(),
    )
    return [tuple(row) for row in by_table.sort("y0").iter_rows()]


def sources(view: View, available: set[str]) -> html.Div:
    """Which printed tables supplied the numbers shown, with their pages and links to open each report's PDF there."""
    return html.Div(
        [
            sources_list(view.sources, available, empty="No values have been published for these lines yet.", intro=(
                "These numbers are joined together from the Household Diary Study tables listed below, one entry for each report "
                "that supplied a year. Most years were printed in more than one report, because each report repeats some earlier "
                "years for comparison; the newest report's value is used, since later reports include any corrections the Postal "
                "Service made. Open a report at the table's page to check any number against the original.")),
            html.P(["To see every row exactly as it was printed, open ", dcc.Link("Trends", href="/trends"),
                    " in the analyst workspace and pick the same table."], className="guide-text"),
        ]
    )
