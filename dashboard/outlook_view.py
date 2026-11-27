"""Dashboard → Outlook: where every series is heading over the next ten years (models/outlook.py), kept clean and simple.

From the top: a summary (written by the AI model from the projections, its numbers checked, or by code when the model isn't
available), the series coming up and those in decline as Topics-style cards (a small graph of the history running into the
forecast and its shaded likely range, the projected change by the last year, and how sure the forecast is), the year-by-year
outlook for the card picked (a chart and a table of every year with its likely range), and, folded away, the series holding
steady. Every card is a button: it picks the series for the year-by-year view, which links on to Trends (or its Topics graph).

Colours follow the Insights tab (dashboard/insights_view.COLOURS): green coming up, red in decline, always with an arrow and a
sign; the forecast's range is shaded in the same colour.

Callbacks (registered by pages/dashboard.py through the page's gated app; Input -> what changes): the poll or a refresh ->
the scan started if needed, the status, whether polling continues and which scan is shown; that scan or the scope -> the
summary, the cards and the steady list; a card clicked (or the cards redrawn) -> the series picked; the series picked -> the
year-by-year chart, table and link.
"""
from __future__ import annotations

import plotly.graph_objects as go
from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import sparkline
from dashboard.components import callout, data_table, graph, panel
from dashboard.insights_view import COLOURS
from dashboard.state import STATE_INPUTS, insights
from dashboard.theme import BASELINE, GRID, empty_figure
from models import insights as ins
from models import outlook

CARDS = 6        # cards per class
STEADY = 40      # steady series listed when unfolded
POLL_MS = 4000
PICK = "outlook-pick"
CONFIDENCE_LABELS = {"high": "Forecast: sure", "medium": "Forecast: fairly sure", "low": "Forecast: unsure"}


def tab() -> list:
    """The Outlook tab's contents."""
    return [
        html.Div([html.Div(id="outlook-status", className="ins-meta"),
                  dcc.Dropdown(id="outlook-scope", options=[{"label": "Every table", "value": "all"}, {"label": "Topics graphs only", "value": "topics"}],
                               value="all", clearable=False, searchable=False, className="outlook-scope")], className="outlook-bar"),
        dcc.Interval(id="outlook-poll", interval=POLL_MS, disabled=False),
        dcc.Store(id="outlook-version"),
        dcc.Store(id="outlook-keys"),
        dcc.Store(id="outlook-picked"),
        html.Div(id="outlook-summary"),
        html.Section([html.Div([html.H2("Coming up", className="outlook-h tone-text-rise"),
                                html.Span("Projected to grow most over the next ten years", className="ins-meta")], className="outlook-head"),
                      html.Div(id="outlook-rising", className="outlook-cards")], className="outlook-section"),
        html.Section([html.Div([html.H2("In decline", className="outlook-h tone-text-fall"),
                                html.Span("Projected to shrink most over the next ten years", className="ins-meta")], className="outlook-head"),
                      html.Div(id="outlook-declining", className="outlook-cards")], className="outlook-section"),
        panel("Year by year", html.Div([graph("outlook-chart", height=320), html.Div(id="outlook-link"), data_table("outlook-table")],
                                       className="stack-sm"),
              subtitle="The series picked above (click any card): its history, then every forecast year with the range it's 80% likely "
                       "to fall within.", class_name="outlook-years"),
        html.Details([html.Summary(id="outlook-steady-title", className="details-summary"), html.Div(id="outlook-steady")],
                     className="details-box outlook-steady"),
        callout(outlook.CAVEAT),
    ]


def _fmt(v) -> str:
    return "" if v is None else (f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}")


def _change_text(row: dict) -> str:
    c = outlook.change(row)
    unit = " pts" if row.get("percent") else "%"
    return ("▲ +" if c > 0 else "▼ −") + f"{abs(c):.0f}{unit} by {row['path_years'][-1]}"


