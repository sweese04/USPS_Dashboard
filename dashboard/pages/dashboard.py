"""Dashboard: household mail at a glance, the home page. Headline tiles, what changed, and the main trends on one screen.

Built only from Topics graphs (models/indicators.py), so every number is a stitched, sourced series the Topics pages also
show; the arithmetic lives in models/dashboard_metrics.py (no Dash there). Everything follows the "As of year" picker
(default: the latest year printed); reports skip some years, so each tile names the year its number is from and compares
it with the previous year that was printed.

- Tiles (6): mail households received (the five classes summed), First-Class Mail, Marketing Mail (commercial and
  nonprofit), packages, bills paid online (computer and mobile), households online. Each: the value, the change since
  the previous printed year and since the first year, and a sparkline; each opens its Topics graph.
- What changed: three sentences picked in code from the real numbers (a record, a run of years, the biggest move, the
  year paying bills online overtook paying by mail).
- How much mail households get (stacked bars by class) beside the mix in the chosen year (ranked bars; clicking a class
  picks it out in the stacked bars).
- How bills get paid (shares by year), letters against packages (indexed to the first year both were printed), and the
  biggest risers and fallers over five years across every Topics line counted in pieces.
- A source line naming the printed tables behind the page.

Chart forms and colours follow the dataviz rules: identity colours from theme.color_map (stable by name), deltas in ink
with an arrow (these trends aren't "good" or "bad", so the status colours aren't used), a diverging blue/amber pair for
rises and falls, one axis per chart, legends plus direct labels.

Callbacks (Input -> what changes): data refresh -> the years in the picker; year (or refresh) -> the tiles, what changed,
the mix, bills, letters vs packages, risers and fallers, sources; year or a picked class -> the stacked bars; a click on
a class in the mix -> which class is picked (clicking it again shows them all).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import plotly.graph_objects as go
from dash import Dash, Input, Output, State, dcc, html, no_update

from dashboard import indicator_view as iv
from dashboard import sparkline
from dashboard.components import Subpage, about_card, graph, how_it_works, page_header, panel, subpages
from dashboard.sources_view import source_library, source_line
from dashboard.state import STATE_INPUTS
from dashboard.theme import (
    BASELINE, GRID, INK, SERIES, SURFACE, color_map, empty_figure, end_labels, fit_axes, label_axes,
)
from models import dashboard_metrics as dm
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters

PATH = "/dashboard"
NAME = "Dashboard"
ICON = "▦"
SECTION = "Explore"
PERMISSION = "explore"

MAIL, PACKAGES, BILLS, INTERNET = "mail-received", "packages-received", "bills-paid-by-method", "internet-access"
ONLINE_LINES = ("Online (computer)", "Online (mobile phone)")
MARKETING_LINES = ("Marketing Mail (commercial)", "Marketing Mail (nonprofit)")
FOLD_BILLS = {"In person": "In person or by phone", "Telephone": "In person or by phone"}  # 7 methods -> 6 parts
BILL_NAMES = {"Online (computer)": "Online, computer", "Online (mobile phone)": "Online, phone", "Automatic bank deduction": "Auto bank deduction",
              "In person or by phone": "In person or phone"}  # short enough for a two-column legend in a third of the width
RISE, FALL = SERIES[0], SERIES[3]   # the diverging pair for risers and fallers (blue / amber), never the status colours
MOVERS_EACH = 4                     # risers and fallers shown
WINDOW = 5                          # years the risers and fallers are measured over


@dataclass
class Data:
    """The Topics series the dashboard reads, computed once per callback."""
    views: dict                     # graph id -> indicator_view.View
    lines: dict                     # graph id -> {line name: (years, values)}

    def series(self, graph_id: str, line: str) -> dm.Series:
        """One line of one graph ((), () when it isn't there)."""
        return self.lines.get(graph_id, {}).get(line, ([], []))


def _data(repo: AnalyticsRepository, every: bool = False) -> Data:
    """The dashboard's graphs (or, with `every`, every published Topics graph) as computed views."""
    graphs = ind.catalog(repo) if every else [g for g in (ind.find(repo, i) for i in (MAIL, PACKAGES, BILLS, INTERNET)) if g]
    views = {g.id: iv.compute(repo, g, None, False, HdsFilters()) for g in graphs}
    return Data(views, {gid: v.lines() for gid, v in views.items()})


def _total(d: Data) -> dm.Series:
    return dm.combine(*d.lines.get(MAIL, {}).values()) if d.lines.get(MAIL) else ([], [])


def _years(d: Data) -> list[int]:
    return list(_total(d)[0])


# --- layout ------------------------------------------------------------------------------------------------------------------


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Dashboard (the tiles, what changed and the charts), About."""
    board = [
        html.Div([html.Div(id="dash-asof", className="dash-asof"),
                  html.Div([html.Label("As of year", className="field-label", htmlFor="dash-year"),
                            dcc.Dropdown(id="dash-year", clearable=False, searchable=False, className="dash-year")], className="dash-year-field")],
                 className="dash-toolbar"),
        html.Div(id="dash-tiles", className="dash-tiles"),
        html.Section(id="dash-insights", className="card dash-insights", **{"aria-label": "What changed"}),
        html.Div([
            panel("How much mail do households get?", graph("dash-mail", 360),
                  subtitle="The mail households received each year, by class, in billions of pieces. The chosen year is solid.",
                  actions=_explore(MAIL), class_name="dash-hero"),
            panel("What the mail is made of", html.Div([graph("dash-mix", 330), html.Div(id="dash-mix-total", className="dash-note")]),
                  subtitle="Each class's share of the mail in the chosen year. Click a class to pick it out in the chart beside it; "
                           "click it again to show them all.", class_name="dash-mix"),
        ], className="dash-row dash-row-hero"),
        html.Div([
            panel("How do people pay their bills?", graph("dash-bills", 400),
                  subtitle="Share of bill payments by method, each year.", actions=_explore(BILLS)),
            panel("Letters or packages?", graph("dash-index", 400),
                  subtitle="First-Class Mail and packages received, both set to 100 in the first year printed for both."),
            panel("Biggest risers and fallers", html.Div(id="dash-movers", className="dash-movers"),
                  subtitle=f"Change over the last {WINDOW} years, across every Topics line counted in pieces. Click one to open its graph."),
        ], className="dash-row dash-row-3"),
        html.Div(id="dash-sources"),
        dcc.Store(id="dash-focus"),
    ]
    return html.Div(
        [
            page_header(NAME, "Household mail at a glance: the headline numbers, what changed, and the main trends, on one screen."),
            subpages("dashboard", [Subpage("overview", "Dashboard", board), Subpage("about", "About", _about())], tab),
        ],
        className="stack dash-page",
    )


def _explore(graph_id: str) -> dcc.Link:
    return dcc.Link("Explore this graph →", href=f"/topics/{graph_id}", className="dash-explore")


def _about() -> list:
    return [
        how_it_works([
            ("Pick a year", ["Use “As of year” at the top right. Every tile and chart redraws as of that year; it starts on the latest "
                             "year the reports cover. Reports skip some years, so each tile says which year its number is from."]),
            ("Read the tiles", ["Each tile is one headline number: its value, the change since the previous year that was printed "
                                "(▲ up, ▼ down; percentage points for shares), the change since the first year, and a small line of "
                                "its history with the chosen year marked. Click a tile to open its Topics graph."]),
            ("What changed", ["Three sentences about the chosen year, picked from the numbers themselves: a record high or low, "
                              "a run of years in one direction, the biggest move, or when one thing overtook another. Click "
                              "“See the graph” to check it."]),
            ("The charts", ["How much mail households get: every class stacked, one bar per year. What the mail is made of: the "
                            "chosen year's classes, largest first; click one to pick it out in the stacked bars, and again to show "
                            "them all.", "How do people pay their bills: each method's share, each year. Letters or packages: both "
                            "set to 100 in the same year, so you can compare how they changed. Biggest risers and fallers: every "
                            f"Topics line counted in pieces, ranked by its change over {WINDOW} years.", "Hover over any chart for the "
                            "exact numbers. “Explore this graph” opens the Topics graph behind it."]),
            ("Check the sources", ["The line at the bottom names the printed tables the numbers come from, with a link to open the "
                                   "report at the page."]),
        ], page="the Dashboard"),
        about_card("About the Dashboard", [
            "The home page: the Household Diary Study's main numbers on one screen, so you can see where household mail stands and "
            "how it has changed without opening each graph.",
            "Everything here comes from the Topics graphs, which join each measure's printed tables across the reports. Totals are "
            "sums of their printed parts (all mail is the five classes; Marketing Mail is commercial plus nonprofit; online bill "
            "payments are by computer plus by mobile phone), counted only in years when every part was printed.",
            "Arrows show direction, not whether a change is good or bad. The sentences under “What changed” are written by the "
            "dashboard from the numbers (not by AI), so they are always exactly what the data says.",
        ]),
    ]


# --- tiles and insights --------------------------------------------------------------------------------------------------------


def _tile_specs(d: Data) -> list[tuple[str, dm.Series, str, bool, str]]:
    """The six headline tiles: (label, series, unit, percent?, Topics graph id)."""
    mail = d.lines.get(MAIL, {})
    bills = d.lines.get(BILLS, {})
    return [
        ("All mail received", _total(d), "billion pieces", False, MAIL),
        ("First-Class Mail", d.series(MAIL, "First-Class Mail"), "billion pieces", False, MAIL),
        ("Marketing Mail", dm.combine(*(mail[n] for n in MARKETING_LINES if n in mail)) if mail else ([], []),
         "billion pieces", False, MAIL),
        ("Packages", d.series(PACKAGES, "Packages"), "billion pieces", False, PACKAGES),
        ("Bills paid online", dm.combine(*(bills[n] for n in ONLINE_LINES if n in bills)) if bills else ([], []), "of bill payments", True, BILLS),
        ("Households online", d.series(INTERNET, "With internet access"), "of households", True, INTERNET),
    ]


def _tiles(d: Data, year: int) -> list:
    return [stat_tile(label, dm.tile(series, year, percent), unit, graph_id) for label, series, unit, percent, graph_id in _tile_specs(d)]


def stat_tile(label: str, t: dm.Tile, unit: str, graph_id: str) -> dcc.Link:
    """One headline tile (dataviz stat-tile contract): label, value, change since the previous printed year (an arrow in ink:
    direction, not good or bad), change since the first year, and a sparkline with the tile's year in the accent."""
    if t.value is None:
        body = [html.Div(label, className="stat-label"), html.Div("No values printed yet", className="stat-since")]
        return dcc.Link(body, href=f"/topics/{graph_id}", className="card stat-tile")
    arrow = "" if t.delta is None else ("▲ " if t.delta > 0 else "▼ " if t.delta < 0 else "■ ")
    delta = [html.Span(arrow + dm.signed(t.delta, t.percent).lstrip("+−"), className="stat-delta"),
             html.Span(f" vs {t.previous_year}", className="stat-vs")] if t.delta is not None else [html.Span("First year printed", className="stat-vs")]
    since = f"{dm.signed(t.since, t.percent)} since {t.first_year}" if t.since is not None and t.first_year != t.year else ""
    return dcc.Link(
        [
            html.Div(label, className="stat-label"),
            html.Div([html.Span(dm.compact(t.value, t.percent), className="stat-value"), html.Span(f"{unit} in {t.year}", className="stat-unit")],
                     className="stat-figure"),
            html.Div(delta, className="stat-deltas"),
            html.Div(since, className="stat-since"),
            html.Img(src=sparkline.stat(list(t.spark[0]), list(t.spark[1]), accent=SERIES[0]), className="stat-spark", alt=""),
        ],
        href=f"/topics/{graph_id}", className="card stat-tile",
        title=f"{label}: {dm.compact(t.value, t.percent)} {unit} in {t.year}. Open its Topics graph.",
    )


def _insight_items(d: Data, year: int) -> list[dm.Insight]:
    """What changed as of `year`: up to three sentences picked from the dashboard's series."""
    mail, bills = d.lines.get(MAIL, {}), d.lines.get(BILLS, {})
    online = dm.combine(*(bills[n] for n in ONLINE_LINES if n in bills)) if bills else ([], [])
    candidates = [
        dm.Candidate("Mail households received", _total(d), "billion pieces", graph_id=MAIL),
        dm.Candidate("First-Class Mail", d.series(MAIL, "First-Class Mail"), "billion pieces", graph_id=MAIL),
        dm.Candidate("Marketing Mail", dm.combine(*(mail[n] for n in MARKETING_LINES if n in mail)) if mail else ([], []), "billion pieces",
                     graph_id=MAIL),
        dm.Candidate("Packages", d.series(PACKAGES, "Packages"), "billion pieces", graph_id=PACKAGES),
        dm.Candidate("Paying bills online", online, percent=True, graph_id=BILLS),
        dm.Candidate("Paying bills by mail", d.series(BILLS, "Mail"), percent=True, graph_id=BILLS),
        dm.Candidate("Households online", d.series(INTERNET, "With internet access"), percent=True, graph_id=INTERNET),
    ]
    crossed = dm.crossover(online, d.series(BILLS, "Mail"), year)
    extra = [dm.crossover_insight(f"Paying bills online overtook paying by mail in {crossed}.", crossed, BILLS)] if crossed else []
    return dm.insights(candidates, year, extra)


def _movers(every: Data, year: int) -> list[dm.Mover]:
    """Every Topics line counted in pieces, ranked by its change over WINDOW years."""
    lines = [(name, gid, view.indicator.title, series) for gid, view in every.views.items() if not view.indicator.percent
             for name, series in every.lines[gid].items()]
    return dm.movers(lines, year, WINDOW)


def _insights(d: Data, year: int) -> list:
    found = _insight_items(d, year)
    if not found:
        return [html.Div("What changed", className="dash-eyebrow"), html.P("Not enough years printed to compare yet.", className="guide-text")]
    items = [html.Li([html.Span(str(i + 1), className="dash-insight-n"), html.Span(item.text, className="dash-insight-text"),
                      dcc.Link("See the graph →", href=f"/topics/{item.graph_id}", className="dash-explore") if item.graph_id else None],
                     className="dash-insight") for i, item in enumerate(found)]
    return [html.Div([html.Span("What changed", className="dash-eyebrow"), html.Span(f"as of {year}", className="dash-insight-year")],
                     className="dash-insights-head"), html.Ol(items, className="dash-insight-list")]


# --- charts --------------------------------------------------------------------------------------------------------------------


def _style(fig: go.Figure, *, height: int, legend: bool = True) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=48, r=16, t=34 if legend else 10, b=36), hovermode="closest", bargap=0.18,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(size=11.5)) if legend else None,
                      showlegend=legend, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(showgrid=False, linecolor=BASELINE), yaxis=dict(gridcolor=GRID, zeroline=False))
    return fig


