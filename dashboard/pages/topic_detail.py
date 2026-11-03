"""One indicator's own page (/topics/<indicator_id>), opened from a Topics card.

A large chart of every line, a picker to choose which lines show, an optional
five-year forecast (the same formulas as Future Insights), an AI write-up that
is checked against the numbers, the numbers, where they came from, and a PDF
export of the page as it stands. Not listed in the sidebar; the Topics cards
link here. The calculations live in `dashboard.indicator_view`, shared with the
PDF reports.
"""
from __future__ import annotations

import re
import time

from dash import Dash, Input, Output, State, dcc, html

from ai import providers, writer
from dashboard import command_hub as hub
from dashboard import forecast_explain, report_pdf
from dashboard import indicator_view as iv
from dashboard.auth import audit, can
from dashboard.components import callout, chart_type_picker, data_table, graph, page_header, panel
from dashboard.state import FILTER_STORE, STATE_INPUTS, current_repo
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters
from utils.chrome_pdf import PdfError

PATH = "/topics/indicator"
PATH_TEMPLATE = "/topics/<indicator_id>"
NAME = "Topic"
ICON = "◈"
SECTION = "Explore"
PERMISSION = "explore"
NAV = False  # reached from the Topics cards
PARENT = "/topics"  # the sidebar highlights Topics while this page is open

HORIZON = iv.HORIZON


