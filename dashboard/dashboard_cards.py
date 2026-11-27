"""The Dashboard's cards: what each kind of card (models/dashboard_layout.py) looks like, drawn from the Topics graphs.

`Board` holds what every card on one person's Dashboard needs, computed once per redraw: the views of the graphs the
layout uses (dashboard.indicator_view, so the numbers are the Topics pages' own), the chosen year, the class picked in a
mix, whether the layout is being customised, and the latest insights scan. `render(card, board)` returns the card. Each
card is a doorway: its title (or the whole tile) opens the graph's Topics page, an insight opens its series in Trends.

Chart forms follow the dataviz rules: identity colours by name (theme.color_map), one axis, a legend for two or more lines
and direct end labels for up to four, a 2px surface gap between bar segments, deltas in ink with an arrow (direction, not
good or bad), and the mix as ranked bars rather than a pie. A tile's ring appears only for a single share out of 100.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import plotly.graph_objects as go
from dash import dcc, html

from dashboard import indicator_view as iv
from dashboard import sparkline
from dashboard.theme import BASELINE, GRID, INK, SERIES, SURFACE, color_map, empty_figure, end_labels, fit_axes, label_axes
from models import dashboard_layout as dl
from models import dashboard_metrics as dm
from models import insights as ins

HEIGHTS = {"s": 220, "m": 250, "l": 270, "xl": 290, "full": 300}
RISE, FALL = SERIES[0], SERIES[3]   # the diverging pair for risers and fallers (blue / amber), never the status colours
MOVERS_EACH = 4
WINDOW = 5                          # years the risers and fallers are measured over
INSIGHTS_SHOWN = {"s": 4, "m": 5, "l": 6, "xl": 8, "full": 10}
ACT = "dash-act"                    # pattern id type of the customise buttons on each card
GRAPH = "dash-graph"                # pattern id type of each chart card's graph


@dataclass
class Board:
    """Everything the cards of one Dashboard need for one redraw."""
    views: dict                                   # graph id -> indicator_view.View
    year: int
    focus: Optional[str] = None                   # a line picked in a mix card (other charts fade the rest)
    editing: bool = False
    selected: Optional[str] = None                # the card being edited
    scan: Optional[ins.Scan] = None
    every: dict = field(default_factory=dict)     # every Topics graph's view (risers and fallers)
    cards: list = field(default_factory=list)     # the layout being drawn (the "changes" card reads its tiles)
    trends: bool = True                           # the person can open Trends (else insights link only to Topics graphs)

    def lines(self, graph_id: str) -> dict:
        """name -> (years, values) of one graph's lines."""
        view = self.views.get(graph_id)
        return view.lines() if view else {}

    def graph(self, graph_id: str):
        """The graph's definition (or None)."""
        view = self.views.get(graph_id)
        return view.indicator if view else None


def tile_series(board: Board, card: dict) -> dm.Series:
    """A tile's numbers: its one line, or the sum of its lines in the years every one was printed."""
    lines = board.lines(card["graph"])
    parts = [lines[n] for n in card["lines"] if n in lines]
    if not parts:
        return [], []
    return parts[0] if len(parts) == 1 else dm.combine(*parts)


def card_title(card: dict, board: Board) -> str:
    """What a card is called: its own label, else its line (a tile) or its graph's title (a chart)."""
    if card.get("label"):
        return card["label"]
    graph = board.graph(card.get("graph") or "") if card.get("graph") else None
    if card["kind"] == "tile":
        return card["lines"][0] if len(card["lines"]) == 1 else (graph.title if graph else "Total")
    if card["kind"] == "chart":
        return graph.title if graph else "Chart"
    return dl.KINDS[card["kind"]]


def tile_unit(graph) -> str:
    """A short unit for a tile ("per household", "of bill payments")."""
    unit = (graph.unit if graph else "") or ""
    if graph is not None and graph.percent:
        rest = unit.lower().replace("percent of ", "").replace("percentage of ", "")
        return f"of {rest}" if rest and rest != unit.lower() else "%"
    return "per household" if "per household" in unit.lower() else iv.unit_phrase(unit)