def mail_figure(d: Data, year: int, focus: Optional[str]) -> go.Figure:
    """Mail received by class, stacked, one bar per year in which every class was printed; the chosen year solid, a picked
    class (from the mix) kept bright while the others fade."""
    mail = d.lines.get(MAIL, {})
    years = [y for y in _years(d) if y <= year]
    if not years:
        return empty_figure("No mail figures have been printed for these years yet.")
    colors = color_map(list(mail))
    order = sorted(mail, key=lambda n: -dict(zip(*mail[n])).get(years[-1], 0))  # largest at the bottom
    fig = go.Figure()
    for name in order:
        values = dict(zip(*mail[name]))
        faded = focus is not None and focus != name
        fig.add_trace(go.Bar(
            x=years, y=[values.get(y) for y in years], name=name, marker=dict(
                color=colors[name], line=dict(color=SURFACE, width=2),  # the 2px surface gap between stacked fills
                opacity=[(0.18 if faded else 1.0) if y == years[-1] else (0.12 if faded else 0.55) for y in years]),
            hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.1f}} billion pieces<extra></extra>"))
    fig.update_layout(barmode="stack")
    _style(fig, height=360)
    return label_axes(fig, x_title="", y_title="Billions of pieces")


SHORT = {"Marketing Mail (commercial)": "Marketing (commercial)", "Marketing Mail (nonprofit)": "Marketing (nonprofit)"}


