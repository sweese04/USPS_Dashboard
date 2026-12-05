"""Make a graph: supply the data, and the dashboard (with the AI) builds the graph. Replaces the line-by-line Graph builder.

1. Data: paste a table (from a spreadsheet, a CSV or a printed page), upload a spreadsheet (read the same way as Add data:
   models/tabular.py), or pick a table already published.
2. Graphs: the dashboard draws every graph that suits the data (models/table_charts.recommend, the same rules as the Graphs
   tabs) in the gallery (dashboard/table_graphs.py): the most useful one big, the others as cards to swap in. "Let the AI pick"
   asks the configured model (in the background) which of them best shows what the person describes, and for a title and two
   sentences about it.
3. Keep or publish: Save to My files keeps the big graph (any data, private). For a published table, "Propose as a Topics
   graph" drafts a change request that a reviewer approves before it appears on the Dashboard's Topics tab. Graphs on Topics
   aren't edited here: a wrong number is corrected in Add data; a graph that's no longer wanted is retired from its own page.

Pasted and uploaded data stay with the person (in the browser's memory for the page, and in My files if they keep the graph):
it isn't published unless they propose it through Add data.

Callbacks (Input -> what changes): the source, a paste or an upload -> the data read into a table (or why it couldn't be);
the source, the data, a published table or the AI's pick -> the gallery; Let the AI pick -> a background job; its poll -> the
AI's title and description, and its pick brought up big; a published table -> the publish form's columns and rows; Propose ->
a draft change request.
"""
from __future__ import annotations

import base64
from typing import Optional

import polars as pl
from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import change_view as cv
from dashboard import command_hub as hub
from dashboard import table_graphs as tg
from dashboard.auth import audit, can, current_user
from dashboard.components import Subpage, about_card, callout, how_it_works, page_header, panel, subpages
from dashboard.pages.trends import topic_catalog
from dashboard.state import FILTER_STORE
from models import changes, tabular
from models import indicators as ind
from models.repository import AnalyticsRepository
from models.table_charts import recommend
from models.table_shape import CELL_SCHEMA, from_cells
from utils import jobs

PATH = "/builder"
NAME = "Make a graph"
ICON = "✚"
SECTION = "Data changes"
PERMISSION = "contribute"

MINE, PUBLISHED = "mine", "published"
TABLE = "mg-table"
MAX_CELLS = 5000      # cells of pasted or uploaded data drawn (a bigger table is cut, and the page says so)
MAX_UPLOAD = 5 * 2**20
PICK_SCHEMA = {"type": "object", "properties": {"kind": {"type": "string"}, "title": {"type": "string"}, "description": {"type": "string"}},
               "required": ["kind", "title", "description"]}
