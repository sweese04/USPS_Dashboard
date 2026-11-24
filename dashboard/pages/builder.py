"""Graph builder: make a new Topics graph (or table) from data already published, or change one.

Pick a table and a row for each line; the builder also stitches in the same row
from the table's other titles (titles drift between editions) so the line runs
across every year printed. Lines can be combined (sum, difference, ratio,
share). The result is previewed exactly as the Topics page will draw it, and
submitted as a change request; once a reviewer approves it, it's on Topics. A graph in
progress can be saved to My files and reopened later (`/builder?file=<id>`).
"""
from __future__ import annotations

from typing import Optional

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import change_view as cv
from dashboard import indicator_view as iv
from dashboard.auth import current_user
from dashboard.components import CHART_HOVER, Subpage, about_card, callout, data_table, graph, how_it_works, page_header, panel, step_nav, subpages
from dashboard.library_view import save_button, saved_message
from dashboard.sources_view import source_library
from dashboard.state import FILTER_STORE, current_repo, library
from models import changes, matching
from models import indicators as ind
from models.library import LibraryError
from models.repository import HdsFilters

PATH = "/builder"
NAME = "Graph builder"
ICON = "✚"
SECTION = "Data changes"
PERMISSION = "contribute"

NEW = "__new__"
LINE_COLUMNS = [
    {"name": "Line", "id": "name"},
    {"name": "From", "id": "source"},
    {"name": "Rows", "id": "rows"},
    {"name": "Measure", "id": "measure"},
    {"name": "Shown", "id": "shown"},
]


def _field(label: str, control, class_name: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control], className=class_name)