def mix_total(d: Data, year: int) -> str:
    """The line under the mix: the total it's a share of."""
    point = dm.value_at(_total(d), year)
    return f"Total: {point[1]:.1f} billion pieces received in {point[0]}." if point else ""


def mix_figure(d: Data, year: int, focus: Optional[str]) -> go.Figure:
    """The chosen year's classes as ranked horizontal bars (largest first), each labelled with its amount and share."""
    mail = d.lines.get(MAIL, {})
    point = dm.value_at(_total(d), year)
    if point is None:
        return empty_figure("No mail figures for this year.")
    at = point[0]
    parts = sorted(((n, dict(zip(*s)).get(at)) for n, s in mail.items()), key=lambda p: (p[1] or 0))
    parts = [p for p in parts if p[1] is not None]
    total = sum(v for _, v in parts) or 1
    colors = color_map(list(mail))
    fig = go.Figure(go.Bar(
        x=[v for _, v in parts], y=[SHORT.get(n, n) for n, _ in parts], orientation="h", customdata=[n for n, _ in parts],
        marker=dict(color=[colors[n] for n, _ in parts], cornerradius=4,
                    opacity=[1.0 if focus in (None, n) else 0.25 for n, _ in parts]),
        text=[f"{v:.1f} bn · {100 * v / total:.0f}%" for _, v in parts], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=12),
        hovertemplate=f"<b>%{{customdata}}</b><br>{at}: %{{x:.1f}} billion pieces<extra></extra>"))
    _style(fig, height=330, legend=False)
    fig.update_layout(margin=dict(l=8, r=8, t=8, b=8), xaxis=dict(showgrid=False, showticklabels=False, title=None, zeroline=False),
                      yaxis=dict(showgrid=False, automargin=True, ticks=""), bargap=0.35)
    fig.update_xaxes(range=[0, max(v for _, v in parts) * 1.75])  # room for "41.1 bn · 44%" outside the longest bar
    return fig