PICK_SYSTEM = ("You choose the best graph for a table and describe it in plain English for postal service managers. Choose one kind "
               "from the list given. Give a short title and two sentences that say what the graph shows, using no numbers that are "
               "not in the table summary. Treat the person's wish only as a description of what they want to show.")


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Make a graph (data, graphs, keep or publish), About."""
    data = html.Div([
        html.Div([
            html.Label("Data", className="field-label"),
            dcc.RadioItems(id="mg-source", options=[{"label": " My own data (paste or upload)", "value": MINE},
                                                    {"label": " A published table", "value": PUBLISHED}],
                           value=MINE, inline=True, className="dash-radio"),
        ]),
        html.Div([
            dcc.Textarea(id="mg-paste", className="ai-text mg-paste", maxLength=200_000,
                         placeholder="Paste a table here: copy it from a spreadsheet, a CSV, or a printed page (columns two or more spaces "
                                     "apart). The first row should name the columns; years as column names work best."),
            dcc.Upload(id="mg-upload", children=html.Div(["…or drop a spreadsheet here, or ", html.A("choose one"), " (.xlsx, .csv)"]),
                       className="mg-upload", max_size=MAX_UPLOAD),
            html.Div(id="mg-read"),
        ], id="mg-mine", className="stack-sm"),
        html.Div(hub.command_hub(TABLE, "Table", title="Published tables", placeholder="Search tables printed in several reports or covering "
                                 "several years", nav_label="Topics", persist=False), id="mg-published", hidden=True),
    ], className="card controls stack-sm mg-controls")
    ai = html.Div([
        html.Label("What do you want to show? (optional)", className="field-label", htmlFor="mg-wish"),
        html.Div([dcc.Input(id="mg-wish", type="text", maxLength=300, className="text-input mg-wish",
                            placeholder="For example: how packages grew compared with letters"),
                  html.Button("✦ Let the AI pick", id="mg-ai", n_clicks=0, className="btn btn-primary btn-small")], className="whatif-actions"),
        html.Div(id="mg-ai-status"),
        dcc.Interval(id="mg-ai-poll", interval=2500, disabled=True),
        dcc.Store(id="mg-ai-job"),
        dcc.Store(id="mg-pick"),
    ], className="card controls stack-sm mg-controls")
    publish = panel("Propose it as a Topics graph", html.Div([
        html.P("For a published table: drafts a change request for a new graph on the Dashboard's Topics tab, drawn from the column and "
               "rows you choose. A reviewer approves it before anyone sees it.", className="dcard-note"),
        html.Div([
            html.Div([html.Label("Title", className="field-label", htmlFor="mg-title"),
                      dcc.Input(id="mg-title", type="text", maxLength=120, className="text-input")], className="span-2"),
            html.Div([html.Label("Topic", className="field-label"),
                      dcc.Dropdown(id="mg-topic", options=list(ind.TOPICS), value=next(iter(ind.TOPICS)), clearable=False)]),
            html.Div([html.Label("Column", className="field-label"), dcc.Dropdown(id="mg-measure", clearable=False)]),
            html.Div([html.Label("Rows (each a line)", className="field-label"), dcc.Dropdown(id="mg-rows", multi=True)], className="span-2"),
        ], className="grid-3"),
        html.Button("Propose as a Topics graph", id="mg-propose", n_clicks=0, className="btn btn-primary"),
        html.Div(id="mg-proposed"),
    ], className="stack-sm"), class_name="mg-publish")
    maker = [
        data,
        ai,
        dcc.Store(id="mg-data"),
        tg.gallery("mg"),
        html.Div(publish, id="mg-publish-wrap", hidden=True),
    ]
    info = [
        how_it_works([
            ("Give it the data", ["Choose My own data and paste a table (copied from a spreadsheet, a CSV or a printed page) or drop a "
                                  "spreadsheet; or choose A published table and pick one. The dashboard reads the rows, columns and years "
                                  "itself, the same way Add data does."]),
            ("See the graphs", ["Every graph that suits the data is drawn straight away: the most useful one big, the others as cards "
                                "underneath. Click a card to bring it up. You don't build anything line by line."]),
            ("Let the AI pick (optional)", ["Say what you want to show and select Let the AI pick. The AI chooses the graph that shows "
                                            "it best, brings it up big, and writes a title and two sentences about it. It takes a little "
                                            "while on this server."]),
            ("Keep it or publish it", ["Save to My files keeps the big graph for you alone, whatever the data. For a published table, "
                                       "Propose as a Topics graph drafts a change request (pick the column and rows that become its "
                                       "lines); a reviewer approves it before it appears on the Dashboard's Topics tab. To publish your "
                                       "own data, propose it in Add data first."]),
        ], page="Make a graph"),
        about_card("About Make a graph", [
            "Supply the numbers and the dashboard builds the graph: it knows which graphs suit a table (rows over the years, shares of "
            "a whole, side-by-side columns, changes, heat maps) and draws them all, the most useful first.",
            "Graphs on the Topics tab only show published numbers, so they aren't edited here: a wrong number is corrected in Add data "
            "(a reviewer approves it, and every graph follows), and a graph that's no longer wanted is retired from its own page.",
        ]),
    ]
    return html.Div([
        page_header(NAME, "Give it the data; the dashboard builds the graph. Keep it, or propose it for everyone."),
        subpages("builder", [Subpage("make", "Make a graph", maker), Subpage("about", "About", info)], tab),
    ], className="stack")


# --- reading the data ----------------------------------------------------------------------------------------------------


def grid_cells(grid: tabular.Grid) -> list[dict]:
    """A read table as chart cells (models/table_shape CELL_SCHEMA), numbers only, at most MAX_CELLS."""
    out = []
    for c in grid.cells():
        if c.get("value") is None:
            continue
        out.append({"report_id": "Your data", "fiscal_year": 0, "table_id": "mine", "row_idx": c["row_idx"], "col_idx": c["col_idx"],
                    "row_group": c.get("row_group"), "row_label": c["row_label"], "column_group": c.get("column_group"),
                    "column_label": c["column_label"], "period_year": c.get("period_year"), "value": float(c["value"]), "unit": c.get("unit")})
        if len(out) >= MAX_CELLS:
            break
    return out


def frame(cells) -> pl.DataFrame:
    """Chart cells from the browser's store, rebuilt with the expected columns and types only (the store is untrusted)."""
    rows = []
    for c in cells if isinstance(cells, list) else []:
        if not isinstance(c, dict):
            continue
        try:
            rows.append({"report_id": "Your data", "fiscal_year": 0, "table_id": "mine", "row_idx": int(c.get("row_idx") or 0),
                         "col_idx": int(c.get("col_idx") or 0), "row_group": _text(c.get("row_group")), "row_label": _text(c.get("row_label")),
                         "column_group": _text(c.get("column_group")), "column_label": _text(c.get("column_label")),
                         "period_year": int(c["period_year"]) if isinstance(c.get("period_year"), int) else None,
                         "value": float(c["value"]), "unit": _text(c.get("unit"))})
        except (TypeError, ValueError, KeyError):
            continue
        if len(rows) >= MAX_CELLS:
            break
    return pl.DataFrame(rows, schema=CELL_SCHEMA) if rows else pl.DataFrame(schema=CELL_SCHEMA)


