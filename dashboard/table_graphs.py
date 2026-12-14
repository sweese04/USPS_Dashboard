"""The Graphs tab: a whole table drawn as a set of graphs, one big graph on top and the others as cards below.

Shared by Trends' As printed tab (one report's table) and Trends (every printing of a title, over the years or, with
Forecast ticked, as forecasts). `models.table_shape` reads the table as rows × measures × years, `models.table_charts` picks the
graphs that suit it, and this module draws them and runs the tab:

    gallery(prefix, controls=None, lead_actions=None)
                                              the layout: the big graph, its source line, and N_SLOTS card slots
    register(app, repo, prefix, inputs, load, page, name)
                                              one callback that draws everything; clicking a card swaps it with the big graph
    figure(shape, chart, ...)                 one graph, big or as a card's small preview
    key(fig)                                  a card's key under its preview, as on the Topics cards: a swatch and name for
                                              each line or bar series the preview draws (at most KEY_ENTRIES, then "+N more")

A page can also hand over a **lead** chart of its own (`Lead`, on `Loaded.lead`): Trends draws the rows the user picked.
It comes first, as the big graph, whenever the page's choices change, and otherwise sits among the cards and swaps like
any of them. `lead_actions` (e.g. a chart-type switch) apply only to it, so they show only while it's the big graph.

The cards are fixed slots (`<prefix>-tg-card-<i>`) whose contents change, so a click is an ordinary n_clicks input (no
pattern-matching ids) and re-drawing a card never counts as a click. Which graph sits where is kept in
`<prefix>-tg-order`, a browser store and so untrusted: it's only used when it names exactly the current table's graphs.
The callback is registered through the page's `app`, so it carries the page's permission.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import plotly.graph_objects as go
import polars as pl
from dash import Input, Output, State, ctx, dcc, html, no_update

from dashboard.charts import forecast_figure
from dashboard.components import callout
from dashboard.library_view import register_save_chart, save_button
from dashboard.sources_view import source_library, source_line
from dashboard.state import STATE_INPUTS
from dashboard.theme import BASELINE, GRID, INK, INK_MUTED, OTHER, SERIES, SURFACE, alpha, empty_figure, end_labels, fit_axes, short_label
from models import forecast as fc
from models.table_charts import Chart, forecastable_rows, recommend
from models.table_shape import Shape
from models.sources import drawn_sources

N_SLOTS = 11                       # cards under the big graph (table_charts.MAX_CHARTS - 1)
COLORED = 8                        # rows drawn in colour; the rest are grey "other rows"
MINI_HEIGHT = 170
TOP_MARGIN = 86                    # space above a horizontal chart for its key and the value axis' tick labels
YEAR_LIGHT, YEAR_DARK = (196, 210, 234), (29, 63, 122)   # oldest and newest year's bar colour
KIND_LABELS = {"bars": "Bars", "lines": "Over time", "measures": "All columns", "split": "Split to 100%", "shares": "Shares",
               "change": "Change", "heatmap": "Heat map", "forecast": "Forecast"}
HORIZON = 5
CONFIG = {"displaylogo": False, "responsive": True, "modeBarButtonsToRemove": ["lasso2d", "select2d"]}
MINI_CONFIG = {"staticPlot": True, "displayModeBar": False, "responsive": True}
KEY_ENTRIES = 3                    # names in a card's key, as on the Topics cards (pages/topics.py SPARK_LINES); the rest "+N more"


LEAD = "lead"                      # the lead chart's key in the gallery's order


@dataclass
class Lead:
    """A page's own chart, drawn from the user's choices (Trends: the picked rows), shown first among the table's graphs."""
    figure: go.Figure
    title: str
    blurb: str
    label: str = "Your rows"           # the card's kind label when it's down among the cards
    sources: list = field(default_factory=list)   # models.sources.Source: the printed tables behind it, for its source line
    sources_where: str = "the Values tab"         # where the full list of sources is, for the source line
    note: Any = None                   # a component shown under the big graph while it's there (e.g. rows too short to forecast)
    height: int = 440


@dataclass
class Loaded:
    """What a page hands the gallery for its current choices: the table, how to read it, and the empty-state message."""
    shape: Optional[Shape]
    mode: str = "table"            # table_charts.MODES
    editions: bool = False         # draw earlier printings as hollow dots on the over-time graphs
    start_year: Optional[int] = None  # first forecast year (forecast mode)
    empty: str = "Pick a table to see its graphs."
    lead: Optional[Lead] = None    # the page's own chart, first among the graphs


# --- figures --------------------------------------------------------------------------------------------------------

