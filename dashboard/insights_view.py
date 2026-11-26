"""Trends → Insights: the market-movers view of every series (models/insights.py), and Trends → All series, the ranked list.

When a new data version is live, the scan runs in the background (the status line says how far it got and polls until it's
done; the previous version's insights stay on screen meanwhile). The Insights tab then shows one line of controls (rank by
move, surprise against the forecast or change in the outlook; rises, falls or both; every table or Topics only; what to
include; words to look for), a colour key, a ticker of the biggest moves, the top movers as cards (sparkline with next year's
forecast and its likely range), and five graphs: the biggest rises and falls, how everything moved, which sections moved,
whether the forecast saw each move coming, and the biggest Topics movers with their forecasts. The All series tab lists every
ranked series as a table, following the same controls. Each card, ticker item and row opens the series: a table row in
Trends' Over time tab (table, column and row picked), a Topics line on its graph's page.

Colour (COLOURS, explained by the key here and on the About tab): green for a rise, red for a fall (always with an arrow
or sign, and on opposite sides of zero, so direction never rests on colour alone), blue for forecasts and their likely
range, amber for a change to check first, purple for numbers carried over from an older table, grey for no change.

Callbacks (registered by pages/trends.py through the page's own gated app; Input -> what changes): the poll or a refresh ->
the scan started if needed, the status line, whether polling continues, and which scan is shown; that scan or any control ->
the summary, ticker, cards and graphs (Insights) and the table and its note (All series).
"""
from __future__ import annotations

from collections import Counter

import plotly.graph_objects as go
from dash import Dash, Input, Output, State, dcc, html, no_update
from plotly.subplots import make_subplots

from dashboard import sparkline
from dashboard.components import LARGE_TABLE_PAGE, callout, data_table, graph, panel
from dashboard.state import STATE_INPUTS, insights
from dashboard.theme import BASELINE, CRITICAL, GOOD, GRID, INK, NEUTRAL, SERIES, empty_figure
from models import insights as ins

CARDS = 8           # top movers shown as cards (half rises, half falls when both are asked for)
TICKER = 24         # moves in the ticker
BARS = 10           # rises and falls in the biggest-movers graph (each)
POINTS = 150        # series in the forecast scatter
SECTIONS = 12       # sections in the sections graph
TOPIC_PANELS = 4    # Topics lines in the small multiples
TABLE_ROWS = 2000   # rows sent to the table (it pages in the browser)
POLL_MS = 3000
CLIP = 150.0        # percentages beyond this are drawn at the edge (the hover says the real figure)

# The Insights colours: marks use the full colour; text uses the darker ink of the same hue so it stays legible.
COLOURS = {
    "rise": {"mark": GOOD, "text": "#0f7b2e", "label": "Rose", "symbol": "▲",
             "meaning": "The newest figure is higher than the one before it (or above its forecast, or the outlook went up)."},
    "fall": {"mark": CRITICAL, "text": "#b7262e", "label": "Fell", "symbol": "▼",
             "meaning": "The newest figure is lower than the one before it (or below its forecast, or the outlook went down)."},
    "forecast": {"mark": SERIES[0], "text": SERIES[0], "label": "Forecast", "symbol": "●",
                 "meaning": "Next year's forecast and the range it's 80% likely to fall within (the dashed step and whisker on a card)."},
    "check": {"mark": SERIES[3], "text": "#8a5e00", "label": "Check first", "symbol": "⚑",
              "meaning": "A change that usually means a printing problem: a tenfold jump, a count that turned negative, or a tiny base."},
    "carried": {"mark": SERIES[6], "text": "#5d43a8", "label": "Carried over", "symbol": "◆",
                "meaning": "The newest years were carried over from an older table that the FY2024/FY2025 reports renamed or re-measured."},
    "flat": {"mark": NEUTRAL, "text": "#626a79", "label": "No change", "symbol": "■",
             "meaning": "No change, a series that stopped years ago, or the history behind a figure."},
}
RANK_SHORT = {"move": "Move since the previous figure", "surprise": "Surprise against the forecast", "revision": "Change in the outlook"}
INCLUDE = {"latest": "Newest year only", "flagged": "Changes to check", "stale": "Series that stopped"}


def _tone(change: float) -> str:
    return "rise" if change > 0 else "fall" if change < 0 else "flat"


