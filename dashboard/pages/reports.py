"""Reports: build one PDF from any set of indicators, optionally with AI write-ups.

Pick indicators (grouped by topic), a title, a chart type and what to include;
every published report and year is used. Each indicator becomes
a section exactly as its Topics page would show it with every line, followed by
appendices. Each PDF built is also kept in My files unless that box is unticked. With AI write-ups on, each section is drafted by the configured
model from its own numbers and checked; an executive summary is drafted from
the sections. Local models can take a while for a long report, so the drafting runs as a background job (utils/jobs.py) that
the page polls; the PDF is built when it's done, from the drafts the job kept on the server (never text sent back by the
browser), with the choices made when Build was pressed.
"""
from __future__ import annotations

import time

from dash import Dash, Input, Output, State, dcc, html, no_update

from ai import providers, writer
from dashboard import auth
from dashboard import command_hub as hub
from dashboard import indicator_view as iv
from dashboard import report_pdf
from dashboard.components import CTRL_K, PICK_MANY, Subpage, about_card, callout, chart_type_picker, how_it_works, page_header, subpages
from dashboard.pages.topic_detail import page_count, status_line
from dashboard.library_view import saved_message
from dashboard.state import FILTER_STORE, as_strings, as_text, current_repo, library
from models import indicators as ind
from models.library import LibraryError
from models.repository import AnalyticsRepository, HdsFilters
from utils import jobs
from utils.chrome_pdf import PdfError

PATH = "/reports"
NAME = "Reports"
ICON = "⎙"
SECTION = "Workspace"
PERMISSION = "explore"

HUB = "report-indicators"
OPTIONS = [
    {"label": " Five-year forecasts on every chart", "value": "forecast"},
    {"label": " An appendix showing how each forecast was calculated", "value": "working"},
    {"label": " A table of the numbers behind each chart", "value": "tables"},
    {"label": " AI write-ups for each graph, plus an executive summary", "value": "ai"},
]


def include_options() -> list[dict]:
    """The Include checklist; AI write-ups are shown disabled for accounts without the "ai" permission."""
    if auth.can("ai"):  # write-ups tie up the AI model for minutes, so viewers build reports without them
        return OPTIONS
    return [{**o, "label": o["label"] + " (needs an Analyst account or higher)", "disabled": True} if o["value"] == "ai" else o for o in OPTIONS]


