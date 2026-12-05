"""One indicator's own page (/topics/<indicator_id>), opened from a Topics card.

A large chart of every line, a picker to choose which lines show, an optional
five-year forecast (the same formulas as Trends), an AI write-up that
is checked against the numbers, the numbers, where they came from, and a PDF
export of the page as it stands. Not listed in the sidebar; the Topics cards
link here. The calculations live in `dashboard.indicator_view`, shared with the
PDF reports.
"""
from __future__ import annotations

import re
import time

from dash import Dash, Input, Output, State, dcc, html, no_update

from ai import providers, writer
from dashboard import command_hub as hub
from dashboard import forecast_explain, report_pdf
from dashboard import indicator_view as iv
from dashboard.auth import audit, can, current_user
from dashboard.library_view import register_save_chart, save_button, saved_message
from dashboard.components import (
    CHART_HOVER, CHART_TYPE, CTRL_K, OPEN_PAGE, PICK_MANY, SAVE_CHART, SORT_TABLE, Subpage, callout, chart_type_picker, data_table,
    explainer, graph, how_it_works, page_header, panel, subpages,
)
from dashboard.sources_view import source_library, source_line
from dashboard.state import FILTER_STORE, STATE_INPUTS, as_text, current_repo, library
from models import indicators as ind
from models import table_links
from models.library import LibraryError
from models.repository import AnalyticsRepository, HdsFilters
from utils import jobs
from utils.chrome_pdf import PdfError

PATH = "/topics/indicator"
PATH_TEMPLATE = "/topics/<indicator_id>"
NAME = "Topic"
ICON = "◈"
SECTION = "Explore"
PERMISSION = "explore"
NAV = False  # reached from the Topics cards
PARENT = "/dashboard"  # the sidebar highlights the Dashboard (its Topics tab lists these graphs) while this page is open

HORIZON = iv.HORIZON


