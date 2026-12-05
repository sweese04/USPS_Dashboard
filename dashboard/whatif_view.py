"""Dashboard → What if: a person describes a scenario; the AI turns it into assumptions; the dashboard shows that future.

1. The question ("What if USPS becomes the main carrier again and people use the internet less?") goes to the configured AI
   model in the background (utils/jobs.py, owner-only), which answers only with assumptions about a fixed set of drivers
   (models/scenarios.py: `parse`, rebuilt by `clean` from known drivers and ranges). The question is logged like any AI
   request; each person may build AI_WHATIF_PER_HOUR an hour.
2. The assumptions appear as sliders, one per driver (how far it ends above or below its own forecast), which the person can
   change; nothing about them is hidden. Moving a slider redraws the scenario at once, without the AI.
3. The dashboard recalculates every series' ten-year path under those assumptions (`scenarios.apply`) and shows, in the
   Outlook's style, the series it lifts and lowers most (a small graph of the scenario against the series' own forecast),
   with a story the AI wrote from the result's numbers (checked; a code-written story otherwise).
4. The result can be downloaded as a CSV or kept in My files.

It needs the "ai" permission (the tab is left out for other accounts, and every callback checks it). Everything is labelled
hypothetical: the links between series come from how they moved together, not proven cause and effect.

Callbacks (registered by pages/dashboard.py through the page's gated app; each checks "ai"; Input -> what changes): Build ->
the AI job started; the poll -> the job's progress, then the assumptions (sliders, title, story); a slider, the scope or the
assumptions -> the scenario's drivers, cards, story and table; Rewrite the story -> a story job; Download / Save -> the CSV.
"""
from __future__ import annotations

import csv
import io
import os
import threading
import time
from collections import deque

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import sparkline
from dashboard.auth import audit, can, current_user
from dashboard.components import callout
from dashboard.insights_view import COLOURS
from dashboard.state import insights, library
from models import scenarios
from models.library import LibraryError
from utils import jobs

PER_HOUR = int(os.getenv("AI_WHATIF_PER_HOUR") or 10)   # scenarios a person may ask the AI for in an hour
SLIDER = "whatif-slider"
EXAMPLES = ("What if USPS becomes the main carrier again and people use the internet less?",
            "What if online shopping doubles and nearly every bill is paid electronically?",
            "What if advertisers move most of their spending back to mail?")
SLIDER_RANGE = (int(scenarios.CHANGE_RANGE[0]), int(scenarios.CHANGE_RANGE[1]))
_times: dict[int, deque] = {}
_lock = threading.Lock()


def allowed() -> bool:
    """Whether the signed-in account may use What if (the "ai" permission, as for every AI feature)."""
    try:
        return can("ai")
    except RuntimeError:
        return False


def _within_limit(user_id: int) -> bool:
    """Whether the person has scenarios left this hour (an in-process throttle; it resets on restart)."""
    now = time.monotonic()
    with _lock:
        times = _times.setdefault(user_id, deque())
        while times and now - times[0] > 3600:
            times.popleft()
        if len(times) >= PER_HOUR:
            return False
        times.append(now)
        return True


def tab() -> list:
    """The What if tab's contents."""
    sliders = [html.Div([html.Label(d.label, className="field-label"),
                         dcc.Slider(id={"type": SLIDER, "driver": d.key}, min=SLIDER_RANGE[0], max=SLIDER_RANGE[1], step=5, value=0,
                                    marks={-90: "−90%", -50: "−50%", 0: "own forecast", 50: "+50%", 100: "+100%", 200: "+200%"},
                                    tooltip={"placement": "bottom", "always_visible": False}),
                         html.Div(d.meaning, className="ins-meta")], className="whatif-slider") for d in scenarios.DRIVERS.values()]
    return [
        html.Div([
            html.Label("Describe a future", className="field-label", htmlFor="whatif-q"),
            dcc.Textarea(id="whatif-q", className="ai-text whatif-q", maxLength=1000, placeholder=EXAMPLES[0]),
            html.Div([html.Button("✦ Build my scenario", id="whatif-go", n_clicks=0, className="btn btn-primary"),
                      html.Span("Try: " + " · ".join(f"“{e}”" for e in EXAMPLES[1:]), className="ins-meta")], className="whatif-actions"),
            html.Div(id="whatif-status"),
        ], className="card whatif-ask"),
        dcc.Interval(id="whatif-poll", interval=2500, disabled=True),
        dcc.Store(id="whatif-job"),
        dcc.Store(id="whatif-ai", data=None),  # {"title", "assumptions", "story", "story_for"} from the AI
        html.Details([html.Summary("The assumptions (move a slider to change one)", className="details-summary"),
                      html.P("Each slider is how far that driver ends above or below its own forecast by the last year, phasing in "
                             "evenly. At “own forecast” it follows its usual path.", className="dcard-note"),
                      html.Div(sliders, className="whatif-sliders")], id="whatif-assumptions", open=True, className="details-box"),
        html.Div(id="whatif-result"),
        html.Div([html.Button("⤓ Download as CSV", id="whatif-csv", n_clicks=0, className="btn btn-ghost btn-small"),
                  html.Button("Keep in My files", id="whatif-save", n_clicks=0, className="btn btn-ghost btn-small"),
                  html.Button("✦ Rewrite the story", id="whatif-restory", n_clicks=0, className="btn btn-ghost btn-small"),
                  html.Span(id="whatif-saved", className="ins-meta")], className="whatif-actions"),
        dcc.Download(id="whatif-download"),
        callout("A scenario is hypothetical: it shifts each series' own ten-year forecast by how strongly that series has moved with the "
                "drivers you changed, year to year, in the past. That's a pattern, not proven cause and effect, and it can't foresee "
                "new events.", tone="warn"),
    ]