def catalog() -> dict:
    """Every published Topics graph, grouped by topic, for the report-contents hub."""
    graphs = ind.catalog(current_repo())
    counts = {t: sum(1 for i in graphs if i.topic == t) for t in ind.TOPICS}
    return hub.catalog(
        [hub.category(t, t, counts[t]) for t in ind.TOPICS if counts[t]],
        [hub.item(i.id, i.title, category=i.topic, description=i.question) for i in graphs],
        multi=True,
    )


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Build (contents, title, extras, chart type, Build PDF) and About."""
    build = [
        html.Div(
            [
                hub.command_hub(
                    HUB, "Graphs to include", title="Report contents", placeholder="Search the Topics graphs and pick as many as you like",
                    nav_label="Topics", value=[i.id for i in ind.catalog(current_repo())], contents=catalog(), shortcut=True, class_name="span-2",
                ),
                html.Div([html.Label("Title", className="field-label", htmlFor="report-title"),
                          dcc.Input(id="report-title", value="Household Diary Study: Trends report", className="text-input", debounce=True)]),
                html.Div([html.Label("Also include", className="field-label"),
                          dcc.Checklist(id="report-options", options=include_options(), value=["forecast", "working", "tables"], className="option-list")],
                         className="span-2"),
                html.Div([html.Label("Chart type", className="field-label"), chart_type_picker("report-chart-type")]),
                html.Div([html.Label("My files", className="field-label"),
                          dcc.Checklist(id="report-save", options=[{"label": " Keep a copy in My files so I can download it again later", "value": "save"}], value=["save"],
                                        className="option-list", persistence=True, persistence_type="session")]),
            ],
            className="card controls grid-3",
        ),
        html.Section(
            [
                html.Div([html.Div(id="report-ai-status", className="ai-status"),
                          html.Button("⤓  Build PDF", id="report-build", className="btn btn-primary", n_clicks=0)], className="ai-bar"),
                html.P(
                    "Building a report usually takes "
                    "a few seconds. With AI write-ups turned on, each graph is drafted in turn, which can take several minutes when "
                    "the AI model runs on this computer, so please keep this page open until the download starts.",
                    className="guide-text",
                ),
                html.Div(id="report-progress"),
                dcc.Loading(html.Div(id="report-result"), type="circle", color="#22d3ee"),
                dcc.Download(id="report-download"),
                dcc.Store(id="report-ai-job"), dcc.Store(id="report-ai-done"),
                dcc.Interval(id="report-ai-poll", interval=2000, disabled=True),
            ],
            className="card panel",
        ),
    ]
    info = [
        how_it_works([
            ("Pick the graphs to include", [PICK_MANY, CTRL_K, "Graphs to include lists every published Topics graph, grouped by topic, "
                                                               "and starts with all of them ticked. Untick the ones you don't want; each "
                                                               "graph left ticked becomes one section of the report, in Topics order."]),
            ("Give it a title and choose the extras", [["Title: printed on the cover. Type over the suggested one.",
                                                        "Also include: tick any of five-year forecasts on every chart, an appendix "
                                                        "showing how each forecast was calculated, a table of the numbers behind each "
                                                        "chart, and AI write-ups for each graph plus an executive summary (Analyst "
                                                        "accounts and above).",
                                                        "Chart type: how every chart in the report is drawn (line, bar, dots, area or step).",
                                                        "My files: leave “Keep a copy in My files” ticked to be able to download the "
                                                        "report again later, from My files or Overview → PDF library."]]),
            ("Build it", ["Press ⤓ Build PDF. The report downloads to your computer when it's ready, and a message underneath says what "
                          "was built (and where the copy was kept). Without AI write-ups it takes a few seconds. With them, each graph is "
                          "written in turn, which can take several minutes, so keep the page open until the download starts. The status "
                          "next to the button says whether the AI is ready."]),
            ("What's in the PDF", [["a cover with the title, and a contents page;",
                                    "one section per graph: its chart with every line, what it measures, any notes to keep in mind, and "
                                    "the report tables and pages its numbers came from;",
                                    "with AI write-ups, a short summary in each section and an executive summary at the front; any "
                                    "number in them that couldn't be matched to the data is highlighted;",
                                    "the extras you ticked (forecasts, the numbers tables, the forecast appendix)."]]),
        ], page="Reports"),
        about_card("About Reports", [
            "Build a printable PDF report from any of the Topics graphs, complete with charts, the numbers behind them, their "
            "sources and, if you like, forecasts and AI-drafted write-ups.",
            "Choose which graphs to include, give the report a title, and tick the extras you want. Each graph gets its own section "
            "with its chart, an explanation of what it measures, any caveats, and a list of the report tables its numbers came "
            "from, so readers can check them. Every published report and year is included.",
            "AI write-ups are drafted only from the numbers in the report, and every number in them is checked against the data; "
            "any number that can't be matched is highlighted in the PDF so readers know it wasn't confirmed.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Build a printable PDF report from any of the Topics graphs.", eyebrow="Explore"),
            subpages("reports", [Subpage("build", "Build a report", build), Subpage("about", "About", info)], tab),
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
        Output("report-ai-job", "data"),
        Output("report-ai-poll", "disabled"),
        Output("report-progress", "children"),
        Input("report-build", "n_clicks"),
        State(HUB, "data"),
        State("report-title", "value"),
        State("report-options", "value"),
        State("report-chart-type", "value"),
        State(FILTER_STORE, "data"),
        State("report-save", "value"),
        prevent_initial_call=True,
    )
    def build(_n, chosen, title, options, chart_type, filter_state, save=None):
        """Build PDF -> without AI write-ups, the PDF straight away; with them, the drafting starts in the background (the
        poll below takes over) so a slow model doesn't hold one of the web server's few threads for minutes."""
        options = sorted({o for o in as_strings(options) if o in {x["value"] for x in OPTIONS}})
        picked = [i for i in ind.catalog(repo) if i.id in set(as_strings(chosen))]
        title = as_text(title, 200)
        if not picked:
            return None, callout("Please pick at least one graph to include in the report.", tone="warn"), None, True, None
        plan = {"ids": [i.id for i in picked], "title": str(title or "Household Diary Study report")[:200], "options": options,
                "chart_type": chart_type, "filters": filter_state if isinstance(filter_state, dict) else {}, "save": "save" in (save or [])}
        if "ai" not in options:
            pdf, body = _make(repo, plan)
            return pdf, body, None, True, None
        if not auth.can("ai"):
            auth.audit("download report", category="security", target="AI write-ups", outcome="denied", detail={"needs": "ai"})
            return None, callout("AI write-ups need an Analyst, Reviewer, Administrator or Root account. Untick them to build the report "
                                 "without them.", tone="warn"), None, True, None
        provider = providers.get_provider()
        status = provider.status()  # one check: for Ollama each call is an HTTP request
        if not status.ready:
            return None, callout(f"AI write-ups are turned on, but the AI model isn't available right now: {status.message} "
                                 "Untick AI write-ups to build the report without them.", tone="warn"), None, True, None
        filters = HdsFilters.from_state(plan["filters"])
        work = []
        for indicator in picked:
            view = iv.compute(repo, indicator, None, "forecast" in options, filters)
            if view.chosen:
                work.append((indicator, writer.facts(indicator, view.lines(), view.results)))
        if not work:  # no graph has a line to write about: nothing for the AI to do
            pdf, body = _make(repo, plan)
            return pdf, body, None, True, None
        try:
            job = jobs.submit(_draft_all, provider, work, plan, owner=auth.current_user().id)
        except jobs.Busy as exc:
            return None, callout(str(exc), tone="warn"), None, True, None
        auth.audit("draft report write-ups", category="ai", target=plan["title"], detail={"model": provider.description, "graphs": len(work)})
        return (None, None, {"id": job, "graphs": len(work)}, False,
                callout(f"Drafting {len(work)} write-up{'s' if len(work) != 1 else ''} with {provider.description}. With a model on this "
                        "computer that can take several minutes; you can keep using the dashboard, but leave this page open.", tone="info"))

    @app.callback(
        Output("report-progress", "children", allow_duplicate=True),
        Output("report-ai-poll", "disabled", allow_duplicate=True),
        Output("report-ai-done", "data"),
        Input("report-ai-poll", "n_intervals"),
        State("report-ai-job", "data"),
        prevent_initial_call=True,
    )
    def drafting(_n, job):
        """Every 2 s while drafting -> how long it's taken; when done, the job's id for `finish` (only its owner can read it)."""
        user = auth.current_user()
        if user is None or not isinstance(job, dict):
            return None, True, no_update
        state = jobs.status(str(job.get("id")), owner=user.id)
        if state["state"] == "running":
            graphs = job.get("graphs") if isinstance(job.get("graphs"), int) else "the"
            return callout(f"Drafting {graphs} write-ups… ({state.get('seconds', 0)} s so far)", tone="info"), False, no_update
        if state["state"] != "done":
            return callout(f"The write-ups couldn't be drafted: {state.get('error', 'the job is no longer running')}", tone="warn"), True, no_update
        return callout("Write-ups drafted; building the PDF…", tone="info"), True, {"id": str(job.get("id"))}

    @app.callback(
        Output("report-download", "data", allow_duplicate=True),
        Output("report-result", "children", allow_duplicate=True),
        Output("report-progress", "children", allow_duplicate=True),
        Input("report-ai-done", "data"),
        prevent_initial_call=True,
    )
    def finish(done):
        """Drafting finished -> the PDF, from the job's own result: the drafts and the choices made when Build was pressed."""
        user = auth.current_user()
        if user is None or not isinstance(done, dict):
            return no_update, no_update, no_update
        state = jobs.status(str(done.get("id")), owner=user.id)
        if state["state"] != "done" or not isinstance(state.get("result"), dict):
            return no_update, callout("That report is no longer waiting to be built. Please build it again.", tone="warn"), None
        result = state["result"]
        pdf, body = _make(repo, result["plan"], result)
        return pdf, body, None