def layout(indicator_id: str = None, tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Trend (lines, forecast, chart), Numbers (values and sources), Printed & converted (graphs with values carried over
    from older tables), Forecast working, Write-up & PDF, About this graph."""
    indicator = ind.find(current_repo(), indicator_id)
    back = dcc.Link("← All topics", href="/dashboard?tab=topics", className="topic-back")
    if indicator is None:
        return html.Div([back, callout("We couldn't find that graph. It may have been renamed or removed in a newer version of the "
                                       "data. Go back to the Topics page and pick a graph from there.", tone="warn")], className="stack")
    lines = hub.catalog([], [hub.item(line.name, line.name) for line in indicator.shown_lines], multi=True)
    trend = [
        html.Div(
            [
                hub.command_hub(
                    "topic-lines", "Lines shown", title=indicator.title, placeholder="Search the lines and pick as many as you like",
                    persist=False, value=[line.name for line in indicator.shown_lines], contents=lines, shortcut=True, class_name="span-2",
                ),
                html.Div(
                    [
                        html.Label("Forecast", className="field-label"),
                        dcc.Checklist(id="topic-forecast", options=[{"label": f" Show the next {HORIZON} years", "value": "on"}], value=[]),
                    ]
                ),
            ],
            className="card controls grid-3",
        ),
        panel(
            "Trend", graph("topic-chart", height=440),
            subtitle=f"Measured in {iv.unit_phrase(indicator.unit)}. Each point is the value for that year as printed "
                     "by the newest report that covered it. Hover over a point to see its exact value, or drag across the chart to zoom in.",
            actions=html.Div([chart_type_picker("topic-chart-type"), save_button("topic")], className="panel-actions-row"),
        ),
        html.Div(id="topic-source-line"),
        html.Div(id="topic-notes"),
    ]
    numbers = [
        panel("The numbers", data_table("topic-table"),
              subtitle="Every value drawn on the chart, one row per year with the newest year first. Select a column heading to sort by it."),
        panel("Where this comes from", html.Div(id="topic-sources", className="topic-sources"),
              subtitle="The report tables that supplied these numbers, with the pages they're printed on. Open a report at its page "
                       "to check any value against the original, or download the whole PDF."),
    ]
    printed = [
        html.Div(id="topic-compare-note"),
        panel("Printed and converted", data_table("topic-compare", page_size=25),
              subtitle="Every value drawn on the chart beside the number as the report printed it, the table it was printed in, and "
                       "how it was carried over when the newest reports renamed or re-measured the table. Select a heading to sort."),
        panel("Household counts used", data_table("topic-households"),
              subtitle="The number of U.S. households (millions) that national totals were divided by to give per-household figures, "
                       "and where each count comes from."),
        panel("How these figures were put together", explainer(list(table_links.EXPLAINED)),
              subtitle="Why some years were converted, and how."),
    ] if _linked(indicator) else None
    working = [
        panel(
            "How the forecast is calculated",
            html.Div(id="topic-explain"),
            subtitle="Forecasts are calculated in plain sight. For each line you can see the formula used, the numbers it was "
                     "fitted with, how it was chosen over the alternatives, and how its likely range was worked out. Turn the "
                     "forecast on under Trend to see it.",
        ),
    ]
    write_up = [
        panel(
            "AI write-up",
            html.Div(
                [
                    html.Div([html.Div(id="topic-ai-status", className="ai-status"),
                              html.Button("✦  Draft with AI", id="topic-ai-draft", className="btn btn-primary", n_clicks=0)],
                             className="ai-bar"),
                    html.Div(id="topic-ai-error"),
                    dcc.Store(id="topic-ai-job"), dcc.Interval(id="topic-ai-poll", interval=1500, disabled=True),
                    dcc.Textarea(id="topic-ai-text", className="ai-text", placeholder="Select \"Draft with AI\" for a first draft, or write your own summary here. Whatever is in this box goes into the PDF export, and every number you type is checked against the data as you write."),
                    html.Div(id="topic-ai-check", className="ai-check"),
                ],
                className="stack-tight",
            ),
            subtitle="A short written summary of this graph. The AI is given only the numbers shown on this page, so it can't draw "
                     "on outside sources. You can edit the draft freely, and any number that doesn't match the data is flagged so "
                     "you can fix it before exporting.",
        ),
        panel(
            "Export as PDF",
            html.Div(
                [
                    dcc.Checklist(id="topic-save", options=[{"label": " Keep a copy in My files so I can download it again later", "value": "save"}],
                                  value=["save"], className="option-list", persistence=True, persistence_type="session"),
                    html.Button("⤓  Export this page as PDF", id="topic-export", className="btn btn-primary", n_clicks=0),
                    dcc.Loading(html.Div(id="topic-export-status", className="export-status"), type="dot", color="#22d3ee"),
                    dcc.Download(id="topic-download"),
                ],
                className="export-row",
            ),
            subtitle="A report of this graph as you've set it up: the lines and chart type chosen under Trend, the forecast and its "
                     "working if it's on, the numbers, the sources with their report pages, and the write-up above. A copy kept in My "
                     "files can be downloaded again at any time, there or from the PDF library on the Overview page.",
        ),
    ]
    return html.Div(
        [
            back,
            page_header(indicator.title, indicator.question, eyebrow=indicator.topic),
            dcc.Store(id="topic-id", data=indicator.id),
            subpages("topic", [
                Subpage("trend", "Trend", trend),
                Subpage("numbers", "Numbers & sources", numbers),
                Subpage("printed", "Printed & converted", printed or [html.Div(id="topic-compare-note"),
                                                                     html.Div([data_table("topic-compare"), data_table("topic-households")],
                                                                              hidden=True)]),
                Subpage("forecast", "Forecast working", working),
                Subpage("write-up", "Write-up & PDF", write_up),
                Subpage("about", "About this graph", [_how(), _about(indicator), _retire(indicator) if can("contribute") else None]),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """The page's callbacks: retiring the graph, then the chart and table, the AI write-up and the PDF export."""
    _register_retire(app, repo)
    _register_main(app, repo)


def _register_retire(app: Dash, repo: AnalyticsRepository) -> None:
    """Propose retiring this graph -> a draft change request that removes it (needs "contribute", checked here: the page is
    open to viewers)."""
    from dashboard import change_view as cv
    from models import changes

    @app.callback(Output("topic-retire-msg", "children"), Input("topic-retire", "n_clicks"), State("topic-id", "data"),
                  State("topic-retire-why", "value"), prevent_initial_call=True)
    def retire(_n, graph_id, why):
        """Propose retiring this graph -> a draft request to remove it, for the person to submit from Requests."""
        if not can("contribute"):
            audit("propose retiring a graph", category="security", outcome="denied", detail={"needs": "contribute"})
            return callout("Retiring a graph needs an account that can propose changes.", tone="warn")
        graph = ind.find(repo, graph_id) if isinstance(graph_id, str) else None
        if graph is None:
            return callout("That graph is no longer published.", tone="warn")
        why = (why or "").strip()[:300] if isinstance(why, str) else ""
        return cv.save(repo, [changes.remove_indicator(graph.id)], f"Retire the Topics graph “{graph.title}”"[:200],
                       why or "Proposed from the graph's own page.", submit=False)


def _register_main(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for the chart and table, the AI write-up and its check, and the PDF export."""
    hub.register(app, "topic-lines")
    register_save_chart(app, "topic", "topic-chart", [State("topic-id", "data")],
                        lambda indicator_id: getattr(ind.find(repo, indicator_id), "title", "Topic chart"), page="topic")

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
        Output("topic-source-line", "children"),
        Output("topic-compare", "data"),
        Output("topic-compare", "columns"),
        Output("topic-households", "data"),
        Output("topic-households", "columns"),
        Output("topic-compare-note", "children"),
        Input("topic-lines", "data"),
        Input("topic-forecast", "value"),
        Input("topic-chart-type", "value"),
        *STATE_INPUTS,
        State("topic-id", "data"),
    )
    def show_indicator(lines, forecast_on, chart_type, filter_state, _refresh, indicator_id):
        """Lines, forecast, chart type or filters -> chart, notes (with the carried-over warning), table, sources (with PDF links),
        working, the source line, and the Printed & converted tables."""
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None:
            return iv.figure(iv.View(None, None, [])), None, [], [], None, None, None, [], [], [], [], None  # type: ignore[arg-type]
        available = source_library().available()
        if not view.chosen:
            message = "Pick at least one line above to draw the chart" if not lines else "None of the chosen lines has any published data yet"
            return iv.figure(view, empty_message=message), None, [], [], iv.sources(view, available), None, None, [], [], [], [], None
        caveats, notes = view.caveats, view.notes
        warn = [callout(table_links.WARNING + " The Printed & converted tab shows each number as printed and how it was carried over.",
                        tone="warn")] if view.linked else []
        note_box = html.Div(warn + [callout(" ".join(caveats))] + ([callout(" ".join(notes), tone="warn")] if notes else []),
                            className="stack") if caveats or notes or warn else None
        compare_rows, compare_cols = iv.comparison(view)
        counts = iv.households_used(view, repo.link_build.households if repo.link_build else {})
        count_cols = [{"name": "Year", "id": "year", "type": "numeric"}, {"name": "Households (millions)", "id": "millions", "type": "numeric"},
                      {"name": "Where the count comes from", "id": "source"}]
        compare_note = (callout(table_links.WARNING, tone="warn") if view.linked else
                        callout("Every number on this graph is used exactly as printed; none was carried over from an older table."))
        rows, columns = iv.table(view)
        if view.forecast:
            explain = forecast_explain.explain(view.results, percent=view.indicator.percent)
        else:
            explain = html.P(
                f"No forecast is being shown right now. Tick \"Show the next {HORIZON} years\" at the top of the page to add one; "
                "this panel will then show the formula used for each line, the numbers it was fitted with, and how its likely range "
                "was worked out. The reported values on the chart are not calculated at all: each year is the value printed by the "
                "newest report that covered it, as listed under \"Where this comes from\" on the Numbers & sources tab.",
                className="guide-text",
            )
        return (iv.figure(view, chart_type), note_box, rows, columns, iv.sources(view, available), explain,
                source_line(view.sources, available, "Numbers & sources"), compare_rows, compare_cols, counts,
                count_cols if counts else [], compare_note)

    @app.callback(Output("topic-ai-status", "children"), Output("topic-ai-draft", "disabled"), Input("topic-id", "data"))
    def ai_status(_indicator_id):
        """The model's status next to the Draft button; the button is off for accounts without the "ai" permission."""
        if not can("ai"):
            return html.Span([html.I(className="ai-dot off"), "AI write-ups need an Analyst, Reviewer, Administrator or Root account. "
                                                               "You can still write your own summary in the box below."]), True
        return status_line()

    @app.callback(
        Output("topic-ai-job", "data"),
        Output("topic-ai-poll", "disabled"),
        Output("topic-ai-error", "children"),
        Input("topic-ai-draft", "n_clicks"),
        State("topic-lines", "data"),
        State("topic-forecast", "value"),
        State(FILTER_STORE, "data"),
        State("topic-id", "data"),
        prevent_initial_call=True,
    )
    def draft(_n, lines, forecast_on, filter_state, indicator_id):
        """Draft with AI -> the write-up starts in the background (a model can take minutes, which would hold one of the web
        server's few threads); the poll below puts it in the box."""
        # This page is open to viewers (PERMISSION = "explore"), but AI write-ups are an "ai" permission (they tie up
        # the model for minutes; see auth/users.py). A disabled button isn't enough: the callback can be called directly.
        if not can("ai"):
            audit("draft AI write-up", category="security", target=indicator_id or "", outcome="denied", detail={"needs": "ai"})
            return None, True, callout("AI write-ups need an Analyst, Reviewer, Administrator or Root account. Ask an administrator "
                                       "if you need access.", tone="warn")
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None or not view.chosen:
            return None, True, callout("There is nothing to write about yet. Pick at least one line that has data, then try again.", tone="warn")
        provider = providers.get_provider()
        status = provider.status()
        if not status.ready:
            return None, True, callout(f"The AI model isn't available right now: {status.message}", tone="warn")
        try:
            job = jobs.submit(writer.draft_section, provider, view.indicator, writer.facts(view.indicator, view.lines(), view.results),
                              owner=current_user().id)
        except jobs.Busy as exc:
            return None, True, callout(str(exc), tone="warn")
        audit("draft AI write-up", category="ai", target=view.indicator.id, detail={"model": provider.description})
        return {"id": job, "model": provider.description}, False, callout(f"Drafting with {provider.description}…", tone="info")

    @app.callback(
        Output("topic-ai-text", "value"),
        Output("topic-ai-error", "children", allow_duplicate=True),
        Output("topic-ai-poll", "disabled", allow_duplicate=True),
        Input("topic-ai-poll", "n_intervals"),
        State("topic-ai-job", "data"),
        prevent_initial_call=True,
    )
    def drafted(_n, job):
        """Every 1.5 s while drafting -> how long it's taken; when done, the draft in the box (only its owner can read it)."""
        user = current_user()
        if user is None or not isinstance(job, dict):
            return no_update, None, True
        state = jobs.status(str(job.get("id")), owner=user.id)
        model = str(job.get("model") or "the AI model")[:100]
        if state["state"] == "running":
            return no_update, callout(f"Drafting with {model}… ({state.get('seconds', 0)} s so far)", tone="info"), False
        if state["state"] != "done":
            return no_update, callout(f"The write-up couldn't be drafted: {state.get('error', 'it is no longer running')}", tone="warn"), True
        return str(state["result"]), html.Div(f"Drafted by {model}. Read it through and edit anything that doesn't sound right "
                                              "before you export.", className="ai-note"), True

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
        text = as_text(text, 20_000)
        if not text.strip():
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
        State("topic-save", "value"),
        prevent_initial_call=True,
    )
    def export(_n, lines, forecast_on, chart_type, text, filter_state, indicator_id, save=None):
        """Export -> the page as a one-section PDF, with the write-up if there is one."""
        view = view_for(indicator_id, lines, forecast_on, filter_state)
        if view is None:
            return None, "That graph no longer exists, so there is nothing to export."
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
        pages = page_count(pdf)
        status = [html.Span(f"Downloaded {filename} ({pages} page{'s' if pages != 1 else ''}). Check your browser's downloads.")]
        if "save" in (save or []):  # kept, so it can be downloaded again any time (My files, or Overview's PDF library)
            try:
                item = library().save_bytes(current_user(), "report", f"{view.indicator.title} ({time.strftime('%Y-%m-%d')})", pdf,
                                            meta={"indicators": [view.indicator.id], "lines": lines, "forecast": bool(forecast_on),
                                                  "chart_type": chart_type, "via": "topic page"})
                status.append(saved_message(item))
            except LibraryError as exc:  # the download still goes ahead
                status.append(callout(f"The report downloaded, but a copy couldn't be kept in My files: {exc}", tone="warn"))
        return dcc.send_bytes(pdf, filename), html.Div(status, className="stack-sm")


def _how():
    """The "How this page works" card: the same for every graph's page."""
    return how_it_works([
        ("Choose the lines", [PICK_MANY, CTRL_K, "Lines shown starts with every line of the graph ticked. Untick lines to compare "
                                                 "fewer, and the chart, numbers and sources all follow your choice."]),
        ("Add a forecast", [f"Tick “Show the next {HORIZON} years” to extend each line with a forecast: a dashed line, with a shaded band "
                            "for the range the value is likely to fall in. The Forecast working tab then shows how each line's forecast was "
                            "calculated. Untick it to go back to the printed values only."]),
        ("Read the chart", ["The years run along the bottom and the values up the side, in the units named above the chart. Each line is "
                            "its own colour. Notes under the chart point out anything to keep in mind, such as a change in how a "
                            "question was asked.", CHART_HOVER, CHART_TYPE]),
        ("Save the chart and check its source", [SAVE_CHART, "The line under the chart names the newest report table it uses.", OPEN_PAGE]),
        ("The Numbers & sources tab", ["The numbers: every value on the chart, one row per year, newest first, with a column per line "
                                       "(printed values only: the forecast's figures are on the Forecast working tab). " + SORT_TABLE,
                                       "Where this comes from: every report table that supplied a value, with its pages and links to open "
                                       "or download the report."]),
        ("The Forecast working tab", ["With the forecast on, there's one section per line (click its name to open it): the formula "
                                      "used, the numbers it was fitted with, the forecast values year by year with their likely range, "
                                      "and why that formula was picked over the others. “What the five formulas do” explains each one "
                                      "in plain words. With the forecast off, the tab says how to turn it on."]),
        ("The Write-up & PDF tab", [["Draft with AI writes a short summary from the numbers on this page only (Analyst, Reviewer, "
                                     "Administrator and Root accounts). It takes a little while; the status next to the button says "
                                     "whether the AI is ready.",
                                     "You can edit the summary, or write your own, in the box. Every number in it is checked against the "
                                     "data as you type, and any that don't match are flagged underneath.",
                                     "Export this page as PDF makes a report of the graph as you've set it up: the lines and chart type, "
                                     "the forecast and its working if it's on, the numbers, the sources and your summary. Leave “Keep a "
                                     "copy in My files” ticked to be able to download it again later."]]),
        ("The Printed & converted tab", ["For graphs that reach into the redesigned FY2024 and FY2025 reports: every value drawn beside "
                                         "the number as printed, the table it came from, and how it was carried over (renamed, added up, "
                                         "or divided by the number of households), with the household counts used. " + SORT_TABLE]),
        ("The About this graph section below", ["Explains what this particular graph measures, why it was chosen and how to read it, "
                                                "and, where older years were converted, how that was done."]),
    ], page="this page")


def _retire(indicator: ind.Indicator) -> html.Section:
    """For accounts that propose changes: retire this graph from Topics (a change request a reviewer approves). Graphs aren't
    edited in place any more; a wrong number is fixed in Add data, and a better graph is made with Make a graph."""
    return panel("Retire this graph", html.Div([
        html.P("If this graph is no longer useful, propose taking it off the Topics tab. A reviewer approves it first, and it can be "
               "brought back by rolling back the data version. To show the numbers differently, make a new graph with Make a graph.",
               className="dcard-note"),
        html.Div([dcc.Input(id="topic-retire-why", type="text", maxLength=300, className="text-input", placeholder="Why (for the reviewer)"),
                  html.Button("Propose retiring this graph", id="topic-retire", n_clicks=0, className="btn btn-ghost btn-small")],
                 className="whatif-actions"),
        html.Div(id="topic-retire-msg"),
    ], className="stack-sm"), class_name="topic-retire")


def _about(indicator: ind.Indicator):
    """The "About this graph" panel: what it measures, why it was chosen and how to read it (built-in graphs), else the question."""
    text = ind.about(indicator)
    if text:
        body = explainer([("What it measures", text.get("what")), ("Why this graph", text.get("why")), ("How to read it", text.get("read"))])
    else:
        by = f"It was made by {indicator.author}" if indicator.author else "It was made by someone on the team"
        body = explainer([("What it measures", indicator.question),
                          ("Where it comes from", by + " and approved by a reviewer before it was published. Its lines are listed "
                                                  "under \"Lines shown\" on the Trend tab, and its source tables under \"Where this comes from\" on the Numbers tab.")])
    about = panel("About this graph", body, subtitle="What this graph shows, why it is on the Topics page, and what to look for when you read it.")
    if not _linked(indicator):
        return about
    return html.Div([about, panel("How the 2024 and 2025 figures were put together", explainer(list(table_links.EXPLAINED)),
                                  subtitle="This graph joins the redesigned FY2024 and FY2025 reports to the earlier ones. Read this before "
                                           "comparing years on either side of 2024.")], className="stack")


def _linked(indicator: ind.Indicator) -> bool:
    """Whether the graph reads a table that older series are carried into (models/table_links.py)."""
    keys = set(indicator.title_keys) | {k for line in indicator.lines for k in line.title_keys}
    return bool(keys & table_links.targets())


def status_line():
    """(status text, draft button disabled) for the configured AI provider."""
    status = providers.get_provider().status()
    return html.Span([html.I(className=f"ai-dot {'on' if status.ready else 'off'}"), status.message]), not status.ready


def check_display(check: writer.Check):
    """The number check's result as a line under the write-up, with unmatched numbers highlighted."""
    if not check.verified and not check.unverified:
        return html.Span("There are no numbers in the text to check.", className="ai-ok")
    if check.ok:
        return html.Span(f"✓ All {len(check.verified)} number{'s' if len(check.verified) != 1 else ''} in the text match the data.", className="ai-ok")
    return html.Div(
        [
            html.Span(f"⚠ {len(check.unverified)} number{'s' if len(check.unverified) != 1 else ''} couldn't be matched to the data: ", className="ai-bad"),
            *[html.Mark(t, className="ai-flag") for t in check.unverified],
            html.Span(f" ({len(check.verified)} matched.) Please check or correct these before exporting. If you export anyway, "
                      "they are highlighted in the PDF so readers know they weren't confirmed.", className="ai-hint"),
        ]
    )


def page_count(pdf: bytes) -> int:
    """Pages in a PDF, counted from its page objects (good enough for a status line)."""
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))