def card(row: dict, i: int) -> html.Div:
    """One projection card (a button that picks the series for the year-by-year view)."""
    tone = "rise" if outlook.change(row) > 0 else "fall"
    conf = ins.confidence(row)
    pic = sparkline.projection(row.get("years") or [], row.get("values") or [], row["path_years"], row["path"], row["path_low"],
                               row["path_high"], accent=COLOURS[tone]["mark"])
    return html.Div([
        html.Div([html.Span(_change_text(row), className=f"ins-big tone-{tone}"),
                  html.Span("Topics" if row.get("kind") == "topic" else (f"Table {row['table_number']}" if row.get("table_number") else ""),
                            className="ins-kind")], className="ins-card-top"),
        html.Div(row.get("series"), className="ins-card-name", title=row.get("series")),
        html.Div(row.get("title"), className="ins-card-title", title=row.get("title")),
        html.Img(src=pic, className="outlook-spark", alt=""),
        html.Div([html.Span(f"{_fmt(row['last'])} in {row['last_year']}"), html.Span(" → "),
                  html.Strong(f"{_fmt(row['path'][-1])} in {row['path_years'][-1]}")], className="outlook-figures"),
        html.Div(f"Likely {_fmt(row['path_low'][-1])} to {_fmt(row['path_high'][-1])}", className="ins-card-outlook"),
        html.Span(CONFIDENCE_LABELS[conf], className=f"outlook-conf conf-{conf}",
                  title="How close the forecast came on this series' own recent years"),
    ], id={"type": PICK, "i": i}, n_clicks=0, role="button", tabIndex="0", className=f"card ins-card outlook-card tone-{tone}",
       title=outlook.describe(row))


def year_chart(row: dict) -> go.Figure:
    """The picked series: its history, then the forecast and its likely range."""
    tone = "rise" if outlook.change(row) > 0 else "fall"
    colour = COLOURS[tone]["mark"]
    xs, ys = row.get("years") or [], row.get("values") or []
    fx, fy, lo, hi = row["path_years"], row["path"], row["path_low"], row["path_high"]
    fig = go.Figure([
        go.Scatter(x=fx + fx[::-1], y=hi + lo[::-1], fill="toself", fillcolor=_alpha(colour, 0.15), line=dict(width=0), hoverinfo="skip",
                   name="Likely range", showlegend=True),
        go.Scatter(x=xs, y=ys, mode="lines+markers", name="Printed", line=dict(color="#7a8190", width=2),
                   marker=dict(size=7, line=dict(color="#fff", width=2)), hovertemplate="%{x}: %{y:,.1f}<extra>printed</extra>"),
        go.Scatter(x=[xs[-1], *fx] if xs else fx, y=[ys[-1], *fy] if ys else fy, mode="lines+markers", name="Forecast",
                   line=dict(color=colour, width=2.5, dash="dash"), marker=dict(size=6), hovertemplate="%{x}: %{y:,.1f}<extra>forecast</extra>"),
    ])
    fig.update_layout(height=320, margin=dict(l=48, r=12, t=30, b=28), hovermode="x unified", plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=1.04, yanchor="bottom", x=0, title=None),
                      xaxis=dict(showgrid=False, linecolor=BASELINE), yaxis=dict(gridcolor=GRID, title=row.get("units") or None))
    fig.add_vline(x=(xs[-1] if xs else fx[0]) + 0.5, line=dict(color=BASELINE, width=1, dash="dot"))
    return fig


