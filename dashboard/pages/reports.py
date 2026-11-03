"""Reports: build one PDF from any set of indicators, optionally with AI write-ups.

Pick indicators (grouped by topic), a title, a chart type and what to include;
the sidebar's filters set the years and report editions. Each indicator becomes
a section exactly as its Topics page would show it with every line, followed by
appendices. With AI write-ups on, each section is drafted by the configured
model from its own numbers and checked; an executive summary is drafted from
the sections. Local models can take a while for a long report.
"""
from __future__ import annotations

import time

from dash import Dash, Input, Output, State, dcc, html

from ai import providers, writer
from dashboard import auth
from dashboard import command_hub as hub
from dashboard import indicator_view as iv
from dashboard import report_pdf
from dashboard.components import callout, chart_type_picker, page_header
from dashboard.pages.topic_detail import page_count, status_line
from dashboard.state import FILTER_STORE, current_repo
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters
from utils.chrome_pdf import PdfError

PATH = "/reports"
NAME = "Reports"
ICON = "⎙"
SECTION = "Explore"
PERMISSION = "explore"

HUB = "report-indicators"
OPTIONS = [
    {"label": " Forecasts (next 5 years)", "value": "forecast"},
    {"label": " Forecast working appendix", "value": "working"},
    {"label": " Data tables", "value": "tables"},
    {"label": " AI write-ups and executive summary", "value": "ai"},
]


def include_options() -> list[dict]:
    """The Include checklist; AI write-ups are shown disabled for accounts without the "ai" permission."""
    if auth.can("ai"):  # write-ups tie up the AI model for minutes, so viewers build reports without them
        return OPTIONS
    return [{**o, "label": o["label"] + " (Analyst accounts)", "disabled": True} if o["value"] == "ai" else o for o in OPTIONS]


def catalog() -> dict:
    """Every published Topics graph, grouped by topic, for the report-contents hub."""
    graphs = ind.catalog(current_repo())
    counts = {t: sum(1 for i in graphs if i.topic == t) for t in ind.TOPICS}
    return hub.catalog(
        [hub.category(t, t, counts[t]) for t in ind.TOPICS if counts[t]],
        [hub.item(i.id, i.title, category=i.topic, description=i.question) for i in graphs],
        multi=True,
    )