def _years(scan_) -> tuple[int, int]:
    first = (scan_.newest_year or time.localtime().tm_year) + 1
    return first, first + 9


def _assumptions(values, ai, first: int, last: int) -> list[dict]:
    """The assumptions the sliders say (any that isn't at zero), keeping the AI's year and reason for its drivers."""
    found = ai.get("assumptions") if isinstance(ai, dict) else None  # the whatif-ai store is the browser's: anything else means none
    by_driver = {a.get("driver"): a for a in (found if isinstance(found, list) else []) if isinstance(a, dict) and isinstance(a.get("driver"), str)}
    raw = []
    for key, value in zip(scenarios.DRIVERS, values if isinstance(values, list) else []):
        if isinstance(value, (int, float)) and value != 0:
            prior = by_driver.get(key, {})
            raw.append({"driver": key, "change_pct": value, "by_year": prior.get("by_year", last), "why": prior.get("why", "")})
    return scenarios.clean(raw, first, last)


def _same(a, b) -> bool:
    """Whether two lists of assumptions say the same (in any order): the story was written for these."""
    key = lambda items: sorted((x.get("driver"), x.get("change_pct"), x.get("by_year")) for x in items if isinstance(x, dict))  # noqa: E731
    return isinstance(a, list) and isinstance(b, list) and key(a) == key(b)


def _run_parse(provider, question: str, rows: list, first: int, last: int) -> dict:
    """The background job: the AI's assumptions for the question, and its story about the result."""
    title, assumptions = scenarios.parse(provider, question, first, last)
    result = scenarios.apply(rows, assumptions)
    return {"title": title, "assumptions": assumptions, "story": scenarios.story(provider, result), "story_for": assumptions}


def _run_story(provider, rows: list, assumptions: list) -> dict:
    """The background job: a story for assumptions the person changed."""
    return {"story": scenarios.story(provider, scenarios.apply(rows, assumptions)), "story_for": assumptions}


def scenario_card(row: dict) -> html.A:
    """One affected series: the scenario's path against its own forecast."""
    up = row["effect_pct"] > 0
    tone = "rise" if up else "fall"
    unit = " pts" if row.get("percent") else "%"
    pic = sparkline.projection(row.get("years") or [], row.get("values") or [], row["path_years"], row["path"], row["path_low"],
                               row["path_high"], accent=COLOURS[tone]["mark"], base=row["base_path"])
    end = row["path_years"][-1]
    return html.A([
        html.Div([html.Span(("▲ +" if up else "▼ −") + f"{abs(row['effect_pct']):.0f}{unit}", className=f"ins-big tone-{tone}"),
                  html.Span(f"by {end}", className="ins-kind")], className="ins-card-top"),
        html.Div(row["series"], className="ins-card-name", title=row["series"]),
        html.Div(row["title"], className="ins-card-title", title=row["title"]),
        html.Img(src=pic, className="outlook-spark", alt=""),
        html.Div([html.Span(f"{_fmt(row['path'][-1])} in this scenario"), html.Span(f" · {_fmt(row['base_path'][-1])} on its own")],
                 className="outlook-figures"),
        html.Div(f"Moves with {scenarios.DRIVERS[row['driver']].label.lower()}", className="ins-card-outlook"),
    ], href=row["href"], className=f"card ins-card outlook-card tone-{tone}", title=scenarios.describe_effect(row))


def _fmt(v) -> str:
    return f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"