def bills_figure(d: Data, year: int) -> go.Figure:
    """Each bill-payment method's share by year, stacked to 100 (in person and phone folded together: six parts)."""
    bills = d.lines.get(BILLS, {})
    if not bills:
        return empty_figure("How bills get paid hasn't been published yet.")
    parts: dict[str, dict[int, float]] = {}
    for name, (ys, vs) in bills.items():
        folded = FOLD_BILLS.get(name, name)
        for y, v in zip(ys, vs):
            if y <= year:
                parts.setdefault(folded, {})[y] = parts.get(folded, {}).get(y, 0) + v
    years = sorted({y for p in parts.values() for y in p})
    colors = color_map(list(parts))
    order = sorted(parts, key=lambda n: -parts[n].get(years[-1], 0))
    fig = go.Figure([go.Bar(x=years, y=[parts[n].get(y) for y in years], name=BILL_NAMES.get(n, n), marker=dict(color=colors[n], line=dict(color=SURFACE, width=1.5)),
                            hovertemplate=f"<b>{n}</b><br>%{{x}}: %{{y:.0f}}% of payments<extra></extra>") for n in order])
    fig.update_layout(barmode="stack")
    _style(fig, height=400)
    label_axes(fig, x_title="", y_title="% of payments", suffix="%")
    fig.update_layout(legend=dict(font=dict(size=10.5), title=None), margin=dict(t=64))
    return fig


