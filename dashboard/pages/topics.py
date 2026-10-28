"""Topics: the streamlined view. Every curated indicator as a trend card, grouped by topic.

Each card links to that indicator's own page (`dashboard/pages/topic_detail.py`).
The numbers come from `models.indicators`, which stitches the long-running series
out of the raw tables; the analyst pages keep showing the tables as printed.
"""
from __future__ import annotations

from typing import Optional

from dash import Dash, Output, dcc, html

from dashboard import sparkline
from dashboard.components import page_header
from dashboard.state import STATE_INPUTS
from dashboard.theme import color_map
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/topics"
NAME = "Topics"
ICON = "◈"
SECTION = "Explore"
ROLE = "viewer"

SPARK_LINES = 3  # lines drawn on a card; the indicator's page shows them all


def layout(**_kwargs) -> html.Div:
    return html.Div(
        [
            page_header(NAME, "The big trends in America's household mail, at a glance. Pick any chart to explore it.", eyebrow="Explore"),
            html.Div(id="topics-sections", className="topics"),
        ],
        className="stack",
    )


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Load every indicator for the default filters at startup."""
    for indicator in ind.INDICATORS:
        ind.load(repo, indicator, filters)


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    @app.callback(Output("topics-sections", "children"), *STATE_INPUTS)
    def show_topics(filter_state, _refresh):
        filters = HdsFilters.from_state(filter_state)
        sections = []
        for topic, blurb in ind.TOPICS.items():
            cards = [_card(i, ind.load(repo, i, filters)) for i in ind.INDICATORS if i.topic == topic]
            sections.append(
                html.Section(
                    [
                        html.Div([html.H2(topic, className="topic-title"), html.P(blurb, className="topic-blurb")], className="topic-head"),
                        html.Div(cards, className="topic-grid"),
                    ],
                    className="topic-section",
                )
            )
        return sections


def _card(indicator: ind.Indicator, df) -> dcc.Link:
    names = [line.name for line in indicator.lines]
    colors = color_map(names)
    shown = [n for n in names if not df.filter(df["line"] == n).is_empty()][:SPARK_LINES]
    series = []
    for name in shown:
        part = df.filter(df["line"] == name).sort("data_year")
        series.append((name, part["data_year"].to_list(), part["value"].to_list()))

    body = [
        html.Div(indicator.title, className="topic-card-title"),
        html.P(indicator.question, className="topic-card-question"),
    ]
    if series:
        body.append(html.Img(src=sparkline.render(series, [colors[n] for n in shown], percent=indicator.percent), className="topic-spark", alt=""))
        body.append(_headline(indicator, series[0]))
        body.append(html.Div(
            [html.Span([html.I(style={"background": colors[n]}), n], className="topic-key") for n in shown]
            + ([html.Span(f"+{len(names) - len(shown)} more", className="topic-key topic-key-more")] if len(names) > len(shown) else []),
            className="topic-keys",
        ))
    else:
        body.append(html.Div("No data for the current filters", className="topic-empty"))
    body.append(html.Span("Explore →", className="topic-card-cta", **{"aria-hidden": "true"}))
    return dcc.Link(body, href=f"/topics/{indicator.id}", className="card topic-card")


def _headline(indicator: ind.Indicator, series: tuple[str, list, list]) -> html.Div:
    """Latest value of the first line, and how far it has moved since the first year shown."""
    name, years, values = series
    latest, first = values[-1], values[0]
    change = _change_text(first, latest, indicator.percent)
    return html.Div(
        [
            html.Div([html.Span(_fmt(latest, indicator.percent), className="topic-value"),
                      html.Span(f"{name}, {years[-1]}", className="topic-value-label")]),
            html.Span(f"{change} since {years[0]}", className="topic-change") if change else None,
        ],
        className="topic-headline",
    )


def _fmt(value: float, percent: bool) -> str:
    if percent:
        return f"{value:.0f}%"
    if abs(value) >= 100:
        return f"{value:,.0f}"
    return f"{value:,.1f}".rstrip("0").rstrip(".")


def _change_text(first: float, latest: float, percent: bool) -> Optional[str]:
    if percent:
        diff = latest - first
        return f"{'▲' if diff > 0 else '▼' if diff < 0 else '■'} {abs(diff):.0f} pts"
    if not first:
        return None
    pct = 100 * (latest - first) / abs(first)
    return f"{'▲' if pct > 0 else '▼' if pct < 0 else '■'} {abs(pct):.0f}%"