def _alpha(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def year_table(row: dict) -> tuple[list[dict], list[dict]]:
    """Every forecast year with its likely range."""
    data = [{"year": y, "value": round(v, 1), "low": round(lo, 1), "high": round(hi, 1)}
            for y, v, lo, hi in zip(row["path_years"], row["path"], row["path_low"], row["path_high"])]
    cols = [{"name": "Year", "id": "year", "type": "numeric"}, {"name": "Forecast", "id": "value", "type": "numeric"},
            {"name": "Likely low", "id": "low", "type": "numeric"}, {"name": "Likely high", "id": "high", "type": "numeric"}]
    return data, cols


def steady_list(rows: list[dict]) -> list:
    """The steady series, smallest projected change first (a compact list; each opens its series)."""
    items = [html.Li(dcc.Link([html.Span(f"{outlook.change(r):+.1f}{' pts' if r.get('percent') else '%'}", className="steady-chip"),
                               html.Span(f" {r['series']} · {r['title']}")], href=r["href"]))
             for r in sorted(rows, key=lambda r: abs(outlook.change(r)))[:STEADY]]
    return [html.P("These are projected to change by less than 15% (4 points for a share) over ten years. They're here for "
                   "completeness; the Outlook puts the moves first.", className="dcard-note"), html.Ul(items, className="steady-list")]


def register(app: Dash, repo) -> None:
    """The Outlook tab's callbacks (`app` is the Dashboard's gated app: anyone who can open the Dashboard sees the Outlook)."""

    @app.callback(Output("outlook-status", "children"), Output("outlook-poll", "disabled"), Output("outlook-version", "data"),
                  Input("outlook-poll", "n_intervals"), *STATE_INPUTS, State("outlook-version", "data"))
    def status(_n, _filters, _refresh, shown):
        """Poll or refresh -> the scan started if needed, its status, and which scan (and summary) to show."""
        service = insights()
        service.ensure()
        state, found = service.state, service.latest()
        if found is None:
            return ("Working out ten-year projections for every series… they appear here in about a minute." if state.running
                    else "No projections yet."), not state.running, None
        summary = service.summary(found.version)
        text = (f"Ten-year projections for data version {found.version} ({found.generated_at})" +
                (" · writing the summary…" if summary is None and state.writing else "") +
                (f" · working out version {state.version}…" if state.running else ""))
        token = f"{found.version}:{'s' if summary is not None else ''}"
        return text, not (state.running or state.writing), token if token != shown else no_update

    @app.callback(
        Output("outlook-summary", "children"), Output("outlook-rising", "children"), Output("outlook-declining", "children"),
        Output("outlook-keys", "data"), Output("outlook-steady-title", "children"), Output("outlook-steady", "children"),
        Input("outlook-version", "data"), Input("outlook-scope", "value"),
    )
    def show(_version, scope):
        """The scan (or its summary) arriving, or the scope -> the summary, the cards and the steady list."""
        service = insights()
        found = service.latest()
        if found is None:
            return None, [], [], [], "Holding steady", None
        scope = scope if scope in ("all", "topics") else "all"
        rising = outlook.rank(found.rows, "rising", scope=scope, limit=CARDS)
        declining = outlook.rank(found.rows, "declining", scope=scope, limit=CARDS)
        tally = outlook.counts(r for r in found.rows if scope == "all" or r.get("kind") == "topic")
        written = service.summary(found.version) if scope == "all" else None
        text = (written or {}).get("text") or outlook.plain(rising, declining, tally)
        by = (f"Written by {written['by']} from the projections; every number in it was checked against them." if written and written.get("text")
              else "Written from the projections.")
        summary = html.Div([html.Div("What we expect", className="dash-eyebrow"), html.P(text, className="outlook-summary-text"),
                            html.Div(by, className="ins-meta")], className="card outlook-summary")
        steady = [r for r in found.rows if r.get("outlook_class") == "steady" and not r.get("flags")
                  and (scope == "all" or r.get("kind") == "topic")]
        keys = [r["key"] for r in rising + declining]
        title = (f"Holding steady: {tally['steady']:,} series (open to list them) · too uncertain to call: {tally['uncertain']:,}")
        return (summary, [card(r, i) for i, r in enumerate(rising)] or [html.P("Nothing is projected to grow much.", className="dcard-note")],
                [card(r, len(rising) + i) for i, r in enumerate(declining)] or [html.P("Nothing is projected to shrink much.", className="dcard-note")],
                keys, title, steady_list(steady))

    @app.callback(Output("outlook-picked", "data"), Input({"type": PICK, "i": ALL}, "n_clicks"), Input("outlook-keys", "data"),
                  State("outlook-picked", "data"))
    def pick(_clicks, keys, picked):
        """A card clicked -> that series; new cards -> the first (or the one already picked, if still there)."""
        keys = keys if isinstance(keys, list) else []
        hit = ctx.triggered_id
        if isinstance(hit, dict) and ctx.triggered and ctx.triggered[0].get("value"):
            i = hit.get("i")
            return keys[i] if isinstance(i, int) and 0 <= i < len(keys) else no_update
        return picked if picked in keys else (keys[0] if keys else None)

    @app.callback(Output("outlook-chart", "figure"), Output("outlook-table", "data"), Output("outlook-table", "columns"),
                  Output("outlook-link", "children"), Input("outlook-picked", "data"), State("outlook-version", "data"))
    def years(key, _version):
        """The series picked -> its year-by-year chart, table and a link on."""
        found = insights().latest()
        row = next((r for r in (found.rows if found else []) if r.get("key") == key), None) if isinstance(key, str) else None
        if row is None or not row.get("path"):
            return empty_figure("Click a card above to see its year-by-year outlook."), [], [], None
        data, cols = year_table(row)
        where = "its Topics graph" if row.get("kind") == "topic" else "it in Trends"
        link = html.Div([html.Strong(f"{row['series']} · {row['title']}"), " · ", dcc.Link(f"Open {where} →", href=row["href"]),
                         html.Span(f" · {CONFIDENCE_LABELS[ins.confidence(row)]}", className="ins-meta")], className="outlook-picked")
        return year_chart(row), data, cols, link