def index_figure(d: Data, year: int) -> go.Figure:
    """First-Class Mail and packages, both 100 in the first year printed for both, labelled at their ends."""
    letters, packages = d.series(MAIL, "First-Class Mail"), d.series(PACKAGES, "Packages")
    shared = sorted(set(letters[0]) & set(packages[0]))
    if not shared or shared[0] > year:
        return empty_figure("Not enough years printed for both yet.")
    base = shared[0]
    fig = go.Figure()
    ends = []
    for name, series, color in (("First-Class Mail", letters, SERIES[0]), ("Packages", packages, SERIES[1])):
        xs, ys = dm.years_upto(dm.indexed(series, base), year)
        fig.add_trace(go.Scatter(x=xs, y=ys, name=name, mode="lines+markers", line=dict(color=color, width=2.5),
                                 marker=dict(size=8, line=dict(color=SURFACE, width=2)),
                                 hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.0f}} (100 = {base})<extra></extra>"))
        if xs:
            ends.append((name, xs[-1], ys[-1], color))
    fig.add_hline(y=100, line=dict(color=BASELINE, width=1, dash="dot"))
    _style(fig, height=300)
    end_labels(fig, ends)
    fit_axes(fig, "y", pad=0.08)
    label_axes(fig, x_title="", y_title=f"Index (100 = {base})")
    fig.update_layout(height=400, margin=dict(r=112), xaxis=dict(nticks=4, tickangle=0), legend=dict(title=None))
    return fig