def figure(shape: Shape, chart: Chart, *, mini: bool = False, editions: bool = False, start_year: Optional[int] = None,
           cache: Optional[dict] = None) -> tuple[go.Figure, int]:
    """One graph of `shape` and the height it wants in pixels. `mini` draws a card's preview (no labels or legend)."""
    builder = {"bars": _bars, "lines": _lines, "measures": _measures, "split": _split, "shares": _shares, "change": _change,
               "heatmap": _heatmap, "forecast": _forecast}.get(chart.kind)
    if builder is None:
        return empty_figure("This graph can't be drawn."), 300
    fig, height = builder(shape, chart, editions=editions, start_year=start_year, cache=cache if cache is not None else {})
    fig.update_layout(transition={"duration": 0})  # the big graph switches between unrelated charts; don't animate stale ranges
    if mini:
        return _mini(fig), MINI_HEIGHT
    if fig.layout.xaxis.side == "top" and fig.layout.showlegend is not False:  # put the key above a top axis' tick labels, not on them
        fig.update_layout(margin=dict(t=TOP_MARGIN, b=16), legend=dict(yanchor="bottom", y=1 + (TOP_MARGIN - 40) / max(height - TOP_MARGIN - 16, 100)))
    return fig, height


def _label_margin(fig: go.Figure, names: list[str]) -> None:
    """Room on the left for the longest row label (Plotly's own automatic margin can measure before the web font loads)."""
    longest = max((len(n) for n in names), default=0)
    fig.update_layout(margin=dict(l=int(min(360, 18 + 6.7 * longest))), yaxis=dict(automargin=False))


def year_colors(years: list[int]) -> dict[int, str]:
    """Years as shades of one blue, oldest lightest, so a table's years read as a sequence rather than as categories."""
    if len(years) == 1:
        return {years[0]: SERIES[0]}
    out = {}
    for i, y in enumerate(years):
        t = i / (len(years) - 1)
        out[y] = "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(YEAR_LIGHT, YEAR_DARK))
    return out


def fmt(value: Optional[float], unit: str = "") -> str:
    """A value as printed on a graph: "16.0%", "$1,204", "0.75", "41,687"."""
    if value is None:
        return ""
    if unit == "%":
        return f"{value:,.1f}%"
    text = f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}".rstrip("0").rstrip(".") if abs(value) < 10 else f"{value:,.1f}"
    return f"${text}" if unit == "$" else text


def _row_colors(shape: Shape, rows: list[str], measure: str) -> dict[str, str]:
    """Up to COLORED rows in colour (the largest by their latest value when there are more), the rest grey."""
    if len(rows) <= COLORED:
        return {r: SERIES[i % len(SERIES)] for i, r in enumerate(rows)}
    df = shape.frame(measure, rows).sort("year").group_by("row").agg(pl.col("value").last())
    latest = dict(df.iter_rows())
    top = sorted(rows, key=lambda r: -(latest.get(r) or 0))[:COLORED - 1]
    ordered = [r for r in rows if r in top]
    return {r: SERIES[ordered.index(r)] if r in ordered else OTHER for r in rows}


def _suffix(unit: str) -> tuple[str, str]:
    return ("%" if unit == "%" else ""), ("$" if unit == "$" else "")


def _lookup(df: pl.DataFrame) -> dict[tuple[str, int], float]:
    return {(r, y): v for r, y, v in df.select("row", "year", "value").iter_rows()}


def _category_height(rows: int, per_row: float, *, base: int = 130, low: int = 340, high: int = 1500) -> int:
    return int(min(max(base + rows * per_row, low), high))


def _horizontal(names: list[str]) -> bool:
    return len(names) > 5 or max((len(n) for n in names), default=0) > 14


def _bar_axes(fig: go.Figure, horizontal: bool, names: list[str], unit: str, title: str) -> None:
    """Category axis in printed order (top to bottom when horizontal), value axis from zero with the unit on its ticks."""
    suffix, prefix = _suffix(unit)
    cat = dict(type="category", categoryorder="array", categoryarray=names, automargin=True, showgrid=False, ticks="",
               tickfont=dict(color=INK, size=12))
    val = dict(gridcolor=GRID, ticksuffix=suffix, tickprefix=prefix, separatethousands=True, zeroline=True, zerolinecolor=BASELINE,
               title=dict(text=title, font=dict(color=INK_MUTED, size=12), standoff=8))
    if horizontal:
        fig.update_layout(yaxis={**cat, "autorange": "reversed"}, xaxis={**val, "side": "top", "title": dict(text="")})
        _label_margin(fig, names)
        fit_axes(fig, "x", pad=0.1, include_zero=True)
    else:
        fig.update_layout(xaxis={**cat, "tickangle": -30 if max((len(n) for n in names), default=0) > 10 else 0}, yaxis=val)
        fit_axes(fig, "y", pad=0.1, include_zero=True)


def _legend(fig: go.Figure, show: bool, title: str = "") -> None:
    fig.update_layout(showlegend=show, legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0,
                                                   title=dict(text=f"{title}  " if title else ""), font=dict(size=12.5)))