def layout(**_kwargs) -> html.Div:
    """Report contents, title, what to include, chart type, and the Build PDF button."""
    return html.Div(
        [
            page_header(NAME, "Build a PDF report from any of the Topics indicators, with charts, numbers, sources and optional AI write-ups.", eyebrow="Explore"),
            html.Div(
                [
                    hub.command_hub(
                        HUB, "Indicators", title="Report contents", placeholder="Search indicators; pick as many as you like",
                        nav_label="Topics", value=[i.id for i in ind.catalog(current_repo())], contents=catalog(), shortcut=True, class_name="span-2",
                    ),
                    html.Div([html.Label("Title", className="field-label", htmlFor="report-title"),
                              dcc.Input(id="report-title", value="Household Diary Study: Trends report", className="text-input", debounce=True)]),
                    html.Div([html.Label("Include", className="field-label"),
                              dcc.Checklist(id="report-options", options=include_options(), value=["forecast", "working", "tables"], className="option-list")],
                             className="span-2"),
                    html.Div([html.Label("Chart type", className="field-label"), chart_type_picker("report-chart-type")]),
                ],
                className="card controls grid-3",
            ),
            html.Section(
                [
                    html.Div([html.Div(id="report-ai-status", className="ai-status"),
                              html.Button("⤓  Build PDF", id="report-build", className="btn btn-primary", n_clicks=0)], className="ai-bar"),
                    html.P(
                        "Years and report editions follow the sidebar filters. Building takes a few seconds; with AI write-ups each "
                        "indicator is drafted in turn, which can take several minutes on a local model.",
                        className="guide-text",
                    ),
                    dcc.Loading(html.Div(id="report-result"), type="circle", color="#22d3ee"),
                    dcc.Download(id="report-download"),
                ],
                className="card panel",
            ),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the AI status line and building the PDF."""
    hub.register(app, HUB)

    @app.callback(Output("report-ai-status", "children"), Input("report-options", "value"))
    def ai_status(_options):
        """The configured model's status, next to the Build button."""
        return status_line()[0]

    @app.callback(
        Output("report-download", "data"),
        Output("report-result", "children"),
        Input("report-build", "n_clicks"),
        State(HUB, "data"),
        State("report-title", "value"),
        State("report-options", "value"),
        State("report-chart-type", "value"),
        State(FILTER_STORE, "data"),
        prevent_initial_call=True,
    )
    def build(_n, chosen, title, options, chart_type, filter_state):
        """Build PDF -> compute every picked indicator, draft and check write-ups if asked, print and download."""
        options = set(options or [])
        picked = [i for i in ind.catalog(repo) if i.id in set(chosen or [])]
        if not picked:
            return None, callout("Pick at least one indicator.", tone="warn")
        started = time.perf_counter()
        filters = HdsFilters.from_state(filter_state)
        provider = providers.get_provider()
        use_ai = "ai" in options
        if use_ai and not auth.can("ai"):
            auth.audit("download report", category="security", target="AI write-ups", outcome="denied", detail={"needs": "ai"})
            return None, callout("AI write-ups need an Analyst or Administrator account.", tone="warn")
        if use_ai:
            status = provider.status()  # one check: for Ollama each call is an HTTP request
            if not status.ready:
                return None, callout(f"AI write-ups are on, but the model isn't available: {status.message}", tone="warn")

        sections, problems, drafted = [], [], {}
        overview_facts = None
        for indicator in picked:
            view = iv.compute(repo, indicator, None, "forecast" in options, filters)
            section = report_pdf.Section(view, chart_type, include_table="tables" in options)
            if use_ai and view.chosen:
                f = writer.facts(indicator, view.lines(), view.results)
                try:
                    section.ai_text = writer.draft_section(provider, indicator, f)
                    section.ai_check = writer.check(section.ai_text, f)
                    drafted[indicator.title] = section.ai_text
                    overview_facts = f if overview_facts is None else overview_facts.merge(f)
                except providers.AIError as exc:
                    problems.append(f"{indicator.title}: {exc}")
            sections.append(section)

        overview = overview_check = None
        if len(drafted) >= 2:
            try:
                overview = writer.draft_overview(provider, drafted, overview_facts)
                overview_check = writer.check(overview, overview_facts)
            except providers.AIError as exc:
                problems.append(f"Executive summary: {exc}")
        try:
            pdf = report_pdf.build_pdf(
                title or "Household Diary Study report", sections, filters, overview=overview, overview_check=overview_check,
                ai_label=provider.description if drafted else None, include_working="working" in options and "forecast" in options,
            )
        except PdfError as exc:
            auth.audit("download report", category="report", target=title or "Household Diary Study report", outcome="failed", detail={"error": str(exc)})
            return None, callout(str(exc), tone="warn")

        flagged = sum(len(s.ai_check.unverified) for s in sections if s.ai_check) + (len(overview_check.unverified) if overview_check else 0)
        filename = f"hds-report-{time.strftime('%Y%m%d-%H%M')}.pdf"
        auth.audit("download report", category="report", target=filename,
                   detail={"title": title or "", "indicators": [i.id for i in picked], "options": sorted(options), "ai_write_ups": len(drafted)})
        summary = [html.Strong(f"Saved {filename}"),
                   f": {page_count(pdf)} pages, {len(sections)} indicator{'s' if len(sections) != 1 else ''}, built in {time.perf_counter() - started:.0f} s."]
        if drafted:
            summary.append(f" {len(drafted)} AI write-up{'s' if len(drafted) != 1 else ''} by {provider.description}"
                           + (f"; {flagged} number{'s' if flagged != 1 else ''} couldn't be matched to the data and are highlighted in the PDF." if flagged else "; every number matches the data."))
        body = [html.P(summary, className="guide-text")]
        if problems:
            body.append(callout("Some write-ups couldn't be drafted: " + " ".join(problems), tone="warn"))
        return dcc.send_bytes(pdf, filename), html.Div(body)