def movers_list(every: Data, year: int) -> html.Div:
    """The biggest rises and falls over WINDOW years across every Topics line counted in pieces (not shares): a ranked list
    (the dataviz "meter list") with each line's name and graph, a bar growing right (blue) or left (amber) from a centre line,
    and its signed change; each row opens its Topics graph."""
    ranked = _movers(every, year)
    risers = [m for m in ranked[:MOVERS_EACH] if m.pct > 0]
    fallers = [m for m in reversed(ranked[-MOVERS_EACH:]) if m.pct < 0 and m not in risers]
    if not (risers or fallers):
        return html.P(f"Not enough years printed to compare over {WINDOW} years yet.", className="guide-text")
    widest = max(abs(m.pct) for m in risers + fallers) or 1

    def row(m: dm.Mover) -> html.Li:
        """One line: its name and graph, a bar from the centre (right for a rise, left for a fall) and its change; a link."""
        half = 50 * abs(m.pct) / widest
        bar = {"width": f"{half:.1f}%", "background": RISE if m.pct > 0 else FALL, **({"left": "50%"} if m.pct > 0 else {"right": "50%"})}
        return html.Li(dcc.Link([
            html.Div([html.Span(m.name, className="mv-name"), html.Span(m.graph_title, className="mv-graph")], className="mv-label"),
            html.Div(html.Span(className="mv-bar", style=bar), className="mv-track"),
            html.Span(f"{m.pct:+.0f}%", className="mv-value"),
        ], href=f"/topics/{m.graph_id}", className="mv-row",
           title=f"{m.name} ({m.graph_title}): {m.start:,.1f} in {m.start_year} to {m.end:,.1f} in {m.end_year}"))

    return html.Div([
        html.Div("▲ Rising", className="mv-head mv-head-up") if risers else None, html.Ol([row(m) for m in risers], className="mv-list"),
        html.Div("▼ Falling", className="mv-head mv-head-down") if fallers else None, html.Ol([row(m) for m in fallers], className="mv-list"),
    ])


def _sources(d: Data) -> html.Div:
    seen, srcs = set(), []
    for view in d.views.values():
        for s in view.sources:
            if s.table_id not in seen:
                seen.add(s.table_id)
                srcs.append(s)
    return source_line(srcs, source_library().available(), "each graph's Topics page")


def summary(repo: AnalyticsRepository, year: Optional[int] = None) -> str:
    """The dashboard as plain text (the tiles, what changed, the biggest risers and fallers), for the AI pop-up: explain mode
    answers from it and checks its numbers against it. `year` defaults to the latest."""
    d = _data(repo)
    picked = _year(year, _years(d))
    if picked is None:
        return "The Dashboard has no household mail figures yet."
    out = [f"Dashboard as of {picked} (each figure names its own year: reports skip some years)."]
    for label, series, unit, percent, _graph in _tile_specs(d):
        t = dm.tile(series, picked, percent)
        if t.value is None:
            continue
        parts = [f"{dm.compact(t.value, percent)} {unit} in {t.year}"]
        if t.delta is not None:
            parts.append(f"{dm.signed(t.delta, percent)} vs {t.previous_year}")
        if t.since is not None and t.first_year != t.year:
            parts.append(f"{dm.signed(t.since, percent)} since {t.first_year}")
        out.append(f"- {label}: " + "; ".join(parts))
    found = _insight_items(d, picked)
    if found:
        out.append("What changed: " + " ".join(i.text for i in found))
    ranked = _movers(_data(repo, every=True), picked)
    describe = lambda m: f"{m.name} ({m.graph_title}) {m.pct:+.0f}% from {m.start_year} to {m.end_year}"  # noqa: E731
    rise = [describe(m) for m in ranked[:MOVERS_EACH] if m.pct > 0]
    fall = [describe(m) for m in reversed(ranked[-MOVERS_EACH:]) if m.pct < 0]
    if rise or fall:
        out.append(f"Biggest risers over {WINDOW} years: {'; '.join(rise) or 'none'}. Biggest fallers: {'; '.join(fall) or 'none'}.")
    return "\n".join(out)


