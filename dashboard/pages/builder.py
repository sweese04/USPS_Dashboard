"""Graph builder: make a new Topics graph (or table) from data already published, or change one.

Pick a table and a row for each line; the builder also stitches in the same row
from the table's other titles (titles drift between editions) so the line runs
across every year printed. Lines can be combined (sum, difference, ratio,
share). The result is previewed exactly as the Topics page will draw it, and
submitted as a change request; once a reviewer approves it, it's on Topics.
"""
from __future__ import annotations

from typing import Optional

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import change_view as cv
from dashboard import indicator_view as iv
from dashboard.auth import current_user
from dashboard.components import callout, data_table, graph, page_header, panel
from dashboard.state import FILTER_STORE, current_repo
from models import changes, matching
from models import indicators as ind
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


def layout(**_kwargs) -> html.Div:
    """Start-from picker, the graph's details, add-a-line and combine panels, the lines table, preview and commit."""
    repo = current_repo()
    graphs = [{"label": "A new graph", "value": NEW}] + [{"label": f"{i.topic} · {i.title}", "value": i.id} for i in ind.catalog(repo)]
    titles = [{"label": f"{t['title']} ({t['table_number']}, {t['reports']} editions)", "value": t["title_key"]}
              for t in repo.get_title_catalog().iter_rows(named=True)]
    return html.Div(
        [
            page_header(NAME, "Build a graph or table from the published data. Submit it, and once a reviewer approves it, it's on the Topics page.",
                        eyebrow="Data changes"),
            dcc.Store(id="gb-lines", data=[]),
            dcc.Store(id="gb-id"),
            panel("Start from", dcc.Dropdown(id="gb-load", options=graphs, value=NEW, clearable=False),
                  subtitle="Start fresh, or change a published graph (the change is reviewed too)."),
            panel(
                "About the graph",
                html.Div(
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
            html.Div(
                [
                    panel(
                        "Add a line from the data",
                        html.Div(
                            [
                                _field("Table", dcc.Dropdown(id="gb-table", options=titles, placeholder="Search table titles")),
                                _field("Also under these titles (other editions' names for the same table)", dcc.Dropdown(id="gb-also", multi=True)),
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
                        subtitle="Sums, differences, ratios and shares of the lines above, year by year.",
                    ),
                ],
                className="grid-2",
            ),
            panel("Lines", html.Div([data_table("gb-lines-table"), html.Div(id="gb-lines-msg")], className="stack-sm"),
                  subtitle="Delete a line with the × at the start of its row."),
            panel("Preview", html.Div([graph("gb-preview", height=360), data_table("gb-preview-table"), html.Div(id="gb-problems")],
                                      className="stack-sm"),
                  subtitle="As the topic's page will show it, for the sidebar's filters."),
            cv.commit_panel("gb", extra_buttons=[html.Button("Request removal of this graph", id="gb-remove", className="btn btn-danger", n_clicks=0,
                                                             hidden=True)]),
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
    )
    def edit_lines(load, _add, _comb, table_rows, lines, key, also, measure, row, name, comb_name, comb_op, comb_of, comb_hide):
        """Load a graph, add a line, add a combined line, or delete rows in the table -> the graph's lines."""
        trigger = ctx.triggered_id
        lines = list(lines or [])
        keep = [no_update] * 8
        if trigger in (None, "gb-load"):
            indicator = ind.find(repo, load) if load and load != NEW else None
            if indicator is None:
                return [], None, "", list(ind.TOPICS)[0], "", "", "chart", [], "", True, None
            return ([_line_dict(line, indicator) for line in indicator.lines], indicator.id, indicator.title, indicator.topic, indicator.question,
                    indicator.unit, indicator.display, ["on"] if indicator.percent else [], indicator.note, False, None)
        if trigger == "gb-add-line":
            if not key or not row or not measure:
                return no_update, *keep, no_update, callout("Pick a table, a measure and a row.", tone="warn")
            line_name = (name or row.split(" › ")[-1]).strip()
            if any(line["name"] == line_name for line in lines):
                return no_update, *keep, no_update, callout(f"There's already a line called “{line_name}”.", tone="warn")
            keys = [key] + [k for k in also or [] if k != key]
            lines.append(ind.Line(line_name, rows=tuple(matching.similar_rows(repo, keys, row)), measures=(measure,), title_keys=tuple(keys)).__dict__)
            return _plain(lines), *keep, no_update, None
        if trigger == "gb-add-comb":
            line_name = (comb_name or "").strip()
            needed = 1 if comb_op == "sum" else 2
            if not line_name or len(comb_of or []) < needed:
                return no_update, *keep, no_update, callout(f"Name the line and pick at least {needed} lines to combine.", tone="warn")
            if any(line["name"] == line_name for line in lines):
                return no_update, *keep, no_update, callout(f"There's already a line called “{line_name}”.", tone="warn")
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
            msg = callout(f"These combined lines lost an input: {', '.join(broken)}.", tone="warn") if broken else None
            return kept, *keep, no_update, msg
        return no_update, *keep, no_update, no_update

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
        """Any change -> the graph drawn as the Topics page will draw it, and its checks."""
        indicator = _indicator(lines, graph_id, title, topic, question, unit, percent, display, note)
        if indicator is None:
            return iv.figure(iv.View(None, None, [])), [], [], callout("Add a line to see a preview.", tone="info")
        view = iv.compute(repo, indicator, None, False, HdsFilters.from_state(filter_state))
        rows, columns = iv.table(view)
        problems = changes.check(repo, [changes.put_indicator(indicator)])
        return iv.figure(view), rows, columns, cv.problems_view(problems)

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
                return callout("Load a published graph first.", tone="warn")
            return cv.save(repo, [changes.remove_indicator(graph_id)], req_title or f"Remove the graph “{title}”", message, submit=True)
        indicator = _indicator(lines, graph_id, title, topic, question, unit, percent, display, note)
        if indicator is None:
            return callout("Add at least one line.", tone="warn")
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


def _line_dict(line: ind.Line, indicator: ind.Indicator) -> dict:
    """A published line for editing; lines that used the graph's own tables get them written out."""
    data = dict(line.__dict__)
    if not line.op and not line.title_keys:
        data["title_keys"] = indicator.title_keys
    return _plain([data])[0]


def _plain(lines: list[dict]) -> list[dict]:
    """JSON-friendly copies (tuples to lists) for the Store."""
    return [{k: list(v) if isinstance(v, tuple) else v for k, v in line.items()} for line in lines]
