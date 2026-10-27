"""Chart builders shared by several pages (kept out of the page modules to avoid import cycles)."""
from __future__ import annotations

from typing import Optional

import plotly.graph_objects as go

from dashboard.theme import (
    DIRECT_LABEL_LIMIT, GRID, INK, INK_MUTED, SURFACE, alpha, color_map, empty_figure, end_labels, fit_axes, label_axes, short_label,
)
from models import forecast as fc


def forecast_figure(
    results: dict[str, fc.ForecastResult], names: dict[str, str], group: Optional[str], y_title: str, unit: str,
    *, legend_title: Optional[str] = None,
) -> go.Figure:
    """History as solid lines, forecasts dashed with their likely-range band (also used by the Topics pages)."""
    if not results:
        return empty_figure()
    colors = color_map(list(results))
    suffix, prefix = ("%" if unit == "%" else ""), ("$" if unit == "$" else "")
    fig = go.Figure()
    for series, r in results.items():
        name, color = names[series], colors[series]
        fig.add_trace(
            go.Scatter(
                x=r.history_years, y=r.history_values, name=short_label(name), legendgroup=series,
                mode="lines+markers", line=dict(color=color, width=3), marker=dict(size=9, line=dict(color=SURFACE, width=2)),
                hovertemplate=f"<b>{name}</b><br>%{{x}} reported: {prefix}%{{y:,.2f}}{suffix}<extra></extra>",
            )
        )
        if not r.ok:
            continue
        band_x = r.years + r.years[::-1]
        band_y = r.upper + r.lower[::-1]
        fig.add_trace(
            go.Scatter(
                x=band_x, y=band_y, mode="lines", fill="toself", fillcolor=alpha(color, 0.16), line=dict(width=0),
                legendgroup=series, showlegend=False, hoverinfo="skip", name=f"{name} range",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=[r.history_years[-1]] + r.years, y=[r.history_values[-1]] + r.values,
                customdata=[[None, None]] + [[lo, hi] for lo, hi in zip(r.lower, r.upper)],
                name=f"{short_label(name)} (forecast)", legendgroup=series, showlegend=False,
                mode="lines+markers", line=dict(color=color, width=2.5, dash="dash"),
                marker=dict(size=8, symbol="circle", color=SURFACE, line=dict(color=color, width=2)),
                hovertemplate=(
                    f"<b>{name}</b><br>%{{x}} forecast: {prefix}%{{y:,.2f}}{suffix}"
                    f"<br>Likely range {prefix}%{{customdata[0]:,.2f}}–%{{customdata[1]:,.2f}}{suffix}<br>{r.label}<extra></extra>"
                ),
            )
        )
    if any(r.ok for r in results.values()):
        # Shade the projected years and mark where the forecast starts.
        divider = min(r.years[0] for r in results.values() if r.ok) - 0.5
        horizon_end = max(r.years[-1] for r in results.values() if r.ok)
        fig.add_vrect(x0=divider, x1=horizon_end + 0.5, fillcolor="rgba(144,133,233,0.07)", line_width=0, layer="below")
        fig.add_vline(x=divider, line=dict(color=INK_MUTED, width=1, dash="dot"))
        fig.add_annotation(
            x=divider, y=1, yref="paper", text="<b>Forecast →</b>", showarrow=False, xanchor="left", xshift=6,
            font=dict(color=INK, size=12),
        )
    if len(results) <= DIRECT_LABEL_LIMIT:
        end_labels(fig, [
            (names[s], (r.years or r.history_years)[-1], (r.values or r.history_values)[-1], colors[s])
            for s, r in results.items() if r.history_years
        ])
    fig.update_layout(hovermode="closest", yaxis=dict(gridcolor=GRID), xaxis=dict(dtick=2))
    fit_axes(fig, pad=0.04)  # covers history, forecasts and the likely-range bands
    legend = legend_title if legend_title is not None else (group or "Row")
    return label_axes(fig, x_title="Year", y_title=y_title, legend_title=legend, suffix=suffix, prefix=prefix)
