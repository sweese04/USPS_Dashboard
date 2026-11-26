"""Which graphs suit a table: the cards of a table's Graphs tab (dashboard/table_graphs.py draws them).

`recommend(shape, mode)` looks at a `models.table_shape.Shape` and returns `Chart` specs, the most useful first (the
first becomes the big graph). Each graph shows as much of the table as reads well at once:

    bars      every row of one measure, one bar per year side by side                (a single report's table)
    lines     every row of one measure over the years                                (across reports)
    measures  every measure side by side for each row, in the latest year            (when the columns are comparable)
    split     each row's measures stacked to 100%                                    (when the columns split a whole)
    shares    each year's rows stacked to 100%                                       (when the rows split a whole)
    change    first year against the latest, one line per row                        (two years or more)
    heatmap   every value of the table at once, shaded within each column            (big tables)
    forecast  the next five years of every row with enough history                   (Trends, Forecast ticked)

A table with row groups also gets one graph per group. Pure Python; the specs carry no figures, only what to draw.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import polars as pl

from models import forecast as fc
from models.table_shape import Shape, is_total

MODES = ("table", "years", "forecast")
MAX_CHARTS = 12
MAX_MEASURE_CARDS = 6
MAX_GROUP_CARDS = 6
HEATMAP_MIN_ROWS = 8
STALE_YEARS = 4         # a row whose values stop this many years before its column's latest year isn't forecast
LINES_FROM_YEARS = 5    # a single report's table that prints this many years reads better as lines than as bars


@dataclass(frozen=True)
class Chart:
    """One graph of a table: what to draw (kind, measure, row group) and how to describe it on its card."""
    key: str
    kind: str
    title: str
    blurb: str
    measure: Optional[str] = None
    group: Optional[str] = None


@dataclass
class Plan:
    """The graphs for a table, and notes about what couldn't be drawn (columns too short to forecast, ...)."""
    charts: list[Chart]
    notes: list[str]

    def get(self, key: Optional[str]) -> Optional[Chart]:
        """The chart with this key, or None."""
        return next((c for c in self.charts if c.key == key), None)


def recommend(shape: Shape, mode: str = "table") -> Plan:
    """The graphs that suit `shape` in `mode` ("table": one report's table; "years": every printing across reports;
    "forecast": projections), most useful first, at most MAX_CHARTS."""
    if shape.empty:
        return Plan([], [])
    mode = mode if mode in MODES else "table"
    parts = [m for m in shape.measures if not is_total(m)] or list(shape.measures)
    measures = parts + [m for m in shape.measures if m not in parts]
    if mode == "forecast":
        return _forecast(shape, measures)
    charts: list[Chart] = []
    over_time = mode == "years"
    first = measures[0]

    for m in measures[:MAX_MEASURE_CARDS]:
        years = shape.years(m)
        rows = shape.chart_rows(m)
        many = f"{len(rows)} row{'s' if len(rows) != 1 else ''}"
        if (over_time and len(years) >= 2) or len(years) >= LINES_FROM_YEARS:
            charts.append(Chart(f"lines:{m}", "lines", _name(m, shape), f"{many} over {_span(years)}.", measure=m))
        else:
            what = f"{many}, {', '.join(map(str, years))} side by side" if len(years) > 1 else f"{many}, {years[0]}"
            charts.append(Chart(f"bars:{m}", "bars", _name(m, shape), what + ".", measure=m))

    comparable = [m for m in parts if shape.unit(m) == shape.unit(first)]
    if 2 <= len(comparable) <= 12:
        if shape.measures_add_to_100(comparable):
            charts.insert(0, Chart("split", "split", "How each row splits across the columns",
                                   f"Each row's {len(comparable)} columns stacked to 100% (latest year).", measure=first))
        else:
            spot = 0 if not over_time else 1
            charts.insert(spot, Chart("measures", "measures", "Every column side by side",
                                      f"All {len(comparable)} columns for each row (latest year).", measure=first))

    for m in parts[:2]:
        rows = shape.chart_rows(m)
        if shape.adds_to_100(m, rows):
            charts.append(Chart(f"shares:{m}", "shares", f"Shares · {_name(m, shape)}", "How the whole divides between the rows, year by year.", measure=m))
        for g in shape.group_order:
            if shape.adds_to_100(m, shape.chart_rows(m, g)) and len(shape.chart_rows(m, g)) > 2:
                charts.append(Chart(f"shares:{m}:{g}", "shares", f"Shares · {g}", f"How {g} divides, year by year ({_name(m, shape)}).", measure=m, group=g))

    groups = [g for g in shape.group_order if len(shape.chart_rows(first, g)) >= 2]
    for g in groups[:MAX_GROUP_CARDS]:
        kind = "lines" if (over_time and len(shape.years(first)) >= 2) or len(shape.years(first)) >= LINES_FROM_YEARS else "bars"
        n = len(shape.chart_rows(first, g))
        charts.append(Chart(f"{kind}:{first}:{g}", kind, g, f"The {n} rows under {g} ({_name(first, shape)}).", measure=first, group=g))

    years = shape.years(first)
    if len(years) >= 2 and len(shape.chart_rows(first)) >= 2:
        charts.append(Chart(f"change:{first}", "change", f"Change since {years[0]}",
                            f"{years[0]} against {years[-1]} for every row ({_name(first, shape)}).", measure=first))

    columns = sum(len(shape.years(m)) for m in parts) if not over_time else len(years)
    if len(shape.chart_rows(first)) >= HEATMAP_MIN_ROWS and columns >= 4:
        what = "every column and year" if not over_time else f"every year from {_span(years)}"
        charts.append(Chart("heatmap", "heatmap", "The whole table at a glance",
                            f"All rows × {what}, shaded within each column.", measure=first))

    return Plan(_unique(charts)[:MAX_CHARTS], [])