def _draft_all(provider, work: list, plan: dict) -> dict:
    """The background job: a write-up for each (indicator, facts) in `work`, then an executive summary across them. A failed
    write-up is noted and the rest carry on. Returns the drafts by indicator id, with the `plan` it was started with."""
    drafted, problems, titles = {}, [], {}
    combined = None
    for indicator, f in work:
        try:
            drafted[indicator.id] = writer.draft_section(provider, indicator, f)
            titles[indicator.id] = indicator.title
            combined = f if combined is None else combined.merge(f)
        except providers.AIError as exc:
            problems.append(f"{indicator.title}: {exc}")
    overview = None
    if len(drafted) >= 2:
        try:
            overview = writer.draft_overview(provider, {titles[k]: v for k, v in drafted.items()}, combined)
        except providers.AIError as exc:
            problems.append(f"Executive summary: {exc}")
    return {"plan": plan, "drafts": drafted, "overview": overview, "problems": problems, "model": provider.description}


def _make(repo: AnalyticsRepository, plan: dict, ai: dict | None = None) -> tuple:
    """(download, message) for a report `plan`, with the AI job's drafts in `ai` when there are any. Every number in a draft
    is checked again here against the facts as computed now, and the executive summary against the drafted sections' facts."""
    started = time.perf_counter()
    options, title, chart_type = set(plan["options"]), plan["title"], plan["chart_type"]
    filters = HdsFilters.from_state(plan["filters"])
    picked = [i for i in ind.catalog(repo) if i.id in set(plan["ids"])]
    drafts = (ai or {}).get("drafts") or {}
    problems = list((ai or {}).get("problems") or [])
    sections, combined = [], None
    for indicator in picked:
        view = iv.compute(repo, indicator, None, "forecast" in options, filters)
        section = report_pdf.Section(view, chart_type, include_table="tables" in options)
        if indicator.id in drafts and view.chosen:
            f = writer.facts(indicator, view.lines(), view.results)
            section.ai_text = drafts[indicator.id]
            section.ai_check = writer.check(section.ai_text, f)
            combined = f if combined is None else combined.merge(f)
        sections.append(section)
    drafted = [s for s in sections if s.ai_text]
    overview = (ai or {}).get("overview") if drafted else None
    overview_check = writer.check(overview, combined) if overview and combined is not None else None
    model = (ai or {}).get("model")
    try:
        pdf = report_pdf.build_pdf(title, sections, filters, overview=overview, overview_check=overview_check,
                                   ai_label=model if drafted else None, include_working="working" in options and "forecast" in options)
    except PdfError as exc:
        auth.audit("download report", category="report", target=title, outcome="failed", detail={"error": str(exc)})
        return None, callout(str(exc), tone="warn")

    flagged = sum(len(s.ai_check.unverified) for s in sections if s.ai_check) + (len(overview_check.unverified) if overview_check else 0)
    filename = f"hds-report-{time.strftime('%Y%m%d-%H%M')}.pdf"
    auth.audit("download report", category="report", target=filename,
               detail={"title": title, "indicators": [i.id for i in picked], "options": sorted(options), "ai_write_ups": len(drafted)})
    pages = page_count(pdf)
    summary = [html.Strong(f"Downloaded {filename}"),
               f": {pages} page{'s' if pages != 1 else ''} covering {len(sections)} graph{'s' if len(sections) != 1 else ''}, "
               f"built in {time.perf_counter() - started:.0f} seconds. Check your browser's downloads."]
    if drafted:
        summary.append(f" It includes {len(drafted)} AI write-up{'s' if len(drafted) != 1 else ''} by {model}"
                       + (f". {flagged} number{'s' if flagged != 1 else ''} in them couldn't be matched to the data and "
                          f"{'are' if flagged != 1 else 'is'} highlighted in the PDF, so please check them before sharing."
                          if flagged else ", and every number in them matches the data."))
    body = [html.P(summary, className="guide-text")]
    if plan.get("save"):
        try:
            item = library().save_bytes(auth.current_user(), "report", title, pdf, meta={
                "indicators": [i.id for i in picked], "options": sorted(options), "chart_type": chart_type, "filters": plan["filters"],
                "ai_write_ups": len(drafted)})
            body.append(saved_message(item))
        except LibraryError as exc:  # the download still goes ahead
            body.append(callout(f"The report downloaded, but a copy couldn't be kept in My files: {exc}", tone="warn"))
    if problems:
        body.append(callout("Some write-ups couldn't be drafted, so those sections appear without one: " + " ".join(problems), tone="warn"))
    return dcc.send_bytes(pdf, filename), html.Div(body)
