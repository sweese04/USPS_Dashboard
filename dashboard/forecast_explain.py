"""'How the forecast is calculated': the working behind every forecast, in plain sight.

For each line: the formula used and why, the equation with its fitted numbers,
what each number means, the reported values it was fitted to, how every formula
scored when back-tested, how the likely range was worked out, and the forecast
values. Used by the Topics indicator pages and Future Insights.
"""
from __future__ import annotations

import math
from typing import Optional

from dash import html

from models import forecast as fc

INTRO = (
    "Each line is projected with one of five simple formulas. Before a formula is trusted it is back-tested: "
    f"fitted to the line without its last few reported years (up to {fc.MAX_HOLDOUT}) and asked to predict them. "
    "Auto picks the formula with the smallest average miss; ties go to the simpler formula. "
    "The chosen formula is then refitted to every reported year to make the forecast."
)
FORMULA_GUIDE = [
    ("Linear trend", "a straight line through every reported year (least squares): the same change each year."),
    ("Compound growth", "a straight line through the logarithm of the values: the same percentage change each year."),
    ("Damped trend", "Holt's method: a smoothed level and trend, with the trend shrinking by a factor φ each year so the line levels off."),
    ("Recent average", f"the average of the last {fc.RECENT_WINDOW} reported values, held flat."),
    ("Last value", "the latest reported value, held flat (the baseline every other formula has to beat)."),
]
BOUND_NOTES = {
    fc.PERCENT: "Forecasts and ranges are kept between 0% and 100%.",
    fc.NON_NEGATIVE: "The line was never negative, so forecasts and ranges stop at zero.",
}


def explain(results: dict[str, fc.ForecastResult], *, percent: bool = False, open_first: bool = True) -> html.Div:
    """The full panel body: a short method note, then one collapsible section per line."""
    sections = [series_section(name, r, percent=percent, open_=open_first and i == 0) for i, (name, r) in enumerate(results.items())]
    return html.Div(
        [
            html.P(INTRO, className="guide-text"),
            html.Details(
                [html.Summary("The five formulas", className="fx-summary-small"),
                 html.Dl([item for name, what in FORMULA_GUIDE for item in (html.Dt(name), html.Dd(what))], className="guide-categories")],
                className="fx-guide",
            ),
            *sections,
        ],
        className="fx-explain",
    )


def series_section(name: str, r: fc.ForecastResult, *, percent: bool = False, open_: bool = False, extra=None) -> html.Details:
    """One line's working, collapsible. `extra` is shown first (e.g. how a tracker's change was worked out)."""
    unit = "%" if percent else ""
    summary = [html.Span(name, className="fx-name")]
    if r.ok:
        summary.append(html.Span(r.label.replace(" (auto)", ""), className="fx-badge"))
        if r.auto:
            summary.append(html.Span("picked automatically", className="fx-badge fx-badge-soft"))
    else:
        summary.append(html.Span("no forecast", className="fx-badge fx-badge-soft"))

    body = list(extra or [])
    if not r.ok:
        body.append(html.P(r.note or "Not enough reported years to forecast this line.", className="guide-text"))
        body.append(_history(r, unit))
        return html.Details([html.Summary(summary, className="fx-summary"), html.Div(body, className="fx-body")], open=open_, className="fx-series")

    body += [
        html.H4("Equation", className="fx-heading"),
        html.Code(r.equation, className="fx-equation"),
        html.Dl(
            [item for label, value, meaning in r.params for item in (
                html.Dt(label),
                html.Dd([html.Strong(fc.num(value) + ("%" if label.startswith("Growth") else "")), f": {meaning}"]),
            )],
            className="fx-params",
        ),
        _history(r, unit),
        *_backtest(r),
        *_band(r, unit),
        html.H4("Forecast", className="fx-heading"),
        html.P(" · ".join(f"{y}: {fc.num(v)}{unit}" for y, v in zip(r.years, r.values)), className="fx-values"),
    ]
    if r.note:
        body.append(html.P(r.note, className="guide-text fx-warn"))
    if r.bounds in BOUND_NOTES:
        body.append(html.P(BOUND_NOTES[r.bounds], className="guide-text"))
    return html.Details([html.Summary(summary, className="fx-summary"), html.Div(body, className="fx-body")], open=open_, className="fx-series")


def _history(r: fc.ForecastResult, unit: str) -> html.Div:
    return html.Div(
        [
            html.H4(f"Fitted to {len(r.history_years)} reported years", className="fx-heading"),
            html.P(" · ".join(f"{y}: {fc.num(v)}{unit}" for y, v in zip(r.history_years, r.history_values)), className="fx-values"),
        ]
    )


def _backtest(r: fc.ForecastResult) -> list:
    scored = [s for s in r.scores if s.mae is not None]
    if not scored:
        return []
    held = max(s.holdout_years for s in r.scores)
    rows = [
        html.Tr([
            html.Td(s.label + (" ✓" if s.key == r.key else "")),
            html.Td(fc.num(s.mae)),
            html.Td(f"{s.error_pct:.1f}%" if s.error_pct is not None else "n/a"),
        ], className="fx-used" if s.key == r.key else None)
        for s in sorted(scored, key=lambda s: s.mae)
    ]
    return [
        html.H4(f"Back-test: each formula predicting the last {held} reported year{'s' if held != 1 else ''}", className="fx-heading"),
        html.Table(
            [html.Thead(html.Tr([html.Th("Formula"), html.Th("Average miss"), html.Th("Miss vs. level")])), html.Tbody(rows)],
            className="fx-table",
        ),
    ]


def _band(r: fc.ForecastResult, unit: str) -> list:
    if r.step_error is None or not r.years:
        return []
    last = r.history_years[-1]
    examples = []
    for i in sorted({0, len(r.years) - 1}):
        ahead = r.years[i] - last
        half = fc.BAND_Z * r.step_error * math.sqrt(ahead)
        examples.append(
            f"{r.years[i]} ({ahead} year{'s' if ahead != 1 else ''} after {last}): ± {fc.num(half)} → "
            f"{fc.num(r.lower[i])}{unit} to {fc.num(r.upper[i])}{unit}"
        )
    return [
        html.H4("Likely range (80%)", className="fx-heading"),
        html.Code(f"range = forecast ± {fc.BAND_Z} × {fc.num(r.step_error)} × √(years ahead)", className="fx-equation"),
        html.P(
            f"{fc.num(r.step_error)} is the typical size of this formula's one-year-ahead miss over the line's own history; "
            f"{fc.BAND_Z} makes the range cover 80% of a normal spread, and it widens with the square root of the years ahead.",
            className="guide-text",
        ),
        html.Ul([html.Li(e) for e in examples], className="guide-list"),
    ]


def change_working(name: str, latest_year: int, latest: float, forecast_year: Optional[int], forecast: Optional[float], points: bool) -> html.Div:
    """How a category-tracker row's projected change was worked out, with its numbers."""
    if forecast is None or forecast_year is None:
        return html.P("Not enough reported years to forecast, so no change is shown.", className="guide-text")
    if points or latest == 0:
        text = f"change = {fc.num(forecast)} − {fc.num(latest)} = {fc.num(forecast - latest)} points"
    else:
        text = f"change = ({fc.num(forecast)} − {fc.num(latest)}) ÷ {fc.num(abs(latest))} × 100 = {100 * (forecast - latest) / abs(latest):+.1f}%"
    return html.Div(
        [
            html.H4(f"Projected change, {latest_year} to {forecast_year}", className="fx-heading"),
            html.Code(text, className="fx-equation"),
        ]
    )