def _bars(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """Every row of one measure, the years side by side (newest darkest)."""
    m = chart.measure
    rows = shape.chart_rows(m, chart.group)
    df = shape.frame(m, rows)
    years = sorted(df["year"].unique().to_list())[-6:]
    names = [shape.names[r] for r in rows]
    unit = shape.unit(m)
    horizontal = _horizontal(names)
    values, colors = _lookup(df), year_colors(years)
    labels = len(rows) * len(years) <= 72
    suffix, prefix = _suffix(unit)
    fig = go.Figure()
    for y in years:
        xs = [values.get((r, y)) for r in rows]
        bar = dict(name=str(y), marker=dict(color=colors[y], line=dict(width=0)), text=[fmt(v, unit) for v in xs] if labels else None,
                   textposition="outside", cliponaxis=False, textfont=dict(size=11, color=INK_MUTED),
                   hovertemplate=f"<b>%{{{'y' if horizontal else 'x'}}}</b><br>{y}: {prefix}%{{{'x' if horizontal else 'y'}:,}}{suffix}<extra></extra>")
        fig.add_trace(go.Bar(x=xs, y=names, orientation="h", **bar) if horizontal else go.Bar(x=names, y=xs, **bar))
    fig.update_layout(barmode="group", bargap=0.28, bargroupgap=0.06, hovermode="closest")
    _bar_axes(fig, horizontal, names, unit, shape.axis_title(m))
    _legend(fig, len(years) > 1, "Year")
    height = _category_height(len(rows), len(years) * 9 + 14) if horizontal else 440
    return fig, height


def _lines(shape: Shape, chart: Chart, *, editions: bool = False, **_kw) -> tuple[go.Figure, int]:
    """Every row of one measure over the years: up to COLORED rows in colour, the rest grey; earlier printings as hollow dots."""
    m = chart.measure
    rows = shape.chart_rows(m, chart.group)
    df = shape.frame(m, rows).sort("year")
    unit = shape.unit(m)
    suffix, prefix = _suffix(unit)
    colors = _row_colors(shape, rows, m)
    by_row = {k[0]: part for k, part in df.partition_by("row", as_dict=True).items()}
    fig = go.Figure()
    grey_shown = False
    n_grey = sum(1 for r in rows if colors[r] == OTHER)
    for r in sorted(rows, key=lambda r: colors[r] != OTHER, reverse=False):  # grey first, so coloured lines sit on top
        part = by_row.get(r)
        if part is None:
            continue
        grey = colors[r] == OTHER
        name = shape.names[r]
        fig.add_trace(go.Scatter(
            x=part["year"].to_list(), y=part["value"].to_list(), customdata=part["report_id"].to_list(),
            name=f"Other rows ({n_grey})" if grey else short_label(name), legendgroup="other" if grey else r,
            showlegend=not grey or not grey_shown, mode="lines" if grey else "lines+markers",
            line=dict(color=alpha(OTHER, 0.55) if grey else colors[r], width=1.3 if grey else 2.8),
            marker=dict(size=7, line=dict(color=SURFACE, width=1.5)),
            hovertemplate=f"<b>{name}</b><br>%{{x}}: {prefix}%{{y:,}}{suffix}<br>From the %{{customdata}} report<extra></extra>",
        ))
        grey_shown = grey_shown or grey
    if editions:
        older = shape.frame(m, rows, newest=False).filter(~pl.col("newest"))
        for k, part in older.partition_by("row", as_dict=True).items():
            r = k[0]
            color = alpha(OTHER, 0.6) if colors.get(r) == OTHER else colors.get(r, OTHER)
            fig.add_trace(go.Scatter(
                x=part["year"].to_list(), y=part["value"].to_list(), customdata=part["report_id"].to_list(), mode="markers",
                name=f"{shape.names[r]} (earlier printings)", legendgroup="other" if colors.get(r) == OTHER else r, showlegend=False,
                marker=dict(symbol="circle-open", size=8, color=color, line=dict(width=1.6)),
                hovertemplate=f"<b>{shape.names[r]}</b><br>%{{x}}: {prefix}%{{y:,}}{suffix}<br>As first printed in the %{{customdata}} report"
                              "<extra></extra>",
            ))
    years = df["year"].unique().to_list()
    colored = [r for r in rows if colors[r] != OTHER and r in by_row]
    if len(colored) <= 4:
        end_labels(fig, [(shape.names[r], by_row[r]["year"][-1], by_row[r]["value"][-1], colors[r]) for r in colored])
    fig.update_layout(hovermode="x unified" if len(rows) <= COLORED and not editions else "closest",
                      xaxis=dict(dtick=2 if max(years) - min(years) > 12 else 1, showgrid=False, range=[min(years) - 0.5, max(years) + 0.5]),
                      yaxis=dict(gridcolor=GRID, ticksuffix=suffix, tickprefix=prefix, separatethousands=True,
                                 title=dict(text=shape.axis_title(m), font=dict(color=INK_MUTED, size=12), standoff=8)))
    fit_axes(fig, "y", pad=0.06)
    _legend(fig, len(colored) > 4 or n_grey > 0)
    return fig, 480


def _latest(shape: Shape, measures: list[str], rows: list[str]) -> tuple[dict[tuple[str, str], float], dict[str, int]]:
    """Each measure's values in its latest year: {(row, measure): value} and {measure: year}."""
    out, years = {}, {}
    for m in measures:
        df = shape.frame(m, rows)
        if df.is_empty():
            continue
        years[m] = int(df["year"].max())
        for r, v in df.filter(pl.col("year") == years[m]).select("row", "value").iter_rows():
            out[(r, m)] = v
    return out, years


def _comparable(shape: Shape, chart: Chart) -> list[str]:
    from models.table_shape import is_total
    parts = [m for m in shape.measures if not is_total(m)] or list(shape.measures)
    return [m for m in parts if shape.unit(m) == shape.unit(chart.measure)][:12]


def _measures(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """Every comparable measure side by side for each row (each measure's latest year)."""
    measures = _comparable(shape, chart)
    rows = shape.chart_rows(chart.measure, chart.group)
    names = [shape.names[r] for r in rows]
    values, years = _latest(shape, measures, rows)
    unit = shape.unit(chart.measure)
    suffix, prefix = _suffix(unit)
    horizontal = _horizontal(names) or len(measures) > 4
    fig = go.Figure()
    for i, m in enumerate(measures):
        xs = [values.get((r, m)) for r in rows]
        label = f"{short_label(m, 30)} ({years.get(m, '')})"
        bar = dict(name=label, marker=dict(color=SERIES[i % len(SERIES)], line=dict(width=0)),
                   hovertemplate=f"<b>%{{{'y' if horizontal else 'x'}}}</b><br>{m}, {years.get(m, '')}: {prefix}%{{{'x' if horizontal else 'y'}:,}}{suffix}<extra></extra>")
        fig.add_trace(go.Bar(x=xs, y=names, orientation="h", **bar) if horizontal else go.Bar(x=names, y=xs, **bar))
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.04, hovermode="closest")
    _bar_axes(fig, horizontal, names, unit, "Percent" if unit == "%" else "Value")
    _legend(fig, True, "Column")
    height = _category_height(len(rows), len(measures) * 7 + 14) if horizontal else 460
    return fig, height


def _split(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """Each row's measures stacked to 100% (latest year): how each row divides across the columns."""
    measures = _comparable(shape, chart)
    rows = shape.chart_rows(chart.measure, chart.group)
    names = [shape.names[r] for r in rows]
    values, years = _latest(shape, measures, rows)
    fig = go.Figure()
    for i, m in enumerate(measures):
        xs = [values.get((r, m)) for r in rows]
        fig.add_trace(go.Bar(
            x=xs, y=names, orientation="h", name=short_label(m, 30), marker=dict(color=SERIES[i % len(SERIES)], line=dict(color=SURFACE, width=1)),
            text=[f"{v:.0f}%" if v is not None and v >= 6 else "" for v in xs], textposition="inside", insidetextanchor="middle",
            textfont=dict(color="#ffffff", size=11), hovertemplate=f"<b>%{{y}}</b><br>{m}: %{{x:.1f}}%<extra></extra>",
        ))
    fig.update_layout(barmode="stack", bargap=0.3, hovermode="closest",
                      yaxis=dict(type="category", categoryorder="array", categoryarray=names, autorange="reversed", automargin=True, ticks=""),
                      xaxis=dict(range=[0, 100.5], ticksuffix="%", gridcolor=GRID, side="top", autorange=False))
    _label_margin(fig, names)
    _legend(fig, True)
    return fig, _category_height(len(rows), 30)


def _shares(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """Each year's rows stacked to 100%: how the whole divides, and how that changed."""
    m = chart.measure
    rows = shape.chart_rows(m, chart.group)
    df = shape.frame(m, rows)
    values = _lookup(df)
    years = sorted(df["year"].unique().to_list())
    colors = _row_colors(shape, rows, m)
    shown = [r for r in rows if colors[r] != OTHER]
    rest = [r for r in rows if colors[r] == OTHER]
    horizontal = len(years) <= 8
    cats = [str(y) for y in years]
    fig = go.Figure()

    def add(name: str, vals: list[Optional[float]], color: str) -> None:
        """One row's segment in every year's bar (labelled inside when it's wide enough to read)."""
        text = [f"{v:.0f}%" if v is not None and v >= 7 else "" for v in vals]
        common = dict(name=short_label(name, 30), marker=dict(color=color, line=dict(color=SURFACE, width=1)), text=text,
                      textposition="inside", insidetextanchor="middle", textfont=dict(color="#ffffff", size=11))
        if horizontal:
            fig.add_trace(go.Bar(x=vals, y=cats, orientation="h", hovertemplate=f"<b>{name}</b><br>%{{y}}: %{{x:.1f}}%<extra></extra>", **common))
        else:
            fig.add_trace(go.Bar(x=cats, y=vals, hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.1f}}%<extra></extra>", **common))

    for r in shown:
        add(shape.names[r], [values.get((r, y)) for y in years], colors[r])
    if rest:
        add(f"Other rows ({len(rest)})", [sum(values.get((r, y)) or 0 for r in rest) for y in years], OTHER)
    pct = dict(range=[0, 100.5], ticksuffix="%", gridcolor=GRID, autorange=False)
    cat = dict(type="category", categoryorder="array", categoryarray=cats, ticks="")
    fig.update_layout(barmode="stack", bargap=0.35, hovermode="closest",
                      **({"xaxis": {**pct, "side": "top"}, "yaxis": {**cat, "autorange": "reversed"}} if horizontal else {"yaxis": pct, "xaxis": cat}))
    _legend(fig, True)
    return fig, (_category_height(len(years), 46, low=300) if horizontal else 460)


def _change(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """First year against the latest for every row: a line from the earlier value to the later one."""
    m = chart.measure
    rows = shape.chart_rows(m, chart.group)
    df = shape.frame(m, rows)
    years = sorted(df["year"].unique().to_list())
    y0, y1 = years[0], years[-1]
    values = _lookup(df)
    rows = [r for r in rows if (r, y0) in values and (r, y1) in values]
    names = [shape.names[r] for r in rows]
    unit = shape.unit(m)
    suffix, prefix = _suffix(unit)
    a, b = [values[(r, y0)] for r in rows], [values[(r, y1)] for r in rows]
    xs, ys = [], []
    for name, v0, v1 in zip(names, a, b):
        xs += [v0, v1, None]
        ys += [name, name, None]
    fig = go.Figure([
        go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=BASELINE, width=3), hoverinfo="skip", showlegend=False),
        go.Scatter(x=a, y=names, mode="markers", name=str(y0), marker=dict(size=11, color=SURFACE, line=dict(color=SERIES[0], width=2.2)),
                   hovertemplate=f"<b>%{{y}}</b><br>{y0}: {prefix}%{{x:,}}{suffix}<extra></extra>"),
        go.Scatter(x=b, y=names, mode="markers", name=str(y1), marker=dict(size=12, color=SERIES[0], line=dict(color=SURFACE, width=1.5)),
                   customdata=[_delta(v0, v1, unit) for v0, v1 in zip(a, b)],
                   hovertemplate=f"<b>%{{y}}</b><br>{y1}: {prefix}%{{x:,}}{suffix}<br>%{{customdata}} since {y0}<extra></extra>"),
    ])
    fig.update_layout(hovermode="closest",
                      yaxis=dict(type="category", categoryorder="array", categoryarray=names, autorange="reversed", automargin=True,
                                 showgrid=True, gridcolor=alpha(GRID, 0.5), ticks=""),
                      xaxis=dict(gridcolor=GRID, ticksuffix=suffix, tickprefix=prefix, separatethousands=True, side="top"))
    _label_margin(fig, names)
    fit_axes(fig, "x", pad=0.06)
    _legend(fig, True, "Year")
    return fig, _category_height(len(rows), 26)


def _delta(v0: float, v1: float, unit: str) -> str:
    if unit == "%":
        d = v1 - v0
        return f"{'▲' if d > 0 else '▼' if d < 0 else '■'} {abs(d):.1f} pts"
    if not v0:
        return "new"
    pct = 100 * (v1 - v0) / abs(v0)
    return f"{'▲' if pct > 0 else '▼' if pct < 0 else '■'} {abs(pct):.0f}%"


def _heatmap(shape: Shape, chart: Chart, **_kw) -> tuple[go.Figure, int]:
    """Every value at once: rows down the side, columns (measure × year, or the years) across, shaded within each column."""
    rows = shape.chart_rows(chart.measure, chart.group)
    names = [shape.names[r] for r in rows]
    years_mode = len(shape.reports) > 1
    if years_mode:
        cols = [(chart.measure, y) for y in shape.years(chart.measure)]
    else:
        cols = [(m, y) for m in _comparable(shape, chart) + [m for m in shape.measures if m not in _comparable(shape, chart)] for y in shape.years(m)]
        cols = cols[:30]
    values = {(r, m, y): v for r, m, y, v in shape.data.filter(pl.col("row").is_in(rows)).select("row", "measure", "year", "value").iter_rows()}
    labels = [str(y) if years_mode else f"{short_label(m, 20)}<br>{y}" for m, y in cols]
    z, text = [], []
    col_max = {c: max((abs(values[(r, *c)]) for r in rows if (r, *c) in values), default=0) or 1 for c in cols}
    for r in rows:
        z.append([values[(r, *c)] / col_max[c] if (r, *c) in values else None for c in cols])
        text.append([fmt(values.get((r, *c)), shape.unit(c[0])) for c in cols])
    fig = go.Figure(go.Heatmap(
        z=z, x=labels, y=names, text=text, texttemplate="%{text}", textfont=dict(size=11), xgap=2, ygap=2, showscale=False,
        colorscale=[[0, "#f6f3ec"], [0.5, "#a9bde0"], [1, "#1d3f7a"]], zmin=0, zmax=1, hoverongaps=False,
        hovertemplate="<b>%{y}</b><br>%{x}: %{text}<extra></extra>",
    ))
    fig.update_layout(hovermode="closest", showlegend=False, xaxis=dict(side="top", type="category", tickangle=0, showgrid=False, tickfont=dict(size=11)),
                      yaxis=dict(type="category", autorange="reversed", showgrid=False, ticks=""))
    _label_margin(fig, names)
    fig.update_layout(margin=dict(t=56 if years_mode else 70))  # room for the column headings along the top
    return fig, _category_height(len(rows), 26, base=150)


def _forecast(shape: Shape, chart: Chart, *, start_year: Optional[int] = None, cache: dict, **_kw) -> tuple[go.Figure, int]:
    """The next HORIZON years of every row with enough history (up to COLORED of them, the largest first)."""
    m = chart.measure
    key = ("forecast", m, chart.group)
    if key not in cache:
        rows = forecastable_rows(shape, m, chart.group)
        parts = [r for r in rows if r not in shape.totals()]
        rows = parts if len(parts) >= 2 else rows
        df = shape.frame(m, rows).sort("year")
        by_row = {k[0]: part for k, part in df.partition_by("row", as_dict=True).items()}
        if len(rows) > COLORED:
            latest = {r: by_row[r]["value"][-1] for r in rows if r in by_row}
            top = set(sorted(latest, key=lambda r: -latest[r])[:COLORED])
            rows = [r for r in rows if r in top]
        unit = shape.unit(m)
        results = {}
        for r in rows:
            values = by_row[r]["value"].to_list()
            results[r] = fc.forecast(by_row[r]["year"].to_list(), values, horizon=HORIZON, bounds=fc.classify_bounds(values, unit),
                                     start_year=start_year)
        cache[key] = results
    results = cache[key]
    if not results:
        return empty_figure("None of these rows has enough years of history to forecast."), 300
    fig = forecast_figure(results, {r: shape.names[r] for r in results}, None, shape.axis_title(m), shape.unit(m), legend_title="")
    _legend(fig, len(results) > 4)
    return fig, 480


def _mini(fig: go.Figure) -> go.Figure:
    """A card's preview: the same graph without text, legend, titles or tick labels."""
    for trace in fig.data:
        if trace.type in ("bar", "scatter") and getattr(trace, "text", None) is not None:
            trace.text = None
        if trace.type == "heatmap":
            trace.texttemplate = None
        if trace.type == "scatter" and trace.mode == "lines+markers":
            trace.mode = "lines"  # markers this small read as a dotted line
        elif trace.type == "scatter" and trace.marker is not None and trace.marker.size and not isinstance(trace.marker.size, (list, tuple)):
            trace.marker.size = max(4, trace.marker.size * 0.6)
    bare = dict(showticklabels=False, title=dict(text=""), ticks="", automargin=False)
    fig.layout.annotations = ()
    fig.update_layout(showlegend=False, margin=dict(l=4, r=4, t=4, b=4), hovermode=False, xaxis=bare, yaxis=bare)
    return fig


# --- the tab ---------------------------------------------------------------------------------------------------------

def how_step(what: str) -> tuple[str, list]:
    """The Graphs tab's step for a page's how-it-works guide; `what` says what the graphs are drawn from on that page."""
    return ("The Graphs tab", [
        f"Shows {what} as a set of graphs, so you can see every column and row at once instead of one column at a time.",
        ["The big graph at the top is the most useful view of the table. Its title says what it shows, and the line under it "
         "names the printed table the numbers came from, with a link to open the report at that page.",
         "The cards below are the other ways of looking at the same table: bars for every row and year, lines over time, every "
         "column side by side, shares of a whole, the change since the first year, a heat map of the whole table, one graph per "
         "row group, and (on Trends with Forecast ticked) forecasts. Only the graphs that make sense for the table are shown.",
         "Under each card's small graph, a key names its lines or bars in their colours (three at most, then \"+N more\"), as on "
         "the Topics cards.",
         "Click a card (or press Enter on it) to move its graph up to the big view; the graph that was there drops into the "
         "card's place. Picking another table starts again from its own most useful graph.",
         "Long tables get taller graphs instead of squeezing their rows, and when a table has more than eight rows only the "
         "largest are coloured; the others are drawn in grey and named when you hover over them.",
         "Save to My files keeps a copy of the big graph as it's drawn."],
    ])

def _id(prefix: str, name: str) -> str:
    return f"{prefix}-tg-{name}"


def gallery(prefix: str, controls: Any = None, show: Any = None, lead_actions: Any = None) -> html.Div:
    """The gallery's layout: optional controls, the big graph with its title and source, notes, and the card slots.
    `show` (from the address, untrusted) names a kind of graph to bring up top on first load; unknown kinds are ignored.
    `lead_actions` sit beside Save while the page's lead chart is the big graph (they apply only to it)."""
    hero = html.Section(
        [
            html.Div(
                [
                    html.Div([html.Span("Featured graph", className="tg-eyebrow"), html.H2(id=_id(prefix, "title"), className="panel-title"),
                              html.P(id=_id(prefix, "blurb"), className="panel-subtitle")], className="panel-head-text"),
                    html.Div([html.Div(lead_actions, id=_id(prefix, "lead-actions"), hidden=True), save_button(_id(prefix, "chart"))],
                             className="panel-actions panel-actions-row"),
                ],
                className="panel-head",
            ),
            dcc.Loading(dcc.Graph(id=_id(prefix, "hero"), config=CONFIG, style={"height": "460px"}, className="graph"),
                        type="circle", color=SERIES[0], parent_className="graph-loading"),
            html.Div(id=_id(prefix, "source")),
        ],
        className="card panel tg-hero",
    )
    slots = [html.Div(id=_id(prefix, f"card-{i}"), n_clicks=0, hidden=True, role="button", tabIndex="0", className="card topic-card tg-card")
             for i in range(N_SLOTS)]
    return html.Div(
        [
            dcc.Store(id=_id(prefix, "order"), storage_type="memory"),
            dcc.Store(id=_id(prefix, "show"), data=show if show in KIND_LABELS else None),
            controls,
            hero,
            html.Div(id=_id(prefix, "note")),
            html.Div([html.H2("More graphs of this table", className="topic-title"),
                      html.P("Click any graph to move it up to the big view; the graph that was there takes its place here.",
                             className="topic-blurb")], className="topic-head tg-more", id=_id(prefix, "more")),
            html.Div(slots, className="topic-grid tg-grid"),
        ],
        className="stack tg",
    )


def register(app, repo, prefix: str, inputs: list[Input], load: Callable[..., Loaded], *, page: str,
             name: Callable[..., str]) -> None:
    """Draw the gallery from `load(*input values, filter_state)`; a card click swaps that card with the big graph.

    `inputs` are the page's own choices (its table picker, and any controls of the tab); `name(*input values)` names a
    chart saved to My files.
    """
    register_save_chart(app, _id(prefix, "chart"), _id(prefix, "hero"), [State(i.component_id, i.component_property) for i in inputs],
                        lambda *values: name(*values), page=page)
    cards = [_id(prefix, f"card-{i}") for i in range(N_SLOTS)]

    @app.callback(
        Output(_id(prefix, "hero"), "figure"), Output(_id(prefix, "hero"), "style"), Output(_id(prefix, "title"), "children"),
        Output(_id(prefix, "blurb"), "children"), Output(_id(prefix, "source"), "children"), Output(_id(prefix, "note"), "children"),
        Output(_id(prefix, "order"), "data"), Output(_id(prefix, "more"), "hidden"), Output(_id(prefix, "show"), "data"),
        Output(_id(prefix, "lead-actions"), "hidden"),
        *[Output(c, "children") for c in cards], *[Output(c, "hidden") for c in cards],
        *inputs, *[Input(c, "n_clicks") for c in cards], *STATE_INPUTS,
        State(_id(prefix, "order"), "data"),
        State(_id(prefix, "show"), "data"),
    )
    def show_graphs(*args):
        """The page's choices change -> the table's graphs, the lead chart (or the most useful graph) big; a card clicked ->
        it swaps with the big graph."""
        values = args[:len(inputs)]
        filter_state, order, wanted = args[len(inputs) + N_SLOTS], args[-2], args[-1]
        loaded = load(*values, filter_state)
        lead = loaded.lead
        plan = recommend(loaded.shape, loaded.mode) if loaded.shape is not None and not loaded.shape.empty else None
        keys = ([LEAD] if lead is not None else []) + [c.key for c in (plan.charts if plan else [])]
        if not keys:
            message = loaded.empty if loaded.shape is None or loaded.shape.empty else "This table has no values that can be drawn."
            notes = callout(" ".join(plan.notes), tone="warn") if plan and plan.notes else None
            return (empty_figure(message), {"height": "320px"}, "No graphs yet", message, None, notes, [], True, no_update, True,
                    *[None] * N_SLOTS, *[True] * N_SLOTS)
        order = order if isinstance(order, list) and all(isinstance(k, str) for k in order) and sorted(order) == sorted(keys) else keys
        trigger = ctx.triggered_id
        clicked = isinstance(trigger, str) and trigger in cards
        if lead is not None and not clicked:  # the page's choices changed: show the chart of those choices
            order = [LEAD] + [k for k in order if k != LEAD]
        shown = no_update
        if plan and wanted in KIND_LABELS and not clicked:  # ?show= from an assistant button, once
            pick = next((c.key for c in plan.charts if c.kind == wanted), None)
            if pick is not None:
                order = [pick] + [k for k in order if k != pick]
                shown = None
        if isinstance(trigger, str) and trigger in cards:
            slot = cards.index(trigger) + 1
            if slot < len(order):
                order = list(order)
                order[0], order[slot] = order[slot], order[0]
        cache: dict = {}
        common = dict(editions=loaded.editions, start_year=loaded.start_year, cache=cache)
        available = source_library().available()
        notes = [callout(" ".join(plan.notes), tone="warn")] if plan and plan.notes else []
        if order[0] == LEAD:
            fig, height, title, blurb = lead.figure, lead.height, lead.title, lead.blurb
            source = source_line(lead.sources, available, lead.sources_where)
            notes = ([lead.note] if lead.note is not None else []) + notes
        else:
            hero = plan.get(order[0])
            fig, height = figure(loaded.shape, hero, **common)
            title, blurb = hero.title, _hero_blurb(hero)
            source = source_line(drawn_sources(repo, _drawn(loaded.shape, hero, loaded.editions)), available)
        children, hidden = [], []
        for i in range(N_SLOTS):
            key = order[i + 1] if i + 1 < len(order) else None
            if key == LEAD:
                children.append(_lead_card(lead))
            elif key is not None and plan and plan.get(key) is not None:
                chart = plan.get(key)
                children.append(_card(chart, figure(loaded.shape, chart, mini=True, **common)[0]))
            else:
                children.append(None)
            hidden.append(children[-1] is None)
        return (fig, {"height": f"{height}px"}, title, blurb, source, html.Div(notes) if notes else None,
                order, len(order) < 2, shown, order[0] != LEAD, *children, *hidden)


def _card(chart: Chart, mini: go.Figure) -> list:
    """A card's contents: kind, title, one-line description, preview with its key, and the call to action."""
    return [
        html.Span(KIND_LABELS.get(chart.kind, chart.kind), className="tg-kind"),
        html.Div(chart.title, className="topic-card-title"),
        html.P(chart.blurb, className="topic-card-question"),
        dcc.Graph(figure=mini, config=MINI_CONFIG, style={"height": f"{MINI_HEIGHT}px"}, className="tg-mini"),
        key(mini),
        html.Span("Show this graph up top ↑", className="topic-card-cta", **{"aria-hidden": "true"}),
    ]


def key(fig: go.Figure, limit: int = KEY_ENTRIES) -> Optional[html.Div]:
    """The key under a card's preview, styled like the Topics cards' (a coloured swatch and a name per series), read from
    the traces the preview actually draws so the colours always match. Traces that share a legend group (a row's history,
    forecast and range; a row's printings in several reports) are one entry; grey "Other rows (n)" and anything past `limit`
    become "+N more". Dashed lines add "dashed = forecast"; a heat map, which has no series, gets a note on its shading."""
    if any(t.type == "heatmap" for t in fig.data):
        return html.Div(html.Span("Darker = larger within its column", className="topic-key topic-key-more"), className="topic-keys tg-keys")
    entries: dict[str, tuple[str, str, str]] = {}   # group -> (name, colour, swatch shape)
    others, dashed = 0, False
    for trace in fig.data:
        if trace.type not in ("scatter", "bar") or not trace.name or getattr(trace, "fill", None) == "toself":
            continue
        line = getattr(trace, "line", None)
        dashed = dashed or bool(line is not None and line.dash == "dash")
        group = trace.legendgroup or trace.name
        if group == "other" or str(trace.name).startswith("Other rows"):
            count = re.search(r"\((\d+)\)", str(trace.name))
            others = max(others, int(count.group(1)) if count else 1)
            continue
        if group in entries or trace.showlegend is False:  # a row's forecast, range or earlier printings: its history names it
            continue
        color, shape = _swatch(trace)
        name = str(trace.name).split(" · ")[0] if trace.legendgroup else str(trace.name)  # "Row · FY2023" printings -> "Row"
        entries[group] = (name.removesuffix(" (forecast)"), color, shape)
    if not entries and not others:
        return None
    shown = list(entries.values())[:limit]
    more = len(entries) - len(shown) + others
    spans = [html.Span([html.I(className=f"tg-swatch-{shape}", style={"borderColor": color} if shape == "ring" else {"background": color}),
                        name], className="topic-key") for name, color, shape in shown]
    if more:
        spans.append(html.Span(f"+{more} more", className="topic-key topic-key-more"))
    if dashed:
        spans.append(html.Span("dashed = forecast", className="topic-key topic-key-more"))
    return html.Div(spans, className="topic-keys tg-keys")


def _swatch(trace) -> tuple[str, str]:
    """A trace's colour for its key swatch, and the swatch's shape, matching the mark it draws: "line", "bar", "dot", or
    "ring" for an open marker (the first year of a Change graph)."""
    line, marker = getattr(trace, "line", None), getattr(trace, "marker", None)
    if trace.type == "scatter" and "lines" in (trace.mode or "lines") and line is not None and isinstance(line.color, str):
        return line.color, "line"
    fill = marker.color if marker is not None and isinstance(marker.color, str) else None
    edge = marker.line.color if marker is not None and marker.line is not None and isinstance(marker.line.color, str) else None
    if trace.type == "scatter" and (fill is None or fill == SURFACE or "open" in str(getattr(marker, "symbol", "") or "")) and edge:
        return edge, "ring"
    return fill or edge or OTHER, "bar" if trace.type == "bar" else "dot"


def _lead_card(lead: Lead) -> list:
    """The lead chart's card, while another graph is up top."""
    mini = _mini(go.Figure(lead.figure))
    return [
        html.Span(lead.label, className="tg-kind"),
        html.Div(lead.title, className="topic-card-title"),
        html.P(lead.blurb.split(". ")[0].rstrip(".") + ".", className="topic-card-question"),
        dcc.Graph(figure=mini, config=MINI_CONFIG, style={"height": f"{MINI_HEIGHT}px"}, className="tg-mini"),
        key(mini),
        html.Span("Show this graph up top ↑", className="topic-card-cta", **{"aria-hidden": "true"}),
    ]


def _hero_blurb(chart: Chart) -> str:
    extra = {"heatmap": " Darker cells are larger within their column; hover for the exact value.",
             "forecast": f" Dashed lines continue each row's past pattern for {HORIZON} years; the shaded band is the 80% likely range.",
             "lines": " Hover over a line for its values; click a name in the key to hide or show it."}
    return chart.blurb + extra.get(chart.kind, "")


def _drawn(shape: Shape, chart: Chart, editions: bool) -> pl.DataFrame:
    """The cells behind a graph (for its source line): its measure (or comparable measures) and rows."""
    rows = shape.chart_rows(chart.measure, chart.group) if chart.measure else None
    df = shape.cells if editions and chart.kind == "lines" else shape.data
    if chart.kind in ("measures", "split", "heatmap"):
        return df.filter(pl.col("row").is_in(rows)) if rows else df
    return df.filter((pl.col("measure") == chart.measure) & pl.col("row").is_in(rows)) if rows else df