def href(card: dict) -> Optional[str]:
    """Where a card leads: its graph's Topics page, or the Insights tab."""
    if card.get("graph"):
        return f"/topics/{card['graph']}"
    return "/trends?tab=insights" if card["kind"] == "insights" else None


def toolbar(card: dict, selected: bool) -> html.Div:
    """The customise buttons on a card: move earlier or later, size, edit, remove."""
    def button(act: str, text: str, title: str, extra: str = "") -> html.Button:
        """One small button, its id naming the card and the action."""
        return html.Button(text, id={"type": ACT, "card": card["id"], "act": act}, n_clicks=0, type="button",
                           className=f"dcard-btn {extra}".strip(), title=title, **{"aria-label": title})
    return html.Div([
        button("left", "◀", "Move earlier"), button("right", "▶", "Move later"),
        button("size", dl.SIZE_LABELS[card["size"]], "Change the size"),
        button("edit", "✎ Edit", "Change what it shows and how", "is-on" if selected else ""),
        button("remove", "✕", "Take this card off", "dcard-remove"),
    ], className="dcard-tools")


def render(card: dict, board: Board) -> html.Div:
    """One card, wrapped in its grid cell (with the customise buttons when editing)."""
    kind = card["kind"]
    try:
        body = {"tile": _tile, "chart": _chart, "movers": _movers, "changes": _changes, "insights": _insights}[kind](card, board)
    except Exception:  # noqa: BLE001 (one card failing never takes the Dashboard down)
        body = html.Div([html.Div(card_title(card, board), className="dcard-title"),
                         html.P("This card couldn't be drawn. Try another style, or take it off.", className="dcard-note")],
                        className="card dcard-body")
    cls = f"dcard size-{card['size']} kind-{kind}" + (" is-editing" if board.editing else "") + (" is-selected" if board.selected == card["id"] else "")
    return html.Div([body, toolbar(card, board.selected == card["id"]) if board.editing else None], className=cls, **{"data-card": card["id"]})


# --- tiles ------------------------------------------------------------------------------------------------------------------


def _tile(card: dict, board: Board):
    graph = board.graph(card["graph"])
    percent = bool(graph and graph.percent)
    label, unit = card_title(card, board), tile_unit(graph)
    t = dm.tile(tile_series(board, card), board.year, percent)
    link = href(card)
    if t.value is None:
        body = [html.Div(label, className="stat-label"), html.Div("No values printed yet", className="stat-since")]
        return dcc.Link(body, href=link, className="card stat-tile") if not board.editing else html.Div(body, className="card stat-tile")
    arrow = "" if t.delta is None else ("▲ " if t.delta > 0 else "▼ " if t.delta < 0 else "■ ")
    delta = ([html.Span(arrow + dm.signed(t.delta, t.percent).lstrip("+−"), className="stat-delta"), html.Span(f" vs {t.previous_year}", className="stat-vs")]
             if t.delta is not None else [html.Span("First year printed", className="stat-vs")])
    since = f"{dm.signed(t.since, t.percent)} since {t.first_year}" if t.since is not None and t.first_year != t.year else ""
    figure = html.Div([html.Span(dm.compact(t.value, t.percent), className="stat-value"), html.Span(f"{unit} in {t.year}", className="stat-unit")],
                      className="stat-figure")
    ring = html.Img(src=sparkline.ring(t.value), className="stat-ring", alt="") if percent else None
    body = [
        html.Div(label, className="stat-label", title=label),
        html.Div([figure, ring], className="stat-main"),
        html.Div(delta, className="stat-deltas"),
        html.Div(since, className="stat-since"),
        html.Img(src=sparkline.stat(list(t.spark[0]), list(t.spark[1]), accent=SERIES[0]), className="stat-spark", alt=""),
    ]
    title = f"{label}: {dm.compact(t.value, t.percent)} {unit} in {t.year}. Open its Topics graph."
    if board.editing:  # no navigation while rearranging
        return html.Div(body, className="card stat-tile", title=label)
    return dcc.Link(body, href=link, className="card stat-tile", title=title)


# --- charts -----------------------------------------------------------------------------------------------------------------