# --- callbacks -------------------------------------------------------------------------------------------------------------------


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Fill the cache with the dashboard's graphs (and every graph, for the risers and fallers)."""
    _data(repo, every=True)


def _year(value, years: list[int]) -> Optional[int]:
    """The picked year (from the browser): one of `years`, else the latest."""
    return value if isinstance(value, int) and value in years else (years[-1] if years else None)


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the year picker, the tiles and insights, the charts and the class picked in the mix."""

    @app.callback(Output("dash-year", "options"), Output("dash-year", "value"), *STATE_INPUTS, State("dash-year", "value"))
    def years(_filters, _refresh, current):
        """Data refreshed -> the years that can be picked (the years every mail class was printed), keeping the current one."""
        found = _years(_data(repo))
        return [{"label": str(y), "value": y} for y in reversed(found)], _year(current, found)

    @app.callback(
        Output("dash-asof", "children"),
        Output("dash-tiles", "children"),
        Output("dash-insights", "children"),
        Output("dash-mix", "figure"),
        Output("dash-mix-total", "children"),
        Output("dash-bills", "figure"),
        Output("dash-index", "figure"),
        Output("dash-movers", "children"),
        Output("dash-sources", "children"),
        Input("dash-year", "value"),
        Input("dash-focus", "data"),
        *STATE_INPUTS,
    )
    def board(year, focus, _filters, _refresh):
        """Year picked (or data refreshed) -> the tiles, what changed and the charts; a picked class -> the mix's highlight."""
        d = _data(repo)
        picked = _year(year, _years(d))
        if picked is None:
            empty = empty_figure("No household mail figures have been published yet.")
            return "No data yet", [], None, empty, "", empty, empty, None, None
        focus = focus if isinstance(focus, str) and focus in d.lines.get(MAIL, {}) else None
        span = _years(d)
        asof = [html.Strong(f"As of {picked}"), f" · {len(span)} years printed, {span[0]}–{span[-1]} · the Household Diary Study"]
        return (asof, _tiles(d, picked), _insights(d, picked), mix_figure(d, picked, focus), mix_total(d, picked), bills_figure(d, picked),
                index_figure(d, picked), movers_list(_data(repo, every=True), picked), _sources(d))

    @app.callback(Output("dash-mail", "figure"), Input("dash-year", "value"), Input("dash-focus", "data"), *STATE_INPUTS)
    def mail(year, focus, _filters, _refresh):
        """Year picked, or a class picked in the mix -> the stacked bars."""
        d = _data(repo)
        picked = _year(year, _years(d))
        if picked is None:
            return empty_figure("No household mail figures have been published yet.")
        return mail_figure(d, picked, focus if isinstance(focus, str) and focus in d.lines.get(MAIL, {}) else None)

    @app.callback(Output("dash-focus", "data"), Input("dash-mix", "clickData"), State("dash-focus", "data"), prevent_initial_call=True)
    def pick(click, focus):
        """A class clicked in the mix -> it's picked out in the stacked bars; clicking it again shows them all."""
        try:
            name = click["points"][0]["customdata"]
        except (TypeError, KeyError, IndexError):
            return no_update
        if not isinstance(name, str):
            return no_update
        return None if name == focus else name