def layout(indicator_id: str = None, **_kwargs) -> html.Div:
    """Line picker, forecast toggle, PDF export, the chart, AI write-up, numbers, sources and forecast working."""
    indicator = ind.find(current_repo(), indicator_id)
    back = dcc.Link("← All topics", href="/topics", className="topic-back")
    if indicator is None:
        return html.Div([back, callout("That topic doesn't exist. Pick one from the Topics page.", tone="warn")], className="stack")
    lines = hub.catalog([], [hub.item(line.name, line.name) for line in indicator.shown_lines], multi=True)
    return html.Div(
        [
            back,
            page_header(indicator.title, indicator.question, eyebrow=indicator.topic),
            dcc.Store(id="topic-id", data=indicator.id),
            html.Div(
                [
                    hub.command_hub(
                        "topic-lines", "Lines shown", title=indicator.title, placeholder="Search lines; pick as many as you like",
                        persist=False, value=[line.name for line in indicator.shown_lines], contents=lines, shortcut=True, class_name="span-2",
                    ),
                    html.Div(
                        [
                            html.Label("Forecast", className="field-label"),
                            dcc.Checklist(id="topic-forecast", options=[{"label": f" Show the next {HORIZON} years", "value": "on"}], value=[]),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label("Report", className="field-label"),
                            html.Button("⤓  Export this page as PDF", id="topic-export", className="btn btn-primary", n_clicks=0),
                            dcc.Loading(html.Div(id="topic-export-status", className="export-status"), type="dot", color="#22d3ee"),
                            dcc.Download(id="topic-download"),
                        ],
                        className="span-3 export-row",
                    ),
                ],
                className="card controls grid-3",
            ),
            panel(
                "Trend", graph("topic-chart", height=440), subtitle=f"{indicator.unit}. Each year uses the newest report that printed it.",
                actions=chart_type_picker("topic-chart-type"),
            ),
            html.Div(id="topic-notes"),
            panel(
                "AI write-up",
                html.Div(
                    [
                        html.Div([html.Div(id="topic-ai-status", className="ai-status"),
                                  html.Button("✦  Draft with AI", id="topic-ai-draft", className="btn btn-primary", n_clicks=0)],
                                 className="ai-bar"),
                        dcc.Loading(html.Div(id="topic-ai-error"), type="dot", color="#22d3ee"),
                        dcc.Textarea(id="topic-ai-text", className="ai-text", placeholder="Draft with AI, or write your own summary. It goes into the PDF export, and every number is checked against the data."),
                        html.Div(id="topic-ai-check", className="ai-check"),
                    ],
                    className="stack-tight",
                ),
                subtitle="Drafted only from the numbers on this page. Edit it freely; numbers that don't match the data are flagged.",
            ),
            html.Div(
                [
                    panel("The numbers", data_table("topic-table")),
                    panel("Where this comes from", html.Div(id="topic-sources", className="topic-sources")),
                ],
                className="grid-2",
            ),
            panel(
                "How the forecast is calculated",
                html.Div(id="topic-explain"),
                subtitle="The formula behind each line, its fitted numbers, how it was chosen and how the likely range is worked out.",
            ),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the chart and table, the AI write-up and its check, and the PDF export."""
    hub.register(app, "topic-lines")

    def view_for(indicator_id, lines, forecast_on, filter_state):
        """The indicator computed for the page's current choices (None if the id no longer exists)."""
        indicator = ind.find(repo, indicator_id)
        if indicator is None:
            return None
        return iv.compute(repo, indicator, lines or [], "on" in (forecast_on or []), HdsFilters.from_state(filter_state))

    @app.callback(
        Output("topic-chart", "figure"),
        Output("topic-notes", "children"),
        Output("topic-table", "data"),
        Output("topic-table", "columns"),
        Output("topic-sources", "children"),
        Output("topic-explain", "children"),
        Input("topic-lines", "data"),
        Input("topic-forecast", "value"),
        Input("topic-chart-type", "value"),
        *STATE_INPUTS,
        State("topic-id", "data"),
    )
    def show_indicator(lines, forecast_on, chart_type, filter_state, _refresh, indicator_id):
        """Lines, forecast, chart type or filters -> chart, notes, table, sources and working."""
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None:
            return iv.figure(iv.View(None, None, [])), None, [], [], None, None  # type: ignore[arg-type]
        if not view.chosen:
            message = "Pick at least one line" if not lines else "No data for the current filters"
            return iv.figure(view, empty_message=message), None, [], [], iv.sources(view.df), None
        caveats, notes = view.caveats, view.notes
        note_box = html.Div([callout(" ".join(caveats))] + ([callout(" ".join(notes), tone="warn")] if notes else []), className="stack") if caveats or notes else None
        rows, columns = iv.table(view)
        if view.forecast:
            explain = forecast_explain.explain(view.results, percent=view.indicator.percent)
        else:
            explain = html.P(
                f"No forecast is shown. Tick \"Show the next {HORIZON} years\" above to see the formula, its fitted numbers "
                "and the likely range for each line. The reported values themselves aren't calculated: each year is the value "
                "printed by the newest report that covered it (listed under \"Where this comes from\").",
                className="guide-text",
            )
        return iv.figure(view, chart_type), note_box, rows, columns, iv.sources(view.df), explain

    @app.callback(Output("topic-ai-status", "children"), Output("topic-ai-draft", "disabled"), Input("topic-id", "data"))
    def ai_status(_indicator_id):
        """The model's status next to the Draft button; the button is off for accounts without the "ai" permission."""
        if not can("ai"):
            return html.Span([html.I(className="ai-dot off"), "AI write-ups need an Analyst, Reviewer, Administrator or Root account."]), True
        return status_line()

    @app.callback(
        Output("topic-ai-text", "value"),
        Output("topic-ai-error", "children"),
        Input("topic-ai-draft", "n_clicks"),
        State("topic-lines", "data"),
        State("topic-forecast", "value"),
        State(FILTER_STORE, "data"),
        State("topic-id", "data"),
        prevent_initial_call=True,
    )
    def draft(_n, lines, forecast_on, filter_state, indicator_id):
        """Draft a write-up with the configured model (Draft with AI button)."""
        # This page is open to viewers (PERMISSION = "explore"), but AI write-ups are an "ai" permission (they tie up
        # the model for minutes; see auth/users.py). A disabled button isn't enough: the callback can be called directly.
        if not can("ai"):
            audit("draft AI write-up", category="security", target=indicator_id or "", outcome="denied", detail={"needs": "ai"})
            return "", callout("AI write-ups need an Analyst, Reviewer, Administrator or Root account.", tone="warn")
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None or not view.chosen:
            return "", callout("Pick at least one line with data first.", tone="warn")
        provider = providers.get_provider()
        started = time.perf_counter()
        try:
            text = writer.draft_section(provider, view.indicator, writer.facts(view.indicator, view.lines(), view.results))
        except providers.AIError as exc:
            return "", callout(str(exc), tone="warn")
        return text, html.Div(f"Drafted by {provider.description} in {time.perf_counter() - started:.0f} s.", className="ai-note")

    @app.callback(
        Output("topic-ai-check", "children"),
        Input("topic-ai-text", "value"),
        Input("topic-lines", "data"),
        Input("topic-forecast", "value"),
        State(FILTER_STORE, "data"),
        State("topic-id", "data"),
    )
    def check_text(text, lines, forecast_on, filter_state, indicator_id):
        """Write-up edited -> which of its numbers match the data."""
        if not (text or "").strip():
            return None
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None:
            return None
        return check_display(writer.check(text, writer.facts(view.indicator, view.lines(), view.results)))

    @app.callback(
        Output("topic-download", "data"),
        Output("topic-export-status", "children"),
        Input("topic-export", "n_clicks"),
        State("topic-lines", "data"),
        State("topic-forecast", "value"),
        State("topic-chart-type", "value"),
        State("topic-ai-text", "value"),
        State(FILTER_STORE, "data"),
        State("topic-id", "data"),
        prevent_initial_call=True,
    )
    def export(_n, lines, forecast_on, chart_type, text, filter_state, indicator_id):
        """Export -> the page as a one-section PDF, with the write-up if there is one."""
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None:
            return None, "Unknown topic."
        filters = HdsFilters.from_state(filter_state)
        text = (text or "").strip() or None
        check = writer.check(text, writer.facts(view.indicator, view.lines(), view.results)) if text else None
        provider = providers.get_provider()
        label = provider.description if text and provider.status().ready else None
        try:
            pdf = report_pdf.build_pdf(view.indicator.title, [report_pdf.Section(view, chart_type, text, check)], filters,
                                       ai_label=label, include_working=view.forecast)
        except PdfError as exc:
            return None, callout(str(exc), tone="warn")
        filename = f"{view.indicator.id}-{time.strftime('%Y%m%d')}.pdf"
        audit("download report", category="report", target=filename, detail={"topic": view.indicator.id, "lines": lines, "forecast": bool(forecast_on)})
        return dcc.send_bytes(pdf, filename), f"Saved {filename} ({page_count(pdf)} pages)."


def status_line():
    """(status text, draft button disabled) for the configured AI provider."""
    status = providers.get_provider().status()
    return html.Span([html.I(className=f"ai-dot {'on' if status.ready else 'off'}"), status.message]), not status.ready


def check_display(check: writer.Check):
    """The number check's result as a line under the write-up, with unmatched numbers highlighted."""
    if not check.verified and not check.unverified:
        return html.Span("No numbers to check.", className="ai-ok")
    if check.ok:
        return html.Span(f"✓ All {len(check.verified)} numbers match the data.", className="ai-ok")
    return html.Div(
        [
            html.Span(f"⚠ {len(check.unverified)} number{'s' if len(check.unverified) != 1 else ''} couldn't be matched to the data: ", className="ai-bad"),
            *[html.Mark(t, className="ai-flag") for t in check.unverified],
            html.Span(f" ({len(check.verified)} matched.) Check or edit them before exporting; they're highlighted in the PDF.", className="ai-hint"),
        ]
    )


def page_count(pdf: bytes) -> int:
    """Pages in a PDF, counted from its page objects (good enough for a status line)."""
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))