def _small(card: dict, board: Board):
    """A chart card in the Topics cards' style: up to three lines as a small graph with a soft fill, the first line's latest
    value and its change since the first year, and a key."""
    graph = board.graph(card["graph"])
    lines = [(n, s) for n, s in board.lines(card["graph"]).items() if n in card["lines"]][:3]
    lines = [(n, dm.years_upto(s, board.year)) for n, s in lines]
    lines = [(n, s) for n, s in lines if s[0]]
    colors = color_map([n for n, _ in board.lines(card["graph"]).items() if n in card["lines"]])
    title = card_title(card, board)
    head = [html.Div(title, className="topic-card-title"), html.P(getattr(graph, "question", ""), className="topic-card-question")]
    if not lines:
        body = head + [html.Div("Nothing printed up to this year.", className="topic-empty")]
    else:
        percent = bool(graph and graph.percent)
        name, (xs, ys) = lines[0]
        since = (ys[-1] - ys[0]) if percent else ((ys[-1] - ys[0]) / abs(ys[0]) * 100 if ys[0] else None)
        change = "" if since is None else (("▲ " if since > 0 else "▼ ") + f"{abs(since):.0f}{' pts' if percent else '%'} since {xs[0]}")
        body = head + [
            html.Img(src=sparkline.render([(n, s[0], s[1]) for n, s in lines], [colors[n] for n, _ in lines], percent=percent),
                     className="topic-spark", alt=""),
            html.Div([html.Div([html.Span(dm.compact(ys[-1], percent), className="topic-value"),
                                html.Span(f"{name}, {xs[-1]}", className="topic-value-label")]),
                      html.Span(change, className="topic-change") if change else None], className="topic-headline"),
            html.Div([html.Span([html.I(style={"background": colors[n]}), n], className="topic-key") for n, _ in lines], className="topic-keys"),
        ]
    if board.editing:
        return html.Div(body, className="card topic-card dcard-small")
    return dcc.Link(body + [html.Span("Explore this graph →", className="topic-card-cta", **{"aria-hidden": "true"})],
                    href=href(card), className="card topic-card dcard-small")


def _chart(card: dict, board: Board):
    if card["style"] == "small":
        return _small(card, board)
    graph = board.graph(card["graph"])
    style = card["style"]
    lines = {n: s for n, s in board.lines(card["graph"]).items() if n in card["lines"]}
    fig = figure(style, lines, board.year, board.focus, unit=graph.unit if graph else "", percent=bool(graph and graph.percent),
                 height=HEIGHTS.get(card["size"], 250))
    sub = f"{dl.STYLES[style]} · {iv.unit_phrase(graph.unit) if graph else ''}"
    head = html.Div([
        html.Div([dcc.Link(card_title(card, board), href=href(card), className="dcard-title") if not board.editing
                  else html.Span(card_title(card, board), className="dcard-title"),
                  html.Span(sub, className="dcard-sub")], className="dcard-head-text"),
        dcc.Link("Explore →", href=href(card), className="dash-explore") if not board.editing else None,
    ], className="dcard-head")
    note = html.Div(mix_total(lines, board.year, graph.unit if graph else ""), className="dash-note") if style == "mix" else None
    return html.Div([head, dcc.Graph(id={"type": GRAPH, "card": card["id"], "style": style}, figure=fig,
                                     config={"displayModeBar": False, "responsive": True}, className="dcard-graph"), note],
                    className="card dcard-body")


def _style(fig: go.Figure, height: int, legend: bool = True) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=44, r=12, t=30 if legend else 8, b=28), hovermode="closest", bargap=0.18,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(size=11), title=None) if legend else None,
                      showlegend=legend, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(showgrid=False, linecolor=BASELINE), yaxis=dict(gridcolor=GRID, zeroline=False))
    return fig


