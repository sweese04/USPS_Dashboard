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
    "Each line is projected forward with one of five simple formulas. Simple formulas were chosen on purpose: the study "
    "publishes only one value per year, so there are rarely more than twenty or so points to learn from, and complicated "
    "models fitted to so few points tend to chase noise rather than the real trend. "
    "Before a formula is trusted, it is back-tested. That means it is fitted to the line with its last few reported years "
    f"hidden (about a quarter of them, up to {fc.MAX_HOLDOUT}, so a longer history is tested on more years), and then asked to "
    "predict those hidden years, so its accuracy can be measured against values we already know. When the formula is set to "
    "Auto, the one with the smallest average miss is picked, and a tie goes to the simpler formula. The chosen formula is then "
    "fitted again to every reported year to make the forecast itself. Nothing is fixed in advance: every number in the "
    "equations below is worked out from the line's own data each time, so when new years are published, the formulas are "
    "refitted, re-tested and, if another one now does better, replaced automatically."
)
FORMULA_GUIDE = [
    ("Linear trend", "A straight line drawn through every reported year by least squares, the standard method for finding the line "
                     "that sits closest to all the points. It assumes the value changes by the same amount each year."),
    ("Compound growth", "A straight line drawn through the logarithm of the values. It assumes the value changes by the same "
                        "percentage each year, which suits things that grow or shrink in proportion to their size."),
    ("Damped trend", "Holt's method, which tracks a smoothed level and a smoothed trend. The trend shrinks by a factor φ (phi) each "
                     "year, so the forecast gradually levels off instead of rising or falling forever. How much weight recent "
                     "years get, and how quickly the trend fades, are chosen to fit each line best out of about 3,600 combinations."),
    ("Recent average", f"The average of the last {fc.RECENT_WINDOW} reported values, held flat. It suits lines that bounce around "
                       "without a clear direction."),
    ("Last value", "The most recent reported value, held flat. This is the simplest possible forecast, and it is the baseline that "
                   "every other formula has to beat to be worth using."),
]
BOUND_NOTES = {
    fc.PERCENT: "Because this line is a percentage, its forecast and likely range are kept between 0% and 100%.",
    fc.NON_NEGATIVE: "This line has never been negative, so its forecast and likely range are not allowed to go below zero.",
}


def explain(results: dict[str, fc.ForecastResult], *, percent: bool = False, open_first: bool = True) -> html.Div:
    """The full panel body: a short method note, then one collapsible section per line."""
    sections = [series_section(name, r, percent=percent, open_=open_first and i == 0) for i, (name, r) in enumerate(results.items())]
    return html.Div(
        [
            html.P(INTRO, className="guide-text"),
            html.Details(
                [html.Summary("What the five formulas do", className="fx-summary-small"),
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
        body.append(html.P(r.note or "This line doesn't have enough reported years to forecast reliably, so no forecast is drawn for it.", className="guide-text"))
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
            html.H4(f"The {len(r.history_years)} reported years the formula was fitted to", className="fx-heading"),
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
        html.H4(f"Back-test: how well each formula predicted the last {held} reported year{'s' if held != 1 else ''}", className="fx-heading"),
        html.P("The average miss is in the line's own units; \"miss vs. level\" shows the same miss as a percentage of the line's "
               "typical value, so it can be compared across lines. The formula marked ✓ is the one used.", className="guide-text"),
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
            f"{fc.num(r.step_error)} is the typical size of this formula's miss when predicting one year ahead over the line's own "
            f"history. Multiplying by {fc.BAND_Z} makes the range wide enough to cover 80% of outcomes, assuming misses follow a normal "
            "bell-shaped spread. The range widens with the square root of the years ahead, because uncertainty builds up the further "
            "out a forecast looks.",
            className="guide-text",
        ),
        html.Ul([html.Li(e) for e in examples], className="guide-list"),
    ]


def change_working(name: str, latest_year: int, latest: float, forecast_year: Optional[int], forecast: Optional[float], points: bool) -> html.Div:
    """How a category-tracker row's projected change was worked out, with its numbers."""
    if forecast is None or forecast_year is None:
        return html.P("This line doesn't have enough reported years to forecast, so no projected change is shown.", className="guide-text")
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