def forecastable_rows(shape: Shape, measure: str, group: Optional[str] = None) -> list[str]:
    """Rows of `measure` (in `group`) with enough years of values to forecast (fc.MIN_POINTS) that are still being printed
    (their last value within STALE_YEARS of the measure's latest year), in printed order."""
    df = shape.frame(measure)
    if df.is_empty():
        return []
    latest = int(df["year"].max())
    stats = {r: (n, last) for r, n, last in df.group_by("row").agg(pl.col("year").n_unique().alias("n"), pl.col("year").max().alias("last")).iter_rows()}
    return [r for r in shape.chart_rows(measure, group, with_totals=True)
            if r in stats and stats[r][0] >= fc.MIN_POINTS and stats[r][1] >= latest - STALE_YEARS]


def _forecast(shape: Shape, measures: list[str]) -> Plan:
    charts, short = [], []
    for m in measures:
        rows = forecastable_rows(shape, m)
        if not rows:
            short.append(_name(m, shape))
            continue
        if len(charts) >= MAX_MEASURE_CARDS:
            continue
        skipped = len(shape.chart_rows(m, with_totals=True)) - len(rows)
        blurb = f"{len(rows)} row{'s' if len(rows) != 1 else ''} with {fc.MIN_POINTS}+ years of recent history"
        charts.append(Chart(f"forecast:{m}", "forecast", _name(m, shape),
                            blurb + (f"; {skipped} too short or no longer printed, so not forecast." if skipped else "."), measure=m))
    if charts:
        first = charts[0].measure
        for g in shape.group_order[:MAX_GROUP_CARDS]:
            rows = forecastable_rows(shape, first, g)
            if len(rows) >= 2:
                charts.append(Chart(f"forecast:{first}:{g}", "forecast", g, f"The {len(rows)} forecastable rows under {g}.", measure=first, group=g))
    notes = []
    if short:
        notes.append(f"Not enough recent history to forecast ({fc.MIN_POINTS} years are needed, up to the latest years): " + "; ".join(short[:8])
                     + (f" and {len(short) - 8} more" if len(short) > 8 else "") + ".")
    return Plan(charts[:MAX_CHARTS], notes)


def _name(measure: str, shape: Shape) -> str:
    """A card title for a measure ("Value" becomes the table's units, or "Values")."""
    return shape.axis_title(measure) if measure == "Value" else measure


def _span(years: list[int]) -> str:
    return f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0])


def _unique(charts: list[Chart]) -> list[Chart]:
    seen, out = set(), []
    for c in charts:
        if c.key not in seen:
            seen.add(c.key)
            out.append(c)
    return out