def figure(style: str, lines: dict, year: int, focus: Optional[str], *, unit: str, percent: bool, height: int) -> go.Figure:
    """A chart card's figure: `lines` (name -> (years, values)) up to `year`, drawn as `style` (models.dashboard_layout.STYLES)."""
    lines = {n: dm.years_upto(s, year) for n, s in lines.items()}
    lines = {n: s for n, s in lines.items() if s[0]}
    if not lines:
        return empty_figure("Nothing printed for these lines up to this year.")
    colors = color_map(list(lines))
    suffix = "%" if percent else ""
    hover_unit = "%" if percent else f" {iv.unit_phrase(unit)}"
    y_title = "%" if percent else unit
    many = len(lines) > 1
    fig = go.Figure()
    if style in ("line", "area"):
        ends = []
        for name, (xs, ys) in lines.items():
            faded = focus is not None and focus in lines and focus != name
            fig.add_trace(go.Scatter(x=xs, y=ys, name=name, mode="lines+markers", line=dict(color=colors[name], width=2),
                                     marker=dict(size=7, line=dict(color=SURFACE, width=2)), opacity=0.3 if faded else 1,
                                     fill="tozeroy" if style == "area" else None, fillcolor=_alpha(colors[name], 0.10) if style == "area" else None,
                                     hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:,.1f}}{hover_unit}<extra></extra>"))
            ends.append((name, xs[-1], ys[-1], colors[name]))
        _style(fig, height, legend=many)
        if many and len(lines) <= 4:
            end_labels(fig, ends)
            fig.update_layout(margin=dict(r=96))
        fit_axes(fig, "y", pad=0.08, include_zero=style == "area")
        return label_axes(fig, x_title="", y_title=y_title, suffix=suffix)
    if style in ("grouped", "stacked", "share"):
        years = sorted(set.intersection(*(set(s[0]) for s in lines.values()))) if style != "grouped" else sorted({y for s in lines.values() for y in s[0]})
        if not years:
            return empty_figure("These lines have no year in common to stack.")
        if style == "grouped":
            years = years[-10:]
        values = {n: dict(zip(*s)) for n, s in lines.items()}
        totals = {y: sum(values[n].get(y, 0) for n in lines) or 1 for y in years}
        order = sorted(lines, key=lambda n: -values[n].get(years[-1], 0))
        for name in order:
            faded = focus is not None and focus in lines and focus != name
            ys = [values[name].get(y) for y in years]
            if style == "share" and not percent:
                ys = [None if v is None else 100 * v / totals[y] for v, y in zip(ys, years)]
            fig.add_trace(go.Bar(x=years, y=ys, name=name, marker=dict(
                color=colors[name], line=dict(color=SURFACE, width=2),
                opacity=[(0.2 if faded else 1.0) if y == years[-1] else (0.14 if faded else 0.6) for y in years] if style == "stacked" else (0.25 if faded else 1)),
                hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:,.1f}}{'%' if style == 'share' else hover_unit}<extra></extra>"))
        fig.update_layout(barmode="group" if style == "grouped" else "stack")
        _style(fig, height, legend=many)
        return label_axes(fig, x_title="", y_title="% of the total" if style == "share" and not percent else y_title,
                          suffix="%" if style == "share" else suffix)
    if style == "mix":
        return mix_figure(lines, year, focus, unit=unit, percent=percent, height=height, colors=colors)
    if style == "index":
        shared = sorted(set.intersection(*(set(s[0]) for s in lines.values())))
        if not shared:
            return empty_figure("These lines have no year in common to index from.")
        base = shared[0]
        ends = []
        for name, series in lines.items():
            xs, ys = dm.indexed(series, base)
            fig.add_trace(go.Scatter(x=xs, y=ys, name=name, mode="lines+markers", line=dict(color=colors[name], width=2),
                                     marker=dict(size=7, line=dict(color=SURFACE, width=2)),
                                     hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.0f}} (100 = {base})<extra></extra>"))
            if xs:
                ends.append((name, xs[-1], ys[-1], colors[name]))
        fig.add_hline(y=100, line=dict(color=BASELINE, width=1, dash="dot"))
        _style(fig, height, legend=many)
        if len(lines) <= 4:
            end_labels(fig, ends)
            fig.update_layout(margin=dict(r=96))
        fit_axes(fig, "y", pad=0.08)
        return label_axes(fig, x_title="", y_title=f"Index (100 = {base})")
    return empty_figure("Unknown style.")