def _signed(change: float) -> str:
    return ("▲ +" if change > 0 else "▼ −" if change < 0 else "■ ") + f"{abs(change):.1f}%"


def key_chips(only: tuple = ("rise", "fall", "forecast", "check", "carried", "flat")) -> html.Div:
    """The colour key as a row of small chips (beside the controls; the About tab has the full key)."""
    return html.Div([html.Span([html.Span(COLOURS[k]["symbol"], className=f"key-swatch tone-{k}", **{"aria-hidden": "true"}),
                                COLOURS[k]["label"]], className="key-chip", title=COLOURS[k]["meaning"]) for k in only],
                    className="ins-key", **{"aria-label": "Colour key"})


def colour_key() -> html.Ul:
    """The full colour key for the About tab: each colour, its symbol and what it means."""
    return html.Ul([html.Li([html.Span(c["symbol"], className=f"key-swatch tone-{k}", **{"aria-hidden": "true"}),
                             html.Strong(c["label"]), html.Span(f" — {c['meaning']}")], className="key-row") for k, c in COLOURS.items()]
                   + [html.Li("Green and red always come with an arrow or a sign (▲ +, ▼ −), and rises and falls sit on opposite sides of "
                              "the zero line, so the direction can be read without telling the colours apart.", className="key-row key-note")],
                   className="ins-colour-key")