def csv_text(result: dict) -> str:
    """The scenario as a CSV: every affected series, its own forecast and the scenario's, year by year."""
    out = io.StringIO()
    writer = csv.writer(out)
    years = result["rows"][0]["path_years"] if result["rows"] else []
    writer.writerow(["Assumptions: " + "; ".join(scenarios.describe_assumption(a) for a in result["assumptions"])])
    writer.writerow(["Series", "Table", "Moves with"] + [f"{y} own forecast" for y in years] + [f"{y} scenario" for y in years])
    for r in sorted(result["rows"], key=lambda r: -abs(r["effect_pct"])):
        cells = [r["series"], r["title"], scenarios.DRIVERS[r["driver"]].label] + [round(v, 2) for v in r["base_path"]] + [round(v, 2) for v in r["path"]]
        writer.writerow(["'" + c if isinstance(c, str) and c[:1] in "=+-@\t\r" else c for c in cells])  # no spreadsheet formulas
    return out.getvalue()


def register(app: Dash, repo) -> None:
    """The What if tab's callbacks (`app` is the Dashboard's gated app, "explore"; each callback also checks "ai")."""

    @app.callback(Output("whatif-job", "data"), Output("whatif-poll", "disabled"), Output("whatif-status", "children"),
                  Input("whatif-go", "n_clicks"), Input("whatif-restory", "n_clicks"), State("whatif-q", "value"),
                  State({"type": SLIDER, "driver": ALL}, "value"), State("whatif-ai", "data"), prevent_initial_call=True)
    def build(_go, _restory, question, values, ai):
        """Build my scenario (or Rewrite the story) -> the AI job started in the background (limits and permission checked)."""
        user = current_user()
        if not allowed() or user is None:
            audit("what-if scenario", category="security", outcome="denied", detail={"needs": "ai"})
            return no_update, True, callout("What if needs an Analyst, Reviewer, Administrator or Root account.", tone="warn")
        found = insights().latest()
        if found is None:
            return no_update, True, callout("The projections are still being worked out. Try again in a minute.")
        from ai import providers
        provider = providers.get_provider()
        if not provider.status().ready:
            return no_update, True, callout("The AI model isn't available right now, but you can still build a scenario with the sliders.", tone="warn")
        if not _within_limit(user.id):
            return no_update, True, callout(f"You've built {PER_HOUR} scenarios with the AI in the last hour, the most allowed. The sliders "
                                            "still work.", tone="warn")
        first, last = _years(found)
        if ctx.triggered_id == "whatif-restory":
            assumptions = _assumptions(values, ai, first, last)
            if not assumptions:
                return no_update, True, callout("Move a slider (or build a scenario) first.")
            audit("what-if story", category="ai", detail={"assumptions": [a["driver"] for a in assumptions]})
            try:
                job = jobs.submit(_run_story, provider, found.rows, assumptions, owner=user.id)
            except jobs.Busy as exc:
                return no_update, True, callout(str(exc), tone="warn")
            return {"id": job, "kind": "story"}, False, callout("Writing the story…")
        question = (question or "").strip()[:1000] if isinstance(question, str) else ""
        if not question:
            return no_update, True, callout("Describe the future you want to explore first.")
        audit("what-if scenario", category="ai", detail={"question": question[:2000]})
        try:
            job = jobs.submit(_run_parse, provider, question, found.rows, first, last, owner=user.id)
        except jobs.Busy as exc:
            return no_update, True, callout(str(exc), tone="warn")
        return {"id": job, "kind": "parse"}, False, callout("The AI is turning your question into assumptions (about a minute on this server)…")

    @app.callback(Output("whatif-ai", "data"), Output("whatif-poll", "disabled", allow_duplicate=True),
                  Output("whatif-status", "children", allow_duplicate=True), Output({"type": SLIDER, "driver": ALL}, "value"),
                  Input("whatif-poll", "n_intervals"), State("whatif-job", "data"), State("whatif-ai", "data"),
                  State({"type": SLIDER, "driver": ALL}, "value"), prevent_initial_call=True)
    def poll(_n, job, ai, values):
        """The poll -> the job's progress; when it's done, the AI's assumptions (on the sliders), title and story."""
        user = current_user()
        keep = [no_update] * len(scenarios.DRIVERS)
        if not allowed() or user is None or not isinstance(job, dict):
            return no_update, True, no_update, keep
        state = jobs.status(str(job.get("id")), owner=user.id)
        if state["state"] == "running":
            return no_update, False, callout(f"Working… ({state.get('seconds', 0)} s)"), keep
        if state["state"] != "done":
            return no_update, True, callout(f"The AI couldn't do that: {state.get('error', 'it stopped')}. The sliders still work.", tone="warn"), keep
        result = state["result"]
        if job.get("kind") == "story":
            return {**(ai or {}), **result}, True, None, keep
        if not result["assumptions"]:
            return result, True, callout("The AI couldn't find any of the drivers in that question. Try naming one (internet use, online "
                                         "shopping, bills, packages, letters or advertising), or use the sliders.", tone="warn"), \
                [0] * len(scenarios.DRIVERS)
        by_driver = {a["driver"]: a["change_pct"] for a in result["assumptions"]}
        sliders = [min(max(by_driver.get(k, 0), SLIDER_RANGE[0]), SLIDER_RANGE[1]) for k in scenarios.DRIVERS]
        return result, True, None, sliders

    @app.callback(Output("whatif-result", "children"), Input({"type": SLIDER, "driver": ALL}, "value"), Input("whatif-ai", "data"))
    def show(values, ai):
        """A slider moved or new assumptions -> the scenario: its drivers, the series it lifts and lowers most, and its story."""
        if not allowed():
            return None
        found = insights().latest()
        if found is None:
            return callout("The projections are still being worked out.")
        first, last = _years(found)
        assumptions = _assumptions(values, ai, first, last)
        if not assumptions:
            return callout("Describe a future above, or move a slider, to see it.")
        result = scenarios.apply(found.rows, assumptions)
        ai = ai if isinstance(ai, dict) else {}
        fresh = _same(ai.get("story_for"), assumptions) and ai.get("story")
        story = ai["story"] if fresh else scenarios.plain_story(result)
        by = ("Written by the AI from the scenario's numbers; every number in it was checked." if fresh else
              "Written from the scenario's numbers." + (" (You've changed the assumptions since the AI's story: Rewrite the story to update "
                                                         "it.)" if ai.get("story") else ""))
        drivers = [html.Li([html.Strong(scenarios.DRIVERS[a["driver"]].label), f": {a['change_pct']:+g}% against its own forecast by {a['by_year']}",
                            html.Span(f" · {a['why']}", className="ins-meta") if a.get("why") else None]) for a in assumptions]
        up, down = scenarios.biggest(result, True), scenarios.biggest(result, False)
        return html.Div([
            html.Div([html.Div(f"Scenario: {ai.get('title') or 'My scenario'}" if ai.get("title") else "Scenario", className="dash-eyebrow"),
                      html.P(story, className="outlook-summary-text"), html.Div(by, className="ins-meta"),
                      html.Ul(drivers, className="whatif-drivers")], className="card outlook-summary"),
            html.Section([html.Div([html.H2("Higher than expected", className="outlook-h tone-text-rise"),
                                    html.Span(f"{len(result['rows']):,} series affected; the biggest gains against their own forecasts",
                                              className="ins-meta")], className="outlook-head"),
                          html.Div([scenario_card(r) for r in up] or [html.P("Nothing goes up.", className="dcard-note")], className="outlook-cards")],
                         className="outlook-section"),
            html.Section([html.Div([html.H2("Lower than expected", className="outlook-h tone-text-fall"),
                                    html.Span("The biggest losses against their own forecasts", className="ins-meta")], className="outlook-head"),
                          html.Div([scenario_card(r) for r in down] or [html.P("Nothing goes down.", className="dcard-note")], className="outlook-cards")],
                         className="outlook-section"),
        ], className="stack")

    def _current(values, ai):
        found = insights().latest()
        if found is None:
            return None
        first, last = _years(found)
        assumptions = _assumptions(values, ai, first, last)
        return scenarios.apply(found.rows, assumptions) if assumptions else None

    @app.callback(Output("whatif-download", "data"), Input("whatif-csv", "n_clicks"), State({"type": SLIDER, "driver": ALL}, "value"),
                  State("whatif-ai", "data"), prevent_initial_call=True)
    def download(_n, values, ai):
        """Download as CSV -> the scenario, year by year."""
        if not allowed():
            return no_update
        result = _current(values, ai)
        if result is None:
            return no_update
        audit("download scenario", category="report", target="what-if")
        return dcc.send_string(csv_text(result), f"scenario-{time.strftime('%Y%m%d')}.csv")

    @app.callback(Output("whatif-saved", "children"), Input("whatif-save", "n_clicks"), State({"type": SLIDER, "driver": ALL}, "value"),
                  State("whatif-ai", "data"), prevent_initial_call=True)
    def save(_n, values, ai):
        """Keep in My files -> the scenario's CSV saved to the person's own files."""
        user = current_user()
        if not allowed() or user is None:
            return no_update
        result = _current(values, ai)
        if result is None:
            return "Nothing to keep yet."
        title = ((ai or {}).get("title") or "Scenario") if isinstance(ai, dict) else "Scenario"
        try:
            item = library().save_bytes(user, "sheet", f"{title} ({time.strftime('%Y-%m-%d')}).csv", csv_text(result).encode("utf-8"),
                                        meta={"source": "What if", "assumptions": result["assumptions"]})
        except LibraryError as exc:
            return str(exc)
        return f"Kept in My files as “{item.name}”."