def _alpha(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def mix_point(lines: dict, year: int) -> Optional[int]:
    """The latest year up to `year` in which every line was printed."""
    shared = sorted(set.intersection(*(set(dm.years_upto(s, year)[0]) for s in lines.values()))) if lines else []
    return shared[-1] if shared else None


def mix_figure(lines: dict, year: int, focus: Optional[str], *, unit: str, percent: bool, height: int, colors: dict) -> go.Figure:
    """The lines in one year (the latest every line was printed, up to `year`) as ranked bars, largest on top, each labelled
    with its amount and share (a click picks a line out in the Dashboard's other charts)."""
    at = mix_point(lines, year)
    if at is None:
        return empty_figure("These lines have no year in common.")
    parts = sorted(((n, dict(zip(*s)).get(at)) for n, s in lines.items()), key=lambda p: (p[1] or 0))
    total = sum(v for _, v in parts if v) or 1
    fig = go.Figure(go.Bar(
        x=[v for _, v in parts], y=[n for n, _ in parts], orientation="h", customdata=[n for n, _ in parts],
        marker=dict(color=[colors[n] for n, _ in parts], cornerradius=4, opacity=[1.0 if focus in (None, n) else 0.25 for n, _ in parts]),
        text=[f"{v:,.0f}" + ("%" if percent else f" · {100 * v / total:.0f}%") for _, v in parts], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=12),
        hovertemplate=f"<b>%{{customdata}}</b><br>{at}: %{{x:,.1f}}{'%' if percent else ' ' + iv.unit_phrase(unit)}<extra></extra>"))
    _style(fig, height, legend=False)
    fig.update_layout(margin=dict(l=8, r=8, t=8, b=8), xaxis=dict(showgrid=False, showticklabels=False, title=None, zeroline=False),
                      yaxis=dict(showgrid=False, automargin=True, ticks=""), bargap=0.35)
    fig.update_xaxes(range=[0, max(v or 0 for _, v in parts) * 1.6 or 1])
    return fig


def mix_total(lines: dict, year: int, unit: str) -> str:
    """The line under a mix: the total it's a share of, and its year."""
    at = mix_point(lines, year)
    if at is None:
        return ""
    total = sum(dict(zip(*s)).get(at, 0) for s in lines.values())
    return f"Total: {total:,.0f} {iv.unit_phrase(unit)} in {at}."


# --- lists ------------------------------------------------------------------------------------------------------------------


def _head(card: dict, board: Board, link: Optional[str] = None, link_text: str = "") -> html.Div:
    return html.Div([html.Span(card_title(card, board), className="dcard-title"),
                     dcc.Link(link_text, href=link, className="dash-explore") if link and not board.editing else None], className="dcard-head")


def movers(every: dict, year: int) -> list[dm.Mover]:
    """Every Topics line counted in pieces (not shares), ranked by its change over WINDOW years."""
    lines = [(name, gid, view.indicator.title, series) for gid, view in every.items() if not view.indicator.percent
             for name, series in view.lines().items()]
    return dm.movers(lines, year, WINDOW)


def _movers(card: dict, board: Board):
    ranked = movers(board.every, board.year)
    risers = [m for m in ranked[:MOVERS_EACH] if m.pct > 0]
    fallers = [m for m in reversed(ranked[-MOVERS_EACH:]) if m.pct < 0 and m not in risers]
    if not (risers or fallers):
        return html.Div([_head(card, board), html.P(f"Not enough years printed to compare over {WINDOW} years yet.", className="dcard-note")],
                        className="card dcard-body")
    widest = max(abs(m.pct) for m in risers + fallers) or 1

    def row(m: dm.Mover) -> html.Li:
        """One line: its name and graph, a bar from the centre (right for a rise, left for a fall) and its change; a link."""
        half = 50 * abs(m.pct) / widest
        bar = {"width": f"{half:.1f}%", "background": RISE if m.pct > 0 else FALL, **({"left": "50%"} if m.pct > 0 else {"right": "50%"})}
        inner = [html.Div([html.Span(m.name, className="mv-name"), html.Span(m.graph_title, className="mv-graph")], className="mv-label"),
                 html.Div(html.Span(className="mv-bar", style=bar), className="mv-track"), html.Span(f"{m.pct:+.0f}%", className="mv-value")]
        tip = f"{m.name} ({m.graph_title}): {m.start:,.1f} in {m.start_year} to {m.end:,.1f} in {m.end_year}"
        return html.Li(dcc.Link(inner, href=f"/topics/{m.graph_id}", className="mv-row", title=tip) if not board.editing
                       else html.Div(inner, className="mv-row", title=tip))

    return html.Div([
        _head(card, board), html.Div(f"Change over the last {WINDOW} years, every Topics line counted in pieces.", className="dcard-sub"),
        html.Div([html.Div("▲ Rising", className="mv-head") if risers else None, html.Ol([row(m) for m in risers], className="mv-list"),
                  html.Div("▼ Falling", className="mv-head") if fallers else None, html.Ol([row(m) for m in fallers], className="mv-list")],
                 className="dash-movers"),
    ], className="card dcard-body")