def _field(label: str, control, cls: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label", htmlFor=control.id), control], className=f"ins-field {cls}".strip())


def tab() -> list:
    """The Insights tab's contents."""
    controls = html.Div([
        _field("Rank by", dcc.Dropdown(id="ins-by", options=[{"label": v, "value": k} for k, v in RANK_SHORT.items()], value="move",
                                       clearable=False, searchable=False), "ins-wide"),
        _field("Show", dcc.Dropdown(id="ins-dir", options=[{"label": v, "value": k} for k, v in ins.DIRECTIONS.items()], value="both",
                                    clearable=False, searchable=False)),
        _field("From", dcc.Dropdown(id="ins-scope", options=[{"label": v, "value": k} for k, v in ins.SCOPES.items()], value="all",
                                    clearable=False, searchable=False)),
        _field("Include", dcc.Dropdown(id="ins-opts", options=[{"label": v, "value": k} for k, v in INCLUDE.items()], value=["latest"],
                                       multi=True, searchable=False, placeholder="Every year"), "ins-wide"),
        _field("Look for", dcc.Input(id="ins-q", type="search", debounce=True, placeholder="Words in a table, row or column",
                                     className="text-input", maxLength=120), "ins-grow"),
    ], className="card ins-controls")
    return [
        html.Div(id="ins-status"),
        dcc.Interval(id="ins-poll", interval=POLL_MS, disabled=False),
        dcc.Store(id="ins-version"),
        controls,
        html.Div([html.Div(id="ins-summary"), key_chips()], className="ins-summary-row"),
        html.Div(id="ins-ticker", className="ins-ticker", **{"aria-label": "Biggest moves"}),
        html.Div(id="ins-cards", className="ins-cards"),
        html.Div([
            panel("Biggest rises and falls", graph("ins-g-movers", height=470), class_name="ins-g-wide",
                  subtitle="The ten largest rises (right, green) and falls (left, red) for the choices above. Hover for the figures."),
            panel("How everything moved", graph("ins-g-spread", height=470), class_name="ins-g-narrow",
                  subtitle="How many series changed by how much: falls on the left, rises on the right."),
        ], className="ins-graphs"),
        html.Div([
            panel("Which sections moved", graph("ins-g-sections", height=420),
                  subtitle="For each section of the reports, how many series fell (left) and rose (right)."),
            panel("Did the forecast see it coming?", graph("ins-g-surprise", height=420),
                  subtitle="Each point is one series: how far it moved (across) and how far it landed from the forecast fitted to the "
                           "years before it (up and down). Points near the zero line moved as forecast; far from it, they surprised."),
        ], className="ins-graphs ins-graphs-even"),
        panel("The biggest Topics movers, with next year's forecast", graph("ins-g-topics", height=300),
              subtitle="The Topics graph lines that moved most: their history (grey), the newest figure (green up, red down) and next "
                       "year's forecast with its likely range (blue)."),
    ]


def table_tab() -> list:
    """The All series tab: every ranked series, following the Insights tab's choices."""
    tbl = data_table("ins-table", page_size=LARGE_TABLE_PAGE)
    tbl.style_data_conditional = [
        {"if": {"filter_query": "{change} > 0", "column_id": "change"}, "color": COLOURS["rise"]["text"], "fontWeight": 700},
        {"if": {"filter_query": "{change} < 0", "column_id": "change"}, "color": COLOURS["fall"]["text"], "fontWeight": 700},
        {"if": {"filter_query": '{flags} contains "check"', "column_id": "flags"}, "color": COLOURS["check"]["text"]},
        {"if": {"filter_query": '{flags} contains "carried"', "column_id": "flags"}, "color": COLOURS["carried"]["text"]},
    ]
    return [
        html.Div(id="ins-table-note"),
        panel("Every series, ranked", tbl,
              subtitle="Every table's rows and columns and every Topics line, largest change first (green up, red down). Select a series "
                       "to open it; select a column heading to sort."),
    ]


def _round(v):
    """A value as the reports print them: one decimal (forecasts come out with many)."""
    return None if v is None else round(float(v), 1)


def _fmt(v) -> str:
    if v is None:
        return ""
    return f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"


def _change(row: dict, by: str) -> float:
    return {"move": row.get("move_pct"), "surprise": row.get("surprise_pct"), "revision": row.get("revision_pct")}.get(by) or 0.0


def _short(row: dict, width: int = 46) -> str:
    text = f"{row.get('series')} · {row.get('title')}"
    return text if len(text) <= width else text[: width - 1] + "…"


# --- the ticker and cards ------------------------------------------------------------------------------------------------------


def ticker(rows: list[dict], by: str) -> list:
    """The ticker strip: the biggest moves, each a link, repeated once so it can scroll without a gap."""
    items = []
    for row in rows[:TICKER]:
        change = _change(row, by)
        items.append(dcc.Link([html.Span(_signed(change), className=f"tick-chip tone-{_tone(change)}"),
                               html.Span(f" {row.get('series')}", className="tick-name"), html.Span(f" · {row.get('title')}", className="tick-title")],
                              href=row["href"], className="tick", title=ins.headline(row, by)))
    if not items:
        return []
    return [html.Div(items + [html.Span(i.children, className="tick", **{"aria-hidden": "true"}) for i in items], className="ticker-track")]


def card(row: dict, by: str) -> dcc.Link:
    """One mover: its change, name and table, a sparkline with next year's forecast and likely range, and its notes."""
    change = _change(row, by)
    tone = _tone(change)
    ahead = (row["next_year"], row["next"], row["next_low"], row["next_high"]) if row.get("next") is not None else None
    marks = [html.Span(m, className="ins-flag tone-check" if m == "check" else "ins-flag tone-flat", title=ins.FLAGS.get(m, ""))
             for m in row.get("flags") or []]
    if row.get("linked"):
        marks.append(html.Span("carried over", className="ins-flag tone-carried",
                               title="Its newest years were carried over from an older table (renamed or converted)."))
    outlook = (f"{row['next_year']} forecast {_fmt(row['next'])} ({row['outlook_pct']:+.1f}%)"
               if row.get("next") is not None and row.get("outlook_pct") is not None else "Too few years for a forecast")
    return dcc.Link([
        html.Div([html.Span(_signed(change), className=f"ins-big tone-{tone}"),
                  html.Span("Topics" if row.get("kind") == "topic" else (f"Table {row['table_number']}" if row.get("table_number") else "Table"),
                            className="ins-kind")], className="ins-card-top"),
        html.Div(row.get("series"), className="ins-card-name", title=row.get("series")),
        html.Div(row.get("title"), className="ins-card-title", title=row.get("title")),
        html.Img(src=sparkline.outlook(row.get("years") or [], row.get("values") or [], ahead=ahead, accent=COLOURS[tone]["mark"],
                                       forecast=COLOURS["forecast"]["mark"]), className="ins-spark", alt=""),
        html.Div(ins.headline(row, by).split(": ", 1)[-1], className="ins-card-line"),
        html.Div(outlook, className="ins-card-outlook"),
        html.Div(marks, className="ins-flags") if marks else None,
    ], href=row["href"], className=f"card ins-card tone-{tone}", title=ins.headline(row, by))


# --- the graphs ------------------------------------------------------------------------------------------------------------


def _layout(fig: go.Figure, height: int, **extra) -> go.Figure:
    settings = dict(height=height, margin=dict(l=8, r=12, t=8, b=36), showlegend=False, hovermode="closest",
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", bargap=0.25)
    fig.update_layout(**{**settings, **extra})
    return fig


def movers_figure(rows: list[dict], by: str) -> go.Figure:
    """The BARS largest rises and falls as diverging horizontal bars (falls left in red, rises right in green), each labelled
    with its signed change."""
    rises = [r for r in rows if _change(r, by) > 0][:BARS]
    falls = [r for r in rows if _change(r, by) < 0][:BARS]
    picked = sorted(rises + falls, key=lambda r: _change(r, by))
    if not picked:
        return empty_figure("Nothing moved for these choices.")
    xs = [max(-CLIP, min(CLIP, _change(r, by))) for r in picked]
    fig = go.Figure(go.Bar(
        x=xs, y=[_short(r) for r in picked], orientation="h", customdata=[ins.headline(r, by) for r in picked],
        marker=dict(color=[COLOURS[_tone(_change(r, by))]["mark"] for r in picked], cornerradius=4),
        text=[("+" if _change(r, by) > 0 else "−") + f"{abs(_change(r, by)):.0f}%" for r in picked], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=11.5), hovertemplate="%{customdata}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=BASELINE, width=1))
    widest = max(abs(x) for x in xs) or 1
    return _layout(fig, 470, xaxis=dict(range=[-widest * 1.3, widest * 1.3], ticksuffix="%", gridcolor=GRID, zeroline=False),
                   yaxis=dict(automargin=True, tickfont=dict(size=11.5)))


SPREAD_BINS = [(-1e9, -50, "−50% or more"), (-50, -25, "−25 to −50%"), (-25, -10, "−10 to −25%"), (-10, -2, "−2 to −10%"),
               (-2, 2.0000001, "Within 2%"), (2.0000001, 10, "+2 to +10%"), (10, 25, "+10 to +25%"), (25, 50, "+25 to +50%"), (50, 1e9, "+50% or more")]


def spread_figure(rows: list[dict], by: str) -> go.Figure:
    """How many series changed by how much: bands of change, falls (red) left of the middle, rises (green) right."""
    counts = Counter()
    for r in rows:
        c = _change(r, by)
        label = next((lab for lo, hi, lab in SPREAD_BINS if lo <= c < hi), None)
        if label:
            counts[label] += 1
    if not counts:
        return empty_figure("Nothing moved for these choices.")
    labels = [b[2] for b in SPREAD_BINS]
    colours = [COLOURS["fall"]["mark"]] * 4 + [COLOURS["flat"]["mark"]] + [COLOURS["rise"]["mark"]] * 4
    fig = go.Figure(go.Bar(x=labels, y=[counts.get(lab, 0) for lab in labels], marker=dict(color=colours, cornerradius=4),
                           text=[f"{counts.get(lab, 0):,}" for lab in labels], textposition="outside", cliponaxis=False,
                           textfont=dict(color=INK, size=11), hovertemplate="%{x}: %{y:,} series<extra></extra>"))
    return _layout(fig, 470, xaxis=dict(tickangle=-40, tickfont=dict(size=11)), yaxis=dict(gridcolor=GRID, title="Series"))


def sections_figure(rows: list[dict], by: str) -> go.Figure:
    """For each section of the reports, how many series fell (left, red) and rose (right, green): the SECTIONS busiest."""
    up, down = Counter(), Counter()
    for r in rows:
        c, section = _change(r, by), r.get("section") or ("Topics" if r.get("kind") == "topic" else "Other")
        if c > 0:
            up[section] += 1
        elif c < 0:
            down[section] += 1
    busiest = sorted(set(up) | set(down), key=lambda s: up[s] + down[s], reverse=True)[:SECTIONS]
    if not busiest:
        return empty_figure("Nothing moved for these choices.")
    busiest = list(reversed(busiest))  # the busiest on top
    fig = go.Figure([
        go.Bar(y=busiest, x=[-down[s] for s in busiest], orientation="h", name="Fell", marker=dict(color=COLOURS["fall"]["mark"], cornerradius=4),
               customdata=[down[s] for s in busiest], hovertemplate="%{y}: %{customdata:,} fell<extra></extra>"),
        go.Bar(y=busiest, x=[up[s] for s in busiest], orientation="h", name="Rose", marker=dict(color=COLOURS["rise"]["mark"], cornerradius=4),
               hovertemplate="%{y}: %{x:,} rose<extra></extra>"),
    ])
    fig.add_vline(x=0, line=dict(color=BASELINE, width=1))
    widest = max([down[s] for s in busiest] + [up[s] for s in busiest]) or 1
    half = max(widest // 2, 1)
    fig.update_layout(barmode="relative")
    return _layout(fig, 420, xaxis=dict(range=[-widest * 1.1, widest * 1.1], gridcolor=GRID, title="◀ fell · series · rose ▶",
                                        tickvals=[-widest, -half, 0, half, widest],
                                        ticktext=[f"{widest:,}", f"{half:,}", "0", f"{half:,}", f"{widest:,}"]),
                   yaxis=dict(automargin=True, tickfont=dict(size=11.5)))


def surprise_figure(rows: list[dict], by: str) -> go.Figure:
    """The POINTS biggest movers that had a forecast: their move (across) against how far they landed from it (up), green
    triangles up for rises, red triangles down for falls."""
    points = [r for r in rows if r.get("surprise_pct") is not None and r.get("move_pct") is not None][:POINTS]
    if not points:
        return empty_figure("None of these series has enough years for a forecast.")
    fig = go.Figure()
    for tone, symbol in (("rise", "triangle-up"), ("fall", "triangle-down")):
        part = [r for r in points if (r["move_pct"] > 0) == (tone == "rise")]
        if not part:
            continue
        fig.add_trace(go.Scatter(
            x=[max(-CLIP, min(CLIP, r["move_pct"])) for r in part], y=[max(-CLIP, min(CLIP, r["surprise_pct"])) for r in part], mode="markers",
            name=COLOURS[tone]["label"], marker=dict(symbol=symbol, size=10, color=COLOURS[tone]["mark"], opacity=0.85,
                                                     line=dict(color="#ffffff", width=1.5)),
            customdata=[ins.headline(r, "surprise") for r in part], hovertemplate="%{customdata}<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=BASELINE, width=1))
    fig.add_vline(x=0, line=dict(color=BASELINE, width=1))
    return _layout(fig, 420, xaxis=dict(title="Move since the previous figure", ticksuffix="%", gridcolor=GRID, zeroline=False),
                   yaxis=dict(title="Against the forecast", ticksuffix="%", gridcolor=GRID, zeroline=False))


def topics_figure(rows: list[dict], by: str) -> go.Figure:
    """Small multiples of the TOPIC_PANELS biggest-moving Topics lines: history in grey, the newest figure in its direction's
    colour, next year's forecast in blue with its likely range."""
    picked = [r for r in rows if r.get("kind") == "topic"][:TOPIC_PANELS]
    if not picked:
        return empty_figure("No Topics graph line moved for these choices.")
    fig = make_subplots(rows=1, cols=len(picked), subplot_titles=[_short(r, 40) for r in picked], horizontal_spacing=0.06)
    for i, r in enumerate(picked, start=1):
        tone = _tone(_change(r, by))
        xs, ys = r.get("years") or [], r.get("values") or []
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=COLOURS["flat"]["mark"], width=2),
                                 hovertemplate="%{x}: %{y:,.1f}<extra></extra>"), row=1, col=i)
        if xs:
            fig.add_trace(go.Scatter(x=[xs[-1]], y=[ys[-1]], mode="markers",
                                     marker=dict(size=10, color=COLOURS[tone]["mark"], symbol="triangle-up" if tone == "rise" else "triangle-down",
                                                 line=dict(color="#ffffff", width=1.5)),
                                     hovertemplate=f"{ins.headline(r, by)}<extra></extra>"), row=1, col=i)
        if xs and r.get("next") is not None:
            fig.add_trace(go.Scatter(x=[xs[-1], r["next_year"]], y=[ys[-1], r["next"]], mode="lines+markers",
                                     line=dict(color=COLOURS["forecast"]["mark"], width=2, dash="dash"),
                                     marker=dict(size=[0, 8], color=COLOURS["forecast"]["mark"]),
                                     error_y=dict(type="data", array=[0, r["next_high"] - r["next"]], arrayminus=[0, r["next"] - r["next_low"]],
                                                  color=COLOURS["forecast"]["mark"], thickness=2, width=4),
                                     hovertemplate=f"{r['next_year']} forecast: %{{y:,.1f}}<extra></extra>"), row=1, col=i)
    fig.update_annotations(font=dict(size=12, color=INK))
    fig.update_xaxes(showgrid=False, nticks=4)
    fig.update_yaxes(gridcolor=GRID)
    return _layout(fig, 300, margin=dict(l=8, r=12, t=34, b=28))


# --- the table ------------------------------------------------------------------------------------------------------------------


def table(rows: list[dict], by: str) -> tuple[list[dict], list[dict]]:
    """Every ranked series as table records (the series a markdown link that opens it)."""
    out = []
    for row in rows[:TABLE_ROWS]:
        name = str(row.get("series") or "").replace("[", "(").replace("]", ")")
        out.append({
            "series": f"[{name}]({row['href']})", "table": row.get("title"), "section": row.get("section") or "",
            "number": row.get("table_number") or ("Topics" if row.get("kind") == "topic" else ""),
            "measure": row.get("measure") or "", "change": round(_change(row, by), 1), "last": _round(row.get("last")), "last_year": row.get("last_year"),
            "prev": _round(row.get("prev")), "prev_year": row.get("prev_year"), "expected": _round(row.get("expected")),
            "next": _round(row.get("next")), "flags": ", ".join(row.get("flags") or []) + (" carried over" if row.get("linked") else ""),
        })
    label = {"move": "Change (%)", "surprise": "Against the forecast (%)", "revision": "Outlook change (%)"}[by]
    cols = [{"name": "Series", "id": "series", "presentation": "markdown"}, {"name": "Table", "id": "table"}, {"name": "Section", "id": "section"},
            {"name": "No.", "id": "number"}, {"name": "Column", "id": "measure"}, {"name": label, "id": "change", "type": "numeric"},
            {"name": "Newest", "id": "last", "type": "numeric"}, {"name": "Year", "id": "last_year", "type": "numeric"},
            {"name": "Before", "id": "prev", "type": "numeric"}, {"name": "Year ", "id": "prev_year", "type": "numeric"},
            {"name": "Forecast expected", "id": "expected", "type": "numeric"}, {"name": "Next year's forecast", "id": "next", "type": "numeric"},
            {"name": "Notes", "id": "flags"}]
    return out, cols


# --- callbacks ---------------------------------------------------------------------------------------------------------------


def _choices(by, direction, scope, opts, query) -> tuple[str, str, str, list, str]:
    """The controls' values, checked (they come from the browser)."""
    by = by if isinstance(by, str) and by in ins.RANKINGS else "move"
    direction = direction if isinstance(direction, str) and direction in ins.DIRECTIONS else "both"
    scope = scope if isinstance(scope, str) and scope in ins.SCOPES else "all"
    opts = [o for o in opts if isinstance(o, str) and o in INCLUDE] if isinstance(opts, list) else []
    return by, direction, scope, opts, query if isinstance(query, str) else ""


def _ranked(found, by, direction, scope, opts, query) -> list[dict]:
    return ins.rank(found.rows, by=by, direction=direction, scope=scope, flagged="flagged" in opts, stale="stale" in opts,
                    query=query, latest_only="latest" in opts, newest_year=found.newest_year)


CONTROLS = [Input("ins-version", "data"), Input("ins-by", "value"), Input("ins-dir", "value"), Input("ins-scope", "value"),
            Input("ins-opts", "value"), Input("ins-q", "value")]


def register(app: Dash, repo) -> None:
    """The Insights and All series tabs' callbacks (`app` is the page's permission-gated app)."""

    @app.callback(Output("ins-status", "children"), Output("ins-poll", "disabled"), Output("ins-version", "data"),
                  Input("ins-poll", "n_intervals"), *STATE_INPUTS, State("ins-version", "data"))
    def status(_n, _filters, _refresh, shown):
        """Poll or refresh -> the live version scanned if it wasn't (in the background), where the scan is, and which scan to show."""
        service = insights()
        service.ensure()
        state, found, live = service.state, service.latest(), service.version()
        if state.running:
            done = f"{state.done:,} of {state.total:,} series" if state.total else "starting"
            text = (f"Working out the insights for data version {live} ({done})… "
                    + (f"Showing version {found.version}'s until it's done." if found else "They'll appear here when it's done."))
            message = callout(text)
        elif state.error and not found:
            message = callout(f"The insights couldn't be worked out: {state.error}", tone="warn")
        elif found is None:
            message = callout("No insights yet.")
        else:
            prev = f", compared with version {found.previous_version}'s" if found.previous_version else ""
            message = html.Div(f"Insights for data version {found.version}: {len(found.rows):,} series scanned on {found.generated_at} "
                               f"(newest data {found.newest_year}{prev}).", className="ins-meta")
        version = found.version if found else None
        return message, not state.running, version if version != shown else no_update

    @app.callback(
        Output("ins-summary", "children"),
        Output("ins-ticker", "children"),
        Output("ins-cards", "children"),
        Output("ins-g-movers", "figure"),
        Output("ins-g-spread", "figure"),
        Output("ins-g-sections", "figure"),
        Output("ins-g-surprise", "figure"),
        Output("ins-g-topics", "figure"),
        *CONTROLS,
    )
    def show(_version, by, direction, scope, opts, query):
        """The scan shown, or a control -> the summary, ticker, top movers and the five graphs."""
        empty = empty_figure("No insights yet.")
        found = insights().latest()
        if found is None:
            return None, [], [], empty, empty, empty, empty, empty
        by, direction, scope, opts, query = _choices(by, direction, scope, opts, query)
        if by == "revision" and not found.previous_version:
            note = callout("The change in the outlook needs an earlier version's insights to compare with. It appears after the next data "
                           "version is published.")
            return note, [], [], empty, empty, empty, empty, empty
        rows = _ranked(found, by, direction, scope, opts, query)
        if not rows:
            nothing = empty_figure("Nothing matches these choices.")
            return callout("Nothing matches these choices."), [], [], nothing, nothing, nothing, nothing, nothing
        if direction not in ("up", "down"):
            rises = [r for r in rows if _change(r, by) > 0][:CARDS // 2]
            falls = [r for r in rows if _change(r, by) < 0][:CARDS // 2]
            top = sorted(rises + falls, key=lambda r: -abs(_change(r, by)))
        else:
            top = rows[:CARDS]
        up = sum(1 for r in rows if _change(r, by) > 0)
        down = sum(1 for r in rows if _change(r, by) < 0)
        summary = html.Div([f"{len(rows):,} series match: ", html.Span(f"▲ {up:,} rose", className="tone-text-rise"), " · ",
                            html.Span(f"▼ {down:,} fell", className="tone-text-fall"),
                            f" · {sum(1 for r in rows if abs(_change(r, by)) >= 10):,} by 10% or more. {ins.RANKINGS[by]}, largest first."],
                           className="ins-meta")
        return (summary, ticker(rows, by), [card(r, by) for r in top], movers_figure(rows, by), spread_figure(rows, by),
                sections_figure(rows, by), surprise_figure(rows, by), topics_figure(rows, by))

    @app.callback(Output("ins-table", "data"), Output("ins-table", "columns"), Output("ins-table-note", "children"), *CONTROLS)
    def ranked_table(_version, by, direction, scope, opts, query):
        """The scan shown, or a control on the Insights tab -> every ranked series in the All series table."""
        found = insights().latest()
        if found is None:
            return [], [], callout("No insights yet. They appear here once the scan on the Insights tab is done.")
        by, direction, scope, opts, query = _choices(by, direction, scope, opts, query)
        rows = _ranked(found, by, direction, scope, opts, query)
        picked = " · ".join([RANK_SHORT[by], ins.DIRECTIONS[direction], ins.SCOPES[scope]] + [INCLUDE[o] for o in opts]
                            + ([f"“{query}”"] if query else []))
        note = html.Div([f"{len(rows):,} series (data version {found.version}), showing up to {TABLE_ROWS:,}. Following the Insights tab's "
                         f"choices: {picked}."], className="ins-meta")
        data, cols = table(rows, by)
        return data, cols if data else [], note