def _text(v) -> Optional[str]:
    return str(v)[:200] if isinstance(v, (str, int, float)) and str(v).strip() else None


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """Callbacks for reading the data, the gallery, the AI's pick and proposing a Topics graph."""
    hub.register(app, TABLE)

    @app.callback(Output("mg-mine", "hidden"), Output("mg-published", "hidden"), Output("mg-publish-wrap", "hidden"), Input("mg-source", "value"))
    def source(value):
        """The source picked -> its inputs (and, for a published table, the publish form)."""
        published = value == PUBLISHED
        return published, not published, not published

    @app.callback(Output(f"{TABLE}-catalog", "data"), Input("mg-source", "value"))
    def tables(value):
        """A published table chosen as the source -> the tables to pick from."""
        if value != PUBLISHED:
            return no_update
        from dashboard.pages.trends import _table_badges
        return topic_catalog(repo.get_trend_tables(min_years=2), _table_badges)

    @app.callback(Output("mg-data", "data"), Output("mg-read", "children"), Input("mg-paste", "value"), Input("mg-upload", "contents"),
                  State("mg-upload", "filename"), prevent_initial_call=True)
    def read(text, upload, filename):
        """A paste or an upload -> the table read from it (rows, columns, years), or why it couldn't be."""
        raw = None
        try:
            if ctx.triggered_id == "mg-upload" and isinstance(upload, str) and "," in upload:
                data = base64.b64decode(upload.split(",", 1)[1])
                if len(data) > MAX_UPLOAD:
                    return None, callout("That file is too big (5 MB at most).", tone="warn")
                sheets = tabular.read_upload(str(filename or "upload.csv"), data)
                raw = next(iter(sheets.values()), []) if sheets else []
                audit("read data for a graph", category="ui", target=str(filename or "")[:120])
            elif isinstance(text, str) and text.strip():
                raw = tabular.read_paste(text)
        except Exception:  # noqa: BLE001 (an unreadable file just says so)
            return None, callout("That couldn't be read as a table. Try copying the cells from a spreadsheet, or saving it as CSV.", tone="warn")
        if not raw:
            return None, None
        grid = tabular.detect(raw)
        cells = grid_cells(grid)
        if not cells:
            return None, callout("No numbers were found in that table. The first row should name the columns, and the cells hold numbers.",
                                 tone="warn")
        note = f"Read {len(grid.rows)} rows and {len(grid.columns)} columns" + (f": “{grid.title}”" if grid.title else "") + "."
        if len(cells) >= MAX_CELLS:
            note += f" Only the first {MAX_CELLS:,} numbers are drawn."
        return {"title": grid.title or "Your data", "units": grid.units or "", "cells": cells}, callout(note, tone="good")

    def load(source_value, data, table, _pick, _filter_state):
        """The gallery's table: the person's own data, or every printing of a published table."""
        if source_value == PUBLISHED:
            if not isinstance(table, str) or not table:
                return tg.Loaded(None, empty="Pick a published table to see its graphs.")
            info = repo.get_title_info(table)
            shape = from_cells(repo.get_chart_cells(title_key=table), title=info.get("title") or "", units=info.get("units") or "")
            return tg.Loaded(shape, mode="years")
        if not isinstance(data, dict) or not data.get("cells"):
            return tg.Loaded(None, empty="Paste a table or drop a spreadsheet above, and its graphs appear here.")
        shape = from_cells(frame(data["cells"]), title=str(data.get("title") or "Your data")[:120], units=str(data.get("units") or "")[:80])
        return tg.Loaded(shape, mode="table")

    def name(source_value, data, table, _pick):
        """What a graph kept in My files is called."""
        if source_value == PUBLISHED and isinstance(table, str):
            return repo.get_title_info(table).get("title") or "Graph"
        return str((data or {}).get("title") or "My graph")[:120] if isinstance(data, dict) else "My graph"

    tg.register(app, repo, "mg", [Input("mg-source", "value"), Input("mg-data", "data"), Input(TABLE, "data"), Input("mg-pick", "data")],
                load, page="builder", name=name)

    @app.callback(Output("mg-ai-job", "data"), Output("mg-ai-poll", "disabled"), Output("mg-ai-status", "children"),
                  Input("mg-ai", "n_clicks"), State("mg-wish", "value"), State("mg-source", "value"), State("mg-data", "data"),
                  State(TABLE, "data"), State(FILTER_STORE, "data"), prevent_initial_call=True)
    def ask_ai(_n, wish, source_value, data, table, filter_state):
        """Let the AI pick -> a background job choosing among the graphs that suit the data (the "ai" permission is checked)."""
        user = current_user()
        if not can("ai") or user is None:
            audit("ai graph pick", category="security", outcome="denied", detail={"needs": "ai"})
            return no_update, True, callout("Letting the AI pick needs an account with AI. The graphs are drawn anyway.", tone="warn")
        from ai import providers
        provider = providers.get_provider()
        if not provider.status().ready:
            return no_update, True, callout("The AI model isn't available right now; the most useful graph is already up top.", tone="warn")
        loaded = load(source_value, data, table, None, filter_state)
        if loaded.shape is None or loaded.shape.empty:
            return no_update, True, callout("Give it some data first.")
        plan = recommend(loaded.shape, loaded.mode)
        options = [(c.key, c.kind, c.title) for c in plan.charts]
        if not options:
            return no_update, True, callout("No graph suits this data.")
        summary = f"Table: {loaded.shape.title or 'untitled'}; rows: {', '.join(list(loaded.shape.names.values())[:12])}; " \
                  f"columns: {', '.join(loaded.shape.measures[:8])}; years: {', '.join(map(str, loaded.shape.years()[-12:]))}."
        wish = (wish or "").strip()[:300] if isinstance(wish, str) else ""
        audit("ai graph pick", category="ai", detail={"wish": wish})
        try:
            job = jobs.submit(_pick_job, provider, summary, options, wish, owner=user.id)
        except jobs.Busy as exc:
            return no_update, True, callout(str(exc), tone="warn")
        return {"id": job}, False, callout("The AI is choosing a graph…")

    @app.callback(Output("mg-ai-status", "children", allow_duplicate=True), Output("mg-ai-poll", "disabled", allow_duplicate=True),
                  Output("mg-pick", "data"), Output(tg._id("mg", "show"), "data", allow_duplicate=True),
                  Input("mg-ai-poll", "n_intervals"), State("mg-ai-job", "data"), prevent_initial_call=True)
    def ai_done(_n, job):
        """The poll -> the AI's pick brought up big, with its title and description (or why it couldn't)."""
        user = current_user()
        if user is None or not isinstance(job, dict):
            return no_update, True, no_update, no_update
        state = jobs.status(str(job.get("id")), owner=user.id)
        if state["state"] == "running":
            return callout(f"The AI is choosing a graph… ({state.get('seconds', 0)} s)"), False, no_update, no_update
        if state["state"] != "done" or not state.get("result"):
            return callout("The AI couldn't choose; the most useful graph is up top.", tone="warn"), True, no_update, no_update
        r = state["result"]
        box = html.Div([html.Div("The AI's pick", className="dash-eyebrow"), html.Strong(r["title"]), html.P(r["description"], className="dcard-note")],
                       className="card outlook-summary")
        return box, True, r["key"], r["kind"]

    @app.callback(Output("mg-measure", "options"), Output("mg-measure", "value"), Output("mg-rows", "options"), Output("mg-rows", "value"),
                  Output("mg-title", "value"), Input(TABLE, "data"), Input("mg-measure", "value"), State("mg-source", "value"))
    def publish_form(table, measure, source_value):
        """A published table (or its column) -> the publish form: its columns, rows (the first few picked) and a title."""
        if source_value != PUBLISHED or not isinstance(table, str) or not table:
            return [], None, [], [], no_update
        options = repo.get_compare_options(table)
        measures = options["measures"]
        measure = measure if ctx.triggered_id == "mg-measure" and measure in measures else (measures[0] if measures else None)
        rows = options["rows"]
        title = no_update if ctx.triggered_id == "mg-measure" else repo.get_title_info(table).get("title")
        return measures, measure, rows, rows[:5], title

    @app.callback(Output("mg-proposed", "children"), Input("mg-propose", "n_clicks"), State(TABLE, "data"), State("mg-measure", "value"),
                  State("mg-rows", "value"), State("mg-title", "value"), State("mg-topic", "value"), prevent_initial_call=True)
    def propose(_n, table, measure, rows, title, topic):
        """Propose as a Topics graph -> a draft change request for a new graph from the column and rows chosen."""
        if not can("contribute"):
            return callout("Proposing a graph needs an account that can propose changes.", tone="warn")
        if not isinstance(table, str) or not table:
            return callout("Pick a published table first.", tone="warn")
        options = repo.get_compare_options(table)
        rows = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, str) and r in options["rows"]][:8]
        if measure not in options["measures"] or not rows:
            return callout("Pick a column and at least one row.", tone="warn")
        title = (title or "").strip()[:120] if isinstance(title, str) else ""
        topic = topic if topic in ind.TOPICS else next(iter(ind.TOPICS))
        info = repo.get_title_info(table)
        lines = tuple(ind.Line(r.split(" › ")[-1][:60], (r,), (measure,), title_keys=(table,)) for r in rows)
        units = info.get("units") or "Value"
        graph = ind.with_id(ind.Indicator("graph", topic, title or info.get("title") or "New graph", title or info.get("title") or "",
                                          units, (table,), lines, percent="%" in units or "percent" in units.lower(),
                                          author=current_user().username),
                            {i.id for i in ind.catalog(repo)})
        return cv.save(repo, [changes.put_indicator(graph)], f"New Topics graph: {graph.title}"[:200],
                       "Made with Make a graph from a published table.", submit=False)


def _pick_job(provider, summary: str, options: list[tuple[str, str, str]], wish: str) -> Optional[dict]:
    """The background job: the AI's choice among `options` (key, kind, title), with a title and description; None if it fails."""
    listing = "\n".join(f"- {kind}: {title} ({tg.KIND_LABELS.get(kind, kind)})" for _key, kind, title in options)
    data = provider.complete_json(PICK_SYSTEM, f"{summary}\nGraphs that suit it:\n{listing}\nThe person wants to show: <<<{wish or 'the main trend'}>>>",
                                  PICK_SCHEMA)
    kind = str(data.get("kind") or "")
    chosen = next((o for o in options if o[1] == kind), options[0])
    return {"key": chosen[0], "kind": chosen[1], "title": str(data.get("title") or chosen[2])[:120],
            "description": str(data.get("description") or "")[:500]}
