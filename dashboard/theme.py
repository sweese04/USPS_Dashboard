"""Chart theme: one palette and one Plotly template shared by every page.

The dashboard is a historic post office lobby: charts sit on white marble
panels. Series colors are postal-first (postal blue, letterbox red, verdigris,
brass, then four more), checked against the marble surface below with the
dataviz validator: all checks pass on the adjacent pairs (lightness band,
chroma, CVD separation >= 9.9, normal-vision floor >= 16.1, every slot >= 3:1
contrast), and the first three also pass all-pairs. Keep the order: it is what
keeps neighbouring series distinguishable for color-blind readers.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

import plotly.graph_objects as go
import plotly.io as pio

# Categorical order. Assigned in fixed order, never cycled.
SERIES = ["#2a5db0", "#c8432f", "#1b9b7d", "#b07800", "#d0607f", "#4e8a00", "#7a5ccc", "#e05a4e"]
OTHER = "#8c8a84"

# Status colors: reserved for up/down/no-data, always shown with an arrow or label too.
GOOD = "#0ca30c"
CRITICAL = "#d03b3b"
NEUTRAL = "#c9c4b8"

# Surfaces and ink (mirror the CSS custom properties in assets/styles.css).
SURFACE = "#f7f6f3"
INK = "#1d2433"
INK_SECONDARY = "#4a5263"
INK_MUTED = "#626a79"
GRID = "#e4e1da"
BASELINE = "#b9b3a6"

FONT = '"Libre Franklin", "Franklin Gothic Medium", "Segoe UI", system-ui, sans-serif'
TRANSITION = dict(duration=180, easing="cubic-in-out")  # short: updates should feel immediate


def color_map(entities: Iterable[str]) -> dict[str, str]:
    """Stable entity -> color mapping. Sorting means filters never repaint survivors."""
    ordered = sorted(set(entities))
    return {name: SERIES[i] if i < len(SERIES) else OTHER for i, name in enumerate(ordered)}


pio.templates["challengex"] = go.layout.Template(
    layout=go.Layout(
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES,
        margin=dict(l=8, r=8, t=8, b=8),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="#ffffff",
            bordercolor="#cfc8b8",
            font=dict(family=FONT, color=INK, size=13),
            align="left",
        ),
        legend=dict(
            orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text="",
            font=dict(color=INK_SECONDARY, size=13), itemsizing="constant",
        ),
        xaxis=dict(
            showgrid=False, linecolor=BASELINE, ticks="", tickfont=dict(color=INK_MUTED, size=12),
            title_text="", zeroline=False, showspikes=True, spikecolor=BASELINE, spikethickness=1, spikedash="dot",
        ),
        yaxis=dict(gridcolor=GRID, zeroline=False, linecolor=BASELINE, tickfont=dict(color=INK_MUTED, size=12), title_text=""),
        bargap=0.3,
        transition=TRANSITION,
    )
)
# Merged once here: a "plotly_white+challengex" default is re-merged and re-validated on
# every go.Figure() (~12 ms each); a single pre-merged template costs ~0.2 ms.
pio.templates["challengex_marble"] = pio.templates.merge_templates("plotly_white", "challengex")
pio.templates.default = "challengex_marble"


def value_axis_title(units: Optional[str], unit: Optional[str] = None) -> str:
    """Y-axis title from a table's units line ('Pieces per Household per Year')."""
    if units:
        text = units.strip().strip("()")
        return text[:1].upper() + text[1:]
    return {"%": "Percent", "$": "Dollars"}.get(unit or "", "Value")


def label_axes(
    fig: go.Figure,
    *,
    x_title: str = "Year",
    y_title: str = "Value",
    legend_title: Optional[str] = None,
    suffix: str = "",
    prefix: str = "",
) -> go.Figure:
    """Axis titles, tick units and a legend title, the same way on every chart."""
    title_font = dict(color=INK_SECONDARY, size=13, family=FONT)
    fig.update_layout(
        xaxis=dict(title=dict(text=x_title, font=title_font, standoff=12)),
        yaxis=dict(
            title=dict(text=y_title, font=title_font, standoff=10),
            ticksuffix=suffix,
            tickprefix=prefix,
            separatethousands=True,
        ),
        legend=dict(title=dict(text=f"{legend_title}  " if legend_title else "", font=dict(color=INK, size=13))),
        transition=TRANSITION,
    )
    fig.update_layout(margin=dict(l=8, t=8, b=8))
    if not fig.layout.margin.r:
        fig.update_layout(margin=dict(r=8))
    return fig


DIRECT_LABEL_LIMIT = 4  # series counts at or below this also get end-of-line labels


def end_labels(fig: go.Figure, points: list[tuple[str, float, float, str]]) -> go.Figure:
    """Label each line at its last point (name, x, y, color) so identity isn't color-alone.

    The text stays in ink; a small colored dot beside it carries the identity.
    """
    for name, x, y, color in points:
        fig.add_annotation(
            x=x, y=y, text=f"<span style='color:{color}'>●</span> {short_label(name, 24)}",
            showarrow=False, xanchor="left", xshift=10, font=dict(color=INK, size=12, family=FONT),
        )
    if points:
        fig.update_layout(margin=dict(r=170))
    return fig


