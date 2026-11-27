"""The Topics cards: every published Topics graph as a small trend card, grouped by subject (the Dashboard's Topics tab).

Each card is a doorway to its graph's own page (dashboard/pages/topic_detail.py): its title and question, a small chart of
up to SPARK_LINES lines (or a mini table for graphs shown as tables), its latest value and how far it has moved, and a key.
The numbers come from models.indicators, which stitches each measure's printed tables across the reports.
"""
from __future__ import annotations

import re
from typing import Optional

from dash import dcc, html

from dashboard import sparkline
from dashboard.theme import color_map
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters

SPARK_LINES = 3  # lines drawn on a card; the indicator's page shows them all


def topic_key(topic: str) -> str:
    """A topic's anchor: "Bills & payments" -> "bills-payments"."""
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def jump_bar() -> html.Nav:
    """Links to each topic's section further down (anchors on the same page)."""
    return html.Nav([html.A(topic, href=f"#topic-{topic_key(topic)}", className="topic-jump") for topic in ind.TOPICS],
                    className="topic-jumps", **{"aria-label": "Jump to a topic"})


def sections(repo: AnalyticsRepository, filters: HdsFilters = HdsFilters()) -> list:
    """Every topic's section: its heading, blurb and one card per published graph."""
    graphs = ind.catalog(repo)
    out = []
    for topic, blurb in ind.TOPICS.items():
        cards = [_card(i, ind.load(repo, i, filters)) for i in graphs if i.topic == topic]
        head = html.Div([html.H2(topic, className="topic-title"), html.P(blurb, className="topic-blurb")], className="topic-head")
        body = html.Div(cards, className="topic-grid") if cards else html.P(
            "No graphs have been published under this topic yet. Anyone with an Analyst account can propose one with Make a graph.",
            className="topic-empty topics-empty-note")
        out.append(html.Section([head, body], id=f"topic-{topic_key(topic)}", className="topic-section" + ("" if cards else " topic-section-empty")))
    return out


def _card(indicator: ind.Indicator, df) -> dcc.Link:
    """One Topics card: title, question, sparkline (or mini table), headline number and a key; links to the indicator page."""
    names = [line.name for line in indicator.shown_lines]
    colors = color_map(names)
    by_line = {key[0]: part.sort("data_year") for key, part in df.partition_by("line", as_dict=True).items()} if not df.is_empty() else {}
    shown = [n for n in names if n in by_line][:SPARK_LINES]
    series = [(name, by_line[name]["data_year"].to_list(), by_line[name]["value"].to_list()) for name in shown]

    body = [
        html.Div(indicator.title, className="topic-card-title"),
        html.P(indicator.question, className="topic-card-question"),
    ]
    if series and indicator.display == "table":
        body.append(_mini_table(indicator, df, names))
    elif series:
        body.append(html.Img(src=sparkline.render(series, [colors[n] for n in shown], percent=indicator.percent), className="topic-spark", alt=""))
        body.append(_headline(indicator, series[0]))
        body.append(html.Div(
            [html.Span([html.I(style={"background": colors[n]}), n], className="topic-key") for n in shown]
            + ([html.Span(f"+{len(names) - len(shown)} more", className="topic-key topic-key-more")] if len(names) > len(shown) else []),
            className="topic-keys",
        ))
    else:
        body.append(html.Div("No data has been published for this graph yet.", className="topic-empty"))
    body.append(html.Span("Explore this graph →", className="topic-card-cta", **{"aria-hidden": "true"}))
    return dcc.Link(body, href=f"/topics/{indicator.id}", className="card topic-card")


def _mini_table(indicator: ind.Indicator, df, names: list[str], years: int = 4) -> html.Table:
    """The latest few years of each line, for graphs built as tables."""
    recent = sorted(set(df["data_year"].to_list()))[-years:]
    values = {(r["line"], r["data_year"]): r["value"] for r in df.filter(df["data_year"].is_in(recent)).iter_rows(named=True)}
    head = html.Tr([html.Th("")] + [html.Th(str(y)) for y in recent])
    rows = [
        html.Tr([html.Th(n, scope="row")] + [html.Td(_fmt(values[(n, y)], indicator.percent) if (n, y) in values else "—") for y in recent])
        for n in names[:5]
    ]
    return html.Table([html.Thead(head), html.Tbody(rows)], className="topic-mini-table")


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