def change_items(cards: list[dict], board: Board) -> list[dm.Insight]:
    """What changed as of the chosen year: up to three sentences picked from the layout's own tiles, plus, when the layout
    shows bills paid electronically and by mail, the year electronic payment overtook mail."""
    candidates, by_line = [], {}
    for card in cards:
        if card["kind"] != "tile":
            continue
        graph = board.graph(card["graph"])
        series = tile_series(board, card)
        unit = "" if graph and graph.percent else tile_unit(graph)
        candidates.append(dm.Candidate(card_title(card, board), series, unit, percent=bool(graph and graph.percent), graph_id=card["graph"]))
        if len(card["lines"]) == 1:
            by_line[(card["graph"], card["lines"][0])] = series
    extra = []
    electronic, mail = by_line.get(("bills-paid-by-method", "Electronic")), by_line.get(("bills-paid-by-method", "Mail"))
    if electronic and mail:
        crossed = dm.crossover(electronic, mail, board.year)
        if crossed:
            extra.append(dm.crossover_insight(f"Paying bills electronically overtook paying by mail in {crossed}.", crossed, "bills-paid-by-method"))
    return dm.insights(candidates, board.year, extra)


def _changes(card: dict, board: Board):
    found = change_items(board.cards, board)
    if not found:
        return html.Div([_head(card, board), html.P("Not enough years printed to compare yet. Add some headline numbers to your Dashboard "
                                                    "and their changes appear here.", className="dcard-note")], className="card dcard-body")
    items = [html.Li([html.Span(str(i + 1), className="dash-insight-n"), html.Span(item.text, className="dash-insight-text"),
                      dcc.Link("See the graph →", href=f"/topics/{item.graph_id}", className="dash-explore") if item.graph_id and not board.editing else None],
                     className="dash-insight") for i, item in enumerate(found)]
    return html.Div([_head(card, board), html.Div(f"As of {board.year}, from your headline numbers.", className="dcard-sub"),
                     html.Ol(items, className="dash-insight-list")], className="card dcard-body")


def _insights(card: dict, board: Board):
    scan = board.scan
    if scan is None:
        return html.Div([_head(card, board, "/trends?tab=insights", "All insights →"),
                         html.P("The insights are being worked out for this data version. They appear here when they're ready.",
                                className="dcard-note")], className="card dcard-body")
    top = ins.rank(scan.rows, by="move", latest_only=True, newest_year=scan.newest_year, limit=INSIGHTS_SHOWN.get(card["size"], 5))
    items = []
    for row in top:
        up = (row.get("move_pct") or 0) > 0
        text = [html.Span(("▲ +" if up else "▼ −") + f"{abs(row['move_pct']):.0f}%", className="ins-chip " + ("is-up" if up else "is-down")),
                html.Span(ins.headline(row), className="ins-text")]
        # Table series open in Trends, which needs the workspace permission: without it, only Topics lines are links.
        linkable = not board.editing and (board.trends or row.get("kind") == "topic")
        items.append(html.Li(dcc.Link(text, href=row["href"], className="ins-row") if linkable else html.Div(text, className="ins-row")))
    return html.Div([_head(card, board, "/trends?tab=insights" if board.trends else None, "All insights →"),
                     html.Div(f"Biggest moves in {scan.newest_year} across every table (data version {scan.version}).", className="dcard-sub"),
                     html.Ol(items, className="ins-list") if items else html.P("Nothing moved yet.", className="dcard-note")],
                    className="card dcard-body")


def draw(cards: list[dict], board: Board) -> list:
    """Every card of the layout, in order."""
    board.cards = cards
    return [render(card, board) for card in cards]