def layout(file: Optional[str] = None, tab: str = "", **_kwargs) -> html.Div:
    """Numbered steps: 1 Start (start from, the graph's details), 2 Lines (add and combine), 3 Preview & submit; About.

    `?file=<id>` reopens a graph draft saved in My files (only the signed-in user's own; anything else is ignored).
    """
    repo = current_repo()
    draft, draft_msg = None, None
    if file:
        try:
            item, payload = library().read_json(current_user(), file)
            if item.kind == "graph" and isinstance(payload, dict):
                draft = {"file_id": item.id, "name": item.name, **payload}
                draft_msg = callout(f"You opened “{item.name}” from My files. Changes you make here aren't kept until you save the "
                                    "draft again or submit it for review.", tone="info")
        except LibraryError as exc:
            draft_msg = callout(str(exc), tone="warn")
    graphs = [{"label": "A new graph", "value": NEW}] + [{"label": f"{i.topic} · {i.title}", "value": i.id} for i in ind.catalog(repo)]
    titles = [{"label": f"{t['title']} ({t['table_number']}, {t['reports']} editions)", "value": t["title_key"]}
              for t in repo.get_title_catalog().iter_rows(named=True)]
    start = [
            panel("Start from", dcc.Dropdown(id="gb-load", options=graphs, value=NEW, clearable=False),
                  subtitle="Start with a blank graph, or pick a published graph to change it. Changes to a published graph are reviewed "
                           "in the same way as new graphs, and the current version stays on the Topics page until the change is approved."),
            panel(
                "About the graph",
                subtitle="How the graph is introduced on the Topics page. Write the question as one plain sentence that tells readers what "
                         "the graph shows, and use the caveat for anything that could mislead, such as a renamed category or a gap in the years.",
                body=html.Div(
                    [
                        _field("Title", dcc.Input(id="gb-title", className="text-input", debounce=True), "span-2"),
                        _field("Topic", dcc.Dropdown(id="gb-topic", options=list(ind.TOPICS), clearable=False)),
                        _field("The question it answers", dcc.Input(id="gb-question", className="text-input", debounce=True), "span-2"),
                        _field("Axis title (units)", dcc.Input(id="gb-unit", className="text-input", debounce=True)),
                        _field("Show as", dcc.RadioItems(id="gb-display", options=[{"label": " Chart", "value": "chart"}, {"label": " Table", "value": "table"}],
                                                         value="chart", inline=True, className="option-list")),
                        _field("Values are", dcc.Checklist(id="gb-percent", options=[{"label": " Percentages", "value": "on"}], value=[], className="option-list")),
                        _field("Caveat shown with it (optional)", dcc.Input(id="gb-note", className="text-input", debounce=True)),
                    ],
                    className="grid-3",
                ),
            ),
        step_nav("builder", "start", next_="lines"),
    ]
    lines = [
            html.Div(
                [
                    panel(
                        "Add a line from the data",
                        subtitle="Pick a table, the measure (column) to read, and the row that becomes the line. Give the line a short, "
                                 "plain name, because that name appears in the chart's key.",
                        body=html.Div(
                            [
                                _field("Table", dcc.Dropdown(id="gb-table", options=titles, placeholder="Search the table titles")),
                                _field("Also read from these titles (the same table under the names other reports gave it)", dcc.Dropdown(id="gb-also", multi=True)),
                                _field("Measure", dcc.Dropdown(id="gb-measure", clearable=False)),
                                _field("Row", dcc.Dropdown(id="gb-row")),
                                _field("Line name", dcc.Input(id="gb-line-name", className="text-input")),
                                html.Button("Add line", id="gb-add-line", className="btn btn-primary", n_clicks=0),
                            ],
                            className="form-stack",
                        ),
                    ),
                    panel(
                        "Combine lines",
                        html.Div(
                            [
                                _field("Line name", dcc.Input(id="gb-comb-name", className="text-input", placeholder="e.g. Share paid online")),
                                _field("How", dcc.Dropdown(id="gb-comb-op", options=[{"label": v, "value": k} for k, v in ind.OPS.items()], value="sum",
                                                           clearable=False)),
                                _field("Lines, in order", dcc.Dropdown(id="gb-comb-of", multi=True)),
                                dcc.Checklist(id="gb-comb-hide", options=[{"label": " Hide the lines it combines", "value": "on"}], value=[],
                                              className="option-list"),
                                html.Button("Add combined line", id="gb-add-comb", className="btn btn-primary", n_clicks=0),
                            ],
                            className="form-stack",
                        ),
                        subtitle="Make a new line by adding, subtracting, dividing or taking shares of the lines in the graph, worked out year by "
                                 "year. Only years that every chosen line has are included. You can hide the original lines if only the "
                                 "result should be drawn.",
                    ),
                ],
                className="grid-2",
            ),
            panel("Lines", html.Div([data_table("gb-lines-table"), html.Div(id="gb-lines-msg")], className="stack-sm"),
                  subtitle="Every line in the graph so far, with where it is read from. To remove a line, select the × at the start of its row."),
        step_nav("builder", "lines", back="start", next_="preview"),
    ]
    preview = [
            panel("Preview", html.Div([graph("gb-preview", height=360), data_table("gb-preview-table"), html.Div(id="gb-problems"),
                                       html.Details([html.Summary("Show the sources: the printed tables and their pages", className="details-summary"),
                                                     html.Div(id="gb-sources")], className="details-box")],
                                      className="stack-sm"),
                  subtitle="The graph exactly as it will appear on its Topics page, drawn from every published report and year. Any "
                           "problems found, such as a line with no data, are listed underneath so you can fix them before submitting."),
            panel("Keep working later", html.Div([save_button("gb", "Save draft to My files")], className="stack-sm"),
                  subtitle="Saves the graph as it stands to your My files, without sending it for review. You can reopen it from My files "
                           "at any time and carry on where you left off."),
            cv.commit_panel("gb", extra_buttons=[html.Button("Request removal of this graph", id="gb-remove", className="btn btn-danger", n_clicks=0,
                                                             hidden=True)]),
        step_nav("builder", "preview", back="lines"),
    ]
    info = [
        how_it_works([
            ("Moving through the steps", ["The page works in three numbered steps: 1 Start, 2 Lines, 3 Preview & submit. Click a step's "
                                          "tab, or use the ‹ Back and Next buttons at the bottom of each step. Nothing is lost when you "
                                          "move between steps."]),
            ("Step 1: start a graph", [["Start from: leave it on “A new graph”, or pick a published graph to change it. Its details and "
                                        "lines are loaded for you to edit.",
                                        "About the graph: the Title; the Topic it sits under; the question it answers (one plain "
                                        "sentence shown under the title); the Axis title (its units); Show as a Chart or a Table; tick "
                                        "Percentages if the values are percentages; and an optional Caveat shown with it."]]),
            ("Step 2: add lines from the data", ["Each line is one row of one table. In Add a line from the data:",
                                                 ["Table: pick a table (type to search the titles).",
                                                  "Also read from these titles: other names the same table was printed under; they're "
                                                  "picked for you, so the line runs across every year. Take any out that don't belong.",
                                                  "Measure: the column to read.",
                                                  "Row: the row that becomes the line. Picking it fills in a Line name, which you can "
                                                  "change; it's the name in the chart's key.",
                                                  "Press Add line. It appears in the Lines table underneath."]]),
            ("Step 2: combine lines (optional)", ["In Combine lines, give the new line a name, choose How (sum, first minus the rest, "
                                                  "first divided by the second, or first as a % of the second), pick the lines in order, "
                                                  "and press Add combined line. It's worked out year by year, for the years every chosen "
                                                  "line has. Tick “Hide the lines it combines” to draw only the result.",
                                                  "The Lines table lists every line and where it's read from. Click the × at the start of a "
                                                  "row to remove that line."]),
            ("Step 3: preview and check", ["The Preview draws the graph exactly as it will look on its Topics page, with its numbers "
                                           "underneath. Problems, such as a line with no data, are listed below it to fix before you "
                                           "submit. “Show the sources” lists the printed tables and pages the lines are read from.",
                                           CHART_HOVER]),
            ("Step 3: save or send it", [["Save draft to My files: keeps the graph as it stands so you can reopen it later from My files "
                                          "and carry on. Nobody else sees it.",
                                          "Send for review: give the request a short title and, optionally, a message for the reviewer, "
                                          "then press Submit for review. Save draft keeps the request on the Requests page for you to "
                                          "finish first.",
                                          "Request removal of this graph appears when you've loaded a published graph: it asks a "
                                          "reviewer to take it off Topics."],
                                         "A message underneath confirms what was saved or sent. Nothing changes on Topics until a "
                                         "reviewer other than you approves the request; follow it on the Requests page."]),
        ], page="the Graph builder"),
        about_card("About the Graph builder", [
            "Build a new graph or table for the Topics page from data that is already published, or change one of the existing graphs.",
            "A graph is made of lines, and each line is read from one row of one table. Because the Postal Service sometimes renamed "
            "tables and rows between reports, you can list the other names a table was printed under, and the line will join them "
            "into one series. You can also add combined lines, such as one line as a share of another, which are worked out year by year.",
            "Nothing you build here appears on the Topics page straight away. When you submit it, it becomes a change request that a "
            "reviewer checks; once they approve it, it is published in a new version of the data for everyone to see. To keep "
            "working on a graph later without submitting it, save a draft to My files.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Build a new Topics graph or table from published data, or change an existing one.", eyebrow="Data changes"),
            dcc.Store(id="gb-lines", data=[]),
            dcc.Store(id="gb-id"),
            dcc.Store(id="gb-draft", data=draft),                              # a draft opened from My files (?file=)
            dcc.Store(id="gb-file", data=draft["file_id"] if draft else None),  # the My files item Save updates
            draft_msg,
            subpages("builder", [
                Subpage("start", "Start", start),
                Subpage("lines", "Lines", lines),
                Subpage("preview", "Preview & submit", preview),
                Subpage("about", "About", info),
            ], tab, steps=True, label="Steps"),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for editing the lines, the table pickers, the preview and saving the request."""
    @app.callback(
        Output("gb-lines", "data"),
        Output("gb-id", "data"),
        Output("gb-title", "value"),
        Output("gb-topic", "value"),
        Output("gb-question", "value"),
        Output("gb-unit", "value"),
        Output("gb-display", "value"),
        Output("gb-percent", "value"),
        Output("gb-note", "value"),
        Output("gb-remove", "hidden"),
        Output("gb-lines-msg", "children"),
        Input("gb-load", "value"),
        Input("gb-add-line", "n_clicks"),
        Input("gb-add-comb", "n_clicks"),
        Input("gb-lines-table", "data"),
        State("gb-lines", "data"),
        State("gb-table", "value"),
        State("gb-also", "value"),
        State("gb-measure", "value"),
        State("gb-row", "value"),
        State("gb-line-name", "value"),
        State("gb-comb-name", "value"),
        State("gb-comb-op", "value"),
        State("gb-comb-of", "value"),
        State("gb-comb-hide", "value"),
        State("gb-draft", "data"),
    )
    def edit_lines(load, _add, _comb, table_rows, lines, key, also, measure, row, name, comb_name, comb_op, comb_of, comb_hide, draft=None):
        """Load a graph (or, on first load, a draft from My files), add a line, add a combined line, or delete rows -> the graph's lines."""
        trigger = ctx.triggered_id
        lines = list(lines or [])
        keep = [no_update] * 8
        if trigger is None and draft:
            return _from_draft(draft)
        if trigger in (None, "gb-load"):
            indicator = ind.find(repo, load) if load and load != NEW else None
            if indicator is None:
                return [], None, "", list(ind.TOPICS)[0], "", "", "chart", [], "", True, None
            return ([_line_dict(line, indicator) for line in indicator.lines], indicator.id, indicator.title, indicator.topic, indicator.question,
                    indicator.unit, indicator.display, ["on"] if indicator.percent else [], indicator.note, False, None)
        if trigger == "gb-add-line":
            if not key or not row or not measure:
                return no_update, *keep, no_update, callout("To add a line, pick a table, a measure and a row first.", tone="warn")
            line_name = (name or row.split(" › ")[-1]).strip()
            if any(line["name"] == line_name for line in lines):
                return no_update, *keep, no_update, callout(f"This graph already has a line called “{line_name}”. Please choose a different name.", tone="warn")
            keys = [key] + [k for k in also or [] if k != key]
            lines.append(ind.Line(line_name, rows=tuple(matching.similar_rows(repo, keys, row)), measures=(measure,), title_keys=tuple(keys)).__dict__)
            return _plain(lines), *keep, no_update, None
        if trigger == "gb-add-comb":
            line_name = (comb_name or "").strip()
            needed = 1 if comb_op == "sum" else 2
            if not line_name or len(comb_of or []) < needed:
                return no_update, *keep, no_update, callout(f"Give the combined line a name and pick at least {needed} lines to combine.", tone="warn")
            if any(line["name"] == line_name for line in lines):
                return no_update, *keep, no_update, callout(f"This graph already has a line called “{line_name}”. Please choose a different name.", tone="warn")
            if "on" in (comb_hide or []):
                lines = [{**line, "hidden": True} if line["name"] in comb_of else line for line in lines]
            lines.append(ind.Line(line_name, op=comb_op, of=tuple(comb_of)).__dict__)
            return _plain(lines), *keep, no_update, None
        if trigger == "gb-lines-table":
            remaining = {r["name"] for r in table_rows or []}
            if remaining == {line["name"] for line in lines}:
                return no_update, *keep, no_update, no_update
            kept = [line for line in lines if line["name"] in remaining]
            broken = [line["name"] for line in kept if line.get("op") and not set(line["of"]) <= remaining]
            msg = callout(f"These combined lines depended on a line you removed, so they can no longer be worked out: {', '.join(broken)}. "
                          "Remove them too, or add the missing line back.", tone="warn") if broken else None
            return kept, *keep, no_update, msg
        return no_update, *keep, no_update, no_update

    @app.callback(
        Output("gb-file", "data"),
        Output("gb-save-file-msg", "children"),
        Input("gb-save-file", "n_clicks"),
        State("gb-file", "data"),
        State("gb-lines", "data"),
        State("gb-id", "data"),
        State("gb-title", "value"),
        State("gb-topic", "value"),
        State("gb-question", "value"),
        State("gb-unit", "value"),
        State("gb-percent", "value"),
        State("gb-display", "value"),
        State("gb-note", "value"),
        prevent_initial_call=True,
    )
    def save_draft(n, file_id, lines, graph_id, title, topic, question, unit, percent, display, note):
        """Save draft to My files -> store the graph as it stands (updating the same file on later saves)."""
        if not n:
            return no_update, no_update
        payload = {"lines": lines or [], "graph_id": graph_id, "title": title or "", "topic": topic, "question": question or "",
                   "unit": unit or "", "percent": percent or [], "display": display or "chart", "note": note or ""}
        name = (title or "").strip() or "Untitled graph"
        store, user = library(), current_user()
        try:
            if file_id:
                try:
                    item = store.update_json(user, file_id, payload, name=name)
                    return item.id, saved_message(item, updated=True)
                except LibraryError:
                    pass  # deleted from My files meanwhile: save a new copy
            item = store.save_json(user, "graph", name, payload, meta={"page": "builder"})
        except LibraryError as exc:
            return no_update, callout(str(exc), tone="warn")
        return item.id, saved_message(item)

    @app.callback(
        Output("gb-also", "options"),
        Output("gb-also", "value"),
        Input("gb-table", "value"),
    )
    def also_titles(key):
        """Table picked -> other titles of the same table to stitch in (pre-selected)."""
        if not key:
            return [], []
        catalog = {t["title_key"]: t for t in repo.get_title_catalog().iter_rows(named=True)}
        similar = matching.similar_titles(repo, key)
        return [{"label": f"{catalog[k]['title']} ({catalog[k]['table_number']})", "value": k} for k in similar if k in catalog], similar

    @app.callback(
        Output("gb-measure", "options"),
        Output("gb-measure", "value"),
        Output("gb-row", "options"),
        Output("gb-row", "value"),
        Input("gb-table", "value"),
        Input("gb-also", "value"),
    )
    def rows_and_measures(key, also):
        """Table (and its other titles) -> the measures and rows to pick from."""
        if not key:
            return [], None, [], None
        opts = [repo.get_compare_options(k) for k in [key, *(also or [])]]
        measures = list(dict.fromkeys(m for o in opts for m in o["measures"]))
        rows = list(dict.fromkeys(r for o in opts[:1] for r in o["rows"]))
        return measures, measures[0] if measures else None, rows, None

    @app.callback(Output("gb-line-name", "value"), Input("gb-row", "value"))
    def default_name(row):
        """Row picked -> a default line name."""
        return row.split(" › ")[-1] if row else ""

    @app.callback(
        Output("gb-lines-table", "data"),
        Output("gb-lines-table", "columns"),
        Output("gb-lines-table", "row_deletable"),
        Output("gb-comb-of", "options"),
        Input("gb-lines", "data"),
    )
    def show_lines(lines):
        """Lines -> the lines table and the choices for combining."""
        titles = {t["title_key"]: t["title"] for t in repo.get_title_catalog().iter_rows(named=True)}
        rows = []
        for line in lines or []:
            if line.get("op"):
                source, row_text, measure = f"{ind.OPS[line['op']]} {', '.join(line['of'])}", "", ""
            else:
                keys = line.get("title_keys") or []
                source = titles.get(keys[0], keys[0]) + (f" (+{len(keys) - 1} other titles)" if len(keys) > 1 else "") if keys else ""
                row_text, measure = " / ".join(line.get("rows") or []), ", ".join(line.get("measures") or [])
            rows.append({"name": line["name"], "source": source, "rows": row_text, "measure": measure, "shown": "hidden" if line.get("hidden") else "shown"})
        return rows, LINE_COLUMNS, True, [line["name"] for line in lines or []]

    @app.callback(
        Output("gb-preview", "figure"),
        Output("gb-preview-table", "data"),
        Output("gb-preview-table", "columns"),
        Output("gb-problems", "children"),
        Output("gb-sources", "children"),
        Input("gb-lines", "data"),
        Input("gb-title", "value"),
        Input("gb-topic", "value"),
        Input("gb-unit", "value"),
        Input("gb-percent", "value"),
        Input(FILTER_STORE, "data"),
        State("gb-id", "data"),
        State("gb-question", "value"),
        State("gb-display", "value"),
        State("gb-note", "value"),
    )
    def preview(lines, title, topic, unit, percent, filter_state, graph_id, question, display, note):
        """Any change -> the graph drawn as the Topics page will draw it, its checks, and the printed tables it reads from."""
        indicator = _indicator(lines, graph_id, title, topic, question, unit, percent, display, note)
        if indicator is None:
            return iv.figure(iv.View(None, None, [])), [], [], callout("Add a line in step 2 and the preview will appear here.", tone="info"), None
        view = iv.compute(repo, indicator, None, False, HdsFilters.from_state(filter_state))
        rows, columns = iv.table(view)
        problems = changes.check(repo, [changes.put_indicator(indicator)])
        return iv.figure(view), rows, columns, cv.problems_view(problems), iv.sources(view, source_library().available())

    @app.callback(
        Output("gb-result", "children"),
        Input("gb-save", "n_clicks"),
        Input("gb-submit", "n_clicks"),
        Input("gb-remove", "n_clicks"),
        State("gb-req-title", "value"),
        State("gb-req-message", "value"),
        State("gb-lines", "data"),
        State("gb-id", "data"),
        State("gb-title", "value"),
        State("gb-topic", "value"),
        State("gb-question", "value"),
        State("gb-unit", "value"),
        State("gb-percent", "value"),
        State("gb-display", "value"),
        State("gb-note", "value"),
        prevent_initial_call=True,
    )
    def commit(save_n, submit_n, remove_n, req_title, message, lines, graph_id, title, topic, question, unit, percent, display, note):
        """Save draft / Submit / Request removal -> store the request."""
        if not (save_n or submit_n or remove_n):
            return no_update
        if ctx.triggered_id == "gb-remove":
            if not graph_id:
                return callout("Pick a published graph under \"Start from\" first. Only published graphs can be removed.", tone="warn")
            return cv.save(repo, [changes.remove_indicator(graph_id)], req_title or f"Remove the graph “{title}”", message, submit=True)
        indicator = _indicator(lines, graph_id, title, topic, question, unit, percent, display, note)
        if indicator is None:
            return callout("A graph needs at least one line. Add a line from the data before saving or submitting.", tone="warn")
        verb = "Change" if graph_id else "Add"
        return cv.save(repo, [changes.put_indicator(indicator)], req_title or f"{verb} the Topics graph “{indicator.title}”", message,
                       submit=ctx.triggered_id == "gb-submit")


def _indicator(lines, graph_id, title, topic, question, unit, percent, display, note) -> Optional[ind.Indicator]:
    if not lines:
        return None
    parsed = tuple(ind.Line(**{k: tuple(v) if isinstance(v, list) else v for k, v in line.items()}) for line in lines)
    keys = tuple(dict.fromkeys(k for line in parsed for k in line.title_keys))
    user = current_user()
    indicator = ind.Indicator(
        id=graph_id or "", topic=topic or list(ind.TOPICS)[0], title=(title or "").strip(), question=(question or "").strip(),
        unit=(unit or "").strip(), title_keys=keys, lines=parsed, percent="on" in (percent or []), note=(note or "").strip(),
        display=display or "chart", author=user.username if user and not graph_id else "",
    )
    if graph_id:
        return indicator
    return ind.with_id(indicator, {i.id for i in ind.catalog(current_repo())})


def _from_draft(draft: dict) -> tuple:
    """edit_lines' outputs for a draft saved in My files. Lines that no longer read as graph lines are left out."""
    lines = []
    for line in draft.get("lines") or []:
        try:
            ind.Line(**{k: tuple(v) if isinstance(v, list) else v for k, v in line.items()})
            lines.append(line)
        except TypeError:
            continue
    topic = draft.get("topic") if draft.get("topic") in ind.TOPICS else list(ind.TOPICS)[0]
    percent = draft.get("percent") if isinstance(draft.get("percent"), list) else []
    return (_plain(lines), draft.get("graph_id"), draft.get("title") or "", topic, draft.get("question") or "", draft.get("unit") or "",
            draft.get("display") if draft.get("display") in ("chart", "table") else "chart", percent, draft.get("note") or "",
            not draft.get("graph_id"), None)


def _line_dict(line: ind.Line, indicator: ind.Indicator) -> dict:
    """A published line for editing; lines that used the graph's own tables get them written out."""
    data = dict(line.__dict__)
    if not line.op and not line.title_keys:
        data["title_keys"] = indicator.title_keys
    return _plain([data])[0]


def _plain(lines: list[dict]) -> list[dict]:
    """JSON-friendly copies (tuples to lists) for the Store."""
    return [{k: list(v) if isinstance(v, tuple) else v for k, v in line.items()} for line in lines]
