"""Topics: the streamlined view. Every curated indicator as a trend card, grouped by topic.

Each card links to that indicator's own page (`dashboard/pages/topic_detail.py`).
The numbers come from `models.indicators`, which stitches the long-running series
out of the raw tables; the analyst pages keep showing the tables as printed.
"""
from __future__ import annotations

import re
from typing import Optional

from dash import Dash, Output, dcc, html

from dashboard import sparkline
from dashboard.components import Subpage, about_card, how_it_works, page_header, subpages
from dashboard.state import STATE_INPUTS
from dashboard.theme import color_map
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/topics"
NAME = "Topics"
TAB_LABELS = {"Households & technology": "Households & tech"}  # shorter tab labels, so every tab fits the bar
ICON = "◈"
SECTION = "Explore"
PERMISSION = "explore"

SPARK_LINES = 3  # lines drawn on a card; the indicator's page shows them all


def topic_key(topic: str) -> str:
    """A topic's tab key and container id suffix: "Bills & payments" -> "bills-payments"."""
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: All, one per topic, and About. Each topic's cards are drawn once, into its own panel; while All is open,
    CSS shows every topic panel together (assets/subpages.css), so no card is drawn twice."""
    topic_tabs = [Subpage(topic_key(topic), TAB_LABELS.get(topic, topic), [html.Div(id=f"topics-{topic_key(topic)}", className="topics")])
                  for topic in ind.TOPICS]
    info = [
        how_it_works([
            ("Choose a topic", ["The tabs along the top are the subjects. All topics shows every card on one page; pick a topic's tab to "
                                "see only its cards. The tab you're on is kept in the address, so a refresh or a shared link opens the same one."]),
            ("Read a card", ["Each card is one graph, summed up:",
                             ["its title and the question it answers;",
                              "a small chart of its history, one coloured line per line of the graph (up to a few, with “+N more” "
                              "when there are others), or a small table for graphs shown as tables;",
                              "the latest value of its first line, with the year, and how much it has moved since the first year shown;",
                              "a key naming each coloured line."],
                             "A card that says no data has been published yet has a graph defined but no numbers behind it so far."]),
            ("Open a graph", ["Click anywhere on a card to open that graph's own page. There you can choose which lines to show, turn on "
                              "a forecast, see every number and the report pages it came from, draft a written summary, and export the "
                              "page as a PDF. “← All topics” on that page brings you back here."]),
            ("Where the cards come from", ["Every card is a published graph. Analysts add new ones and change existing ones in the Graph "
                                           "builder; a reviewer approves each change before it appears here. After an update is "
                                           "published, the cards redraw on their own, or press Refresh data in the top bar."]),
        ], page="Topics"),
        about_card("About Topics", [
            "The long-running trends in America's household mail, gathered from more than two decades of the Household Diary "
            "Study and grouped by subject so you can see the whole picture at a glance.",
            "Each card answers one question, such as how bills get paid or how many packages arrive, with a small chart of its "
            "history and its most recent value. The study's reports sometimes renamed tables and rows from one year to the next, "
            "so each card joins every version of the same measure into a single unbroken line. When more than one report printed "
            "a value for the same year, the newest report's value is used, because later reports include the Postal Service's "
            "corrections.",
            "Select any card to open its own page. There you can see the full chart and every number behind it, read what the "
            "graph measures and why it was chosen, check exactly which report tables the numbers came from, add a five-year "
            "forecast, and export the page as a PDF.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "The long-running trends in America's household mail, grouped by subject.", eyebrow="Explore"),
            html.Div(
                subpages("topics", [Subpage("all", "All topics", [html.Div(className="topics-all-marker")]), *topic_tabs,
                                    Subpage("about", "About", info)], tab, label="Topics"),
                className="topics-tabs",
            ),
        ],
        className="stack",
    )


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Load every indicator for the default filters at startup."""
    for indicator in ind.catalog(repo):
        ind.load(repo, indicator, filters)


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """The one callback that draws every card."""
    @app.callback([Output(f"topics-{topic_key(topic)}", "children") for topic in ind.TOPICS], *STATE_INPUTS)
    def show_topics(filter_state, _refresh):
        """Filters or refresh -> each topic's section (its tab), one card per published graph."""
        filters = HdsFilters.from_state(filter_state)
        graphs = ind.catalog(repo)
        sections = []
        for topic, blurb in ind.TOPICS.items():
            cards = [_card(i, ind.load(repo, i, filters)) for i in graphs if i.topic == topic]
            head = html.Div([html.H2(topic, className="topic-title"), html.P(blurb, className="topic-blurb")], className="topic-head")
            body = html.Div(cards, className="topic-grid") if cards else html.P(
                "No graphs have been published under this topic yet. Anyone with an Analyst account can propose one in the Graph builder.",
                className="topic-empty topics-empty-note")
            sections.append(html.Section([head, body], className="topic-section" + ("" if cards else " topic-section-empty")))
        return sections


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