def fit_axes(fig: go.Figure, axes: str = "xy", *, pad: float = 0.06, include_zero: bool = False) -> go.Figure:
    """Set each numeric axis's range from the data actually drawn, instead of leaving it to autorange.

    The charts animate between updates (TRANSITION), and Plotly doesn't reliably
    recompute autoranged axes during an animated update, so a chart could keep the
    previous figure's span (e.g. 0-250% for shares that never pass 50%) until
    "Autoscale" was clicked. Categorical axes are left alone.
    """
    for axis in axes:
        values = [
            float(v) for trace in fig.data for v in (getattr(trace, axis, None) or ())
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        ]
        if not values:
            continue
        lo, hi = min(values), max(values)
        if include_zero:
            lo, hi = min(lo, 0.0), max(hi, 0.0)
        span = (hi - lo) or abs(hi) or 1.0
        lower, upper = lo - pad * span, hi + pad * span
        if lo >= 0 > lower:
            lower = -0.03 * span  # never-negative data: stop just below zero so markers at 0 aren't cut
        fig.update_layout({f"{axis}axis": dict(range=[lower, upper], autorange=False)})
    return fig


# Chart types a reader can switch a time-series chart to: (key, label, icon).
CHART_TYPES = (("line", "Line", "⟋"), ("bar", "Bar", "▮"), ("scatter", "Dots", "⁘"), ("area", "Area", "◢"), ("step", "Step", "⌐"))


def restyle(fig: go.Figure, kind: Optional[str]) -> go.Figure:
    """Redraw a finished line chart as another chart type.

    Works on the charts built with `go.Scatter` lines: history lines, forecast lines
    (dashed, starting at the last reported year) and likely-range bands (filled
    shapes). Bars drop the bands and draw forecasts as lighter hatched bars without
    repeating the last reported year; areas fill each line down to zero. Annotations,
    shading and axis titles are kept.
    """
    if not kind or kind == "line":
        return fig
    traces = []
    for trace in fig.data:
        if trace.type != "scatter":
            traces.append(trace)
            continue
        band = trace.fill == "toself"
        forecast = trace.line.dash == "dash"
        color = trace.line.color
        if kind == "bar":
            if band:
                continue
            start = 1 if forecast else 0  # a forecast line starts at the last reported year; that bar is already drawn
            traces.append(go.Bar(
                x=list(trace.x)[start:], y=list(trace.y)[start:], name=trace.name, legendgroup=trace.legendgroup,
                offsetgroup=trace.legendgroup or trace.name,  # forecast bars share their line's slot instead of adding one
                showlegend=trace.showlegend, customdata=list(trace.customdata)[start:] if trace.customdata is not None else None,
                hovertemplate=trace.hovertemplate,
                marker=dict(color=color, opacity=0.55 if forecast else 0.92, line=dict(width=0),
                            pattern=dict(shape="/" if forecast else "", fgcolor="rgba(255,255,255,0.45)")),
            ))
            continue
        trace = go.Scatter(trace)
        if kind == "scatter" and not band:
            trace.update(mode="markers", marker=dict(size=10 if not forecast else 9, line=dict(width=1.5)))
        elif kind == "step" and not band:
            trace.update(line=dict(shape="hv"))
        elif kind == "area" and not band and color:
            trace.update(fill="tozeroy", fillcolor=alpha(color, 0.06 if forecast else 0.14))
        traces.append(trace)
    out = go.Figure(data=traces, layout=fig.layout)
    if kind in ("bar", "area"):
        fit_axes(out, "y", pad=0.04, include_zero=True)  # bars and areas are read from zero
    if kind == "bar":
        xs = [float(x) for t in out.data if t.type == "bar" for x in t.x if isinstance(x, (int, float))]
        if xs:
            out.update_layout(barmode="group", bargap=0.18, xaxis=dict(range=[min(xs) - 0.6, max(xs) + 0.6], autorange=False))
    return out


def short_label(text: str, limit: int = 38) -> str:
    """Legend-sized label; the full text stays in the hover."""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def alpha(hex_color: str, opacity: float) -> str:
    """'#3987e5' -> 'rgba(57,135,229,0.15)' for fills and glows."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{opacity})"


def empty_figure(message: str = "There is no data for the current filters. Try widening the year range in the sidebar.") -> go.Figure:
    """A blank figure with `message` in the middle, for "nothing to show" states (Plotly doesn't wrap text, so long messages are broken into lines)."""
    import textwrap

    fig = go.Figure()
    fig.update_layout(
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        annotations=[dict(text="<br>".join(textwrap.wrap(message, 60)) or message, showarrow=False, font=dict(color=INK_MUTED, size=15))],
        height=280,
    )
    return fig
