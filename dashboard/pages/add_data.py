"""Add data: upload, paste or type new data, or correct published cells, as a change request.

Five ways in, all ending in the same commit box:

- Upload a file (CSV or Excel) or paste a table: read into an editable grid,
  either by the plain reader or, for messy sheets, by the AI scan.
- Add a year to a table: the newest printing's rows and columns, empty, for the new year.
- Build a new table: an empty grid with the columns you name.
- Correct cells: a published table's values, editable one by one.

The page suggests which published table the data continues and renames rows to
match, so new years join their series on Topics and Compare. Nothing is
published until a reviewer approves the request.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime
from typing import Optional

from dash import Dash, Input, Output, State, ctx, dash_table, dcc, html, no_update

from ai import providers, sheet_scan
from dashboard import change_view as cv
from dashboard.auth import audit, current_user
from dashboard.components import (
    FONT, INK, INK_SECONDARY, Subpage, about_card, how_it_works, bump_clicks, callout, page_header, panel, step_nav, subpage_tab_id, subpages,
)
from dashboard.state import as_text, current_repo, library, uploads_dir
from models import changes, matching, tabular
from models.library import LibraryError
from models.repository import VALUE_MEASURE
from utils import jobs

PATH = "/add-data"
NAME = "Add data"
ICON = "＋"
SECTION = "Data changes"
PERMISSION = "contribute"

MODES = [
    {"label": html.Span("Upload a file"), "value": "upload"},
    {"label": html.Span("Paste a table"), "value": "paste"},
    {"label": html.Span("Add a year to a table"), "value": "year"},
    {"label": html.Span("Build a new table"), "value": "blank"},
    {"label": html.Span("Correct cells"), "value": "correct"},
]
GRID_MODES = ("upload", "paste", "year", "blank")
MAX_UPLOAD = 20 * 1024 * 1024  # bytes; checked again on the server, since dcc.Upload's max_size is browser-side only
EDITABLE_STYLE = dict(
    style_table={"overflowX": "auto", "minWidth": "100%"},
    style_header={"backgroundColor": "#ece9e2", "color": INK_SECONDARY, "fontWeight": "700", "fontFamily": FONT,
                  "border": "1px solid #d6d0c4", "whiteSpace": "normal", "height": "auto"},
    style_cell={"backgroundColor": "#ffffff", "color": INK, "fontFamily": FONT, "fontSize": "14px", "padding": "8px 10px",
                "border": "1px solid #e1dcd2", "minWidth": "90px", "maxWidth": "320px", "whiteSpace": "normal", "height": "auto",
                "textAlign": "left"},
    css=[{"selector": ".dash-spreadsheet-menu", "rule": "display: none;"},
         {"selector": "input", "rule": f"color: {INK} !important; background: #fbf5e6 !important;"}],
)


def _title_options() -> list[dict]:
    return [{"label": f"{t['title']} ({t['table_number']}, {t['reports']} editions)", "value": t["title_key"]}
            for t in current_repo().get_title_catalog().iter_rows(named=True)]


def _field(label: str, control, class_name: str = "") -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control], className=class_name)


def layout(file: Optional[str] = None, tab: str = "", **_kwargs) -> html.Div:
    """Numbered steps: 1 Source (how the data comes in), 2 Data (the editable grid), 3 Details & matches, 4 Check & submit; About.

    `?file=<id>` opens a spreadsheet kept in My files (the signed-in user's own) as if it had just been uploaded. Loading data
    moves on to step 2 by itself (`advance`); the status line above the steps reports what happened on any step.
    """
    titles = _title_options()
    latest = current_repo().get_latest_data_year() or datetime.now().year - 1  # defaults follow the data, not the calendar
    opened = _open_from_library(file) if file else {}
    correct_note = "In Correct cells mode the cells are edited in step 1, so there's nothing to do here. Go on to Check & submit."
    source = [
        dcc.RadioItems(id="ad-mode", options=MODES, value="upload", inline=True, className="chart-types mode-tabs"),
            html.Section(
                [
                    html.Div(
                        [
                            html.P(f"Upload a CSV or Excel file up to {MAX_UPLOAD // 2**20} MB. If the file has several sheets, pick one, then select \"Read the "
                                   "sheet\" to load it into the grid. If the sheet is messy, for example with several tables or notes mixed "
                                   "in, \"Scan with AI\" can find the tables for you; you should still check every value it reads.",
                                   className="guide-text"),
                            dcc.Upload(id="ad-upload", children=html.Div(["Drop a CSV or Excel file here, or ", html.Span("choose one from your computer", className="text-link")]),
                                       className="upload-zone", multiple=False, max_size=MAX_UPLOAD),
                            _field("Sheet", dcc.Dropdown(id="ad-sheet", placeholder="Upload a file first, then pick a sheet", clearable=False,
                                                         options=list(opened.get("sheets") or {}), value=next(iter(opened.get("sheets") or {}), None))),
                            html.Div([html.Button("Read the sheet", id="ad-read-upload", className="btn btn-primary", n_clicks=0),
                                      html.Button("Scan with AI", id="ad-ai-upload", className="btn btn-ghost", n_clicks=0)], className="filter-actions"),
                        ],
                        id="ad-src-upload", className="form-stack",
                    ),
                    html.Div(
                        [
                            html.P("Copy a table from a spreadsheet, a CSV file, a web page or a document and paste it below. Put the "
                                   "table's title on the first line if you have it. The first row of cells should be the column headings, "
                                   "and the first column should be the row names.", className="guide-text"),
                            _field("Paste the cells here",
                                   dcc.Textarea(id="ad-paste", className="text-area text-area-tall", placeholder="Title\nRow\t2024\t2025\n...")),
                            html.Div([html.Button("Read the table", id="ad-read-paste", className="btn btn-primary", n_clicks=0),
                                      html.Button("Scan with AI", id="ad-ai-paste", className="btn btn-ghost", n_clicks=0)], className="filter-actions"),
                        ],
                        id="ad-src-paste", className="form-stack", hidden=True,
                    ),
                    html.Div(
                        [
                            html.P("Use this when a new report adds another year to a table that is already published. Pick the table and "
                                   "the year, and the grid is set up with the same rows and columns as the table's newest printing, empty "
                                   "and ready for you to type in the new values. Because the rows match exactly, the new year joins straight "
                                   "onto the existing series.", className="guide-text"),
                            _field("Table", dcc.Dropdown(id="ad-year-table", options=titles, placeholder="Search the table titles")),
                            _field("Year of the new values", dcc.Input(id="ad-year-year", type="number", value=latest + 1, className="text-input")),
                            html.Button("Set up the grid", id="ad-year-start", className="btn btn-primary", n_clicks=0),
                        ],
                        id="ad-src-year", className="form-stack", hidden=True,
                    ),
                    html.Div(
                        [
                            html.P("Use this for a table that isn't published yet. Type the column headings and how many rows you need, "
                                   "and an empty grid is set up for you to fill in.", className="guide-text"),
                            _field("Column headings, separated by commas (end a heading with a year if its values belong to that year)",
                                   dcc.Input(id="ad-blank-columns", value=f"{latest}, {latest + 1}", className="text-input")),
                            _field("Rows", dcc.Input(id="ad-blank-rows", type="number", value=5, min=1, max=200, className="text-input")),
                            html.Button("Set up the grid", id="ad-blank-start", className="btn btn-primary", n_clicks=0),
                        ],
                        id="ad-src-blank", className="form-stack", hidden=True,
                    ),
                    html.Div(
                        [
                            html.P("Use this to fix a published value that was printed or extracted wrongly. Pick the table, then type the "
                                   "correct number into the Value column of each cell that needs fixing. Only the cells you change go into "
                                   "the request, and the old value is kept in the history, so the correction can always be traced and undone.",
                                   className="guide-text"),
                            _field("Table", dcc.Dropdown(id="ad-correct-table", placeholder="Search by table id or title, for example FY2024:2.3")),
                            dash_table.DataTable(id="ad-cells", editable=True, page_size=40, **EDITABLE_STYLE),
                        ],
                        id="ad-src-correct", className="form-stack", hidden=True,
                    ),
                    html.Div(id="ad-ai-status"),
                    dcc.Dropdown(id="ad-found-pick", placeholder="Pick one of the tables the AI found", clearable=False, style={"display": "none"}),
                    
                ],
                className="card panel stack-sm",
            ),
        step_nav("add-data", "source", next_="data"),
    ]
    data = [
        html.Div(callout(correct_note), id="ad-note-data", hidden=True),
        html.Div(
            [
                    panel(
                        "Data",
                        html.Div(
                            [
                                html.P("Please check every value against the original source before you continue; you can type into any cell "
                                       "to fix it. Select a column heading to rename it. If a column's values all belong to one year, end its "
                                       "heading with that year, for example \"Received | 2025\", so each value is filed under the right year.",
                                       className="guide-text"),
                                dash_table.DataTable(id="ad-grid", editable=True, row_deletable=True, page_size=50, **EDITABLE_STYLE),
                                html.Div([html.Button("Add a row", id="ad-add-row", className="btn btn-ghost", n_clicks=0),
                                          html.Button("Add a column", id="ad-add-col", className="btn btn-ghost", n_clicks=0)], className="filter-actions"),
                            ],
                            className="stack-sm",
                        ),
                    ),
            ],
            id="ad-editor", className="stack",
        ),
        step_nav("add-data", "data", back="source", next_="details"),
    ]
    details_step = [
        html.Div(callout(correct_note), id="ad-note-details", hidden=True),
        html.Div(
            [
                    html.Div(
                        [
                            panel(
                                "Details",
                                html.Div(
                                    [
                                        _field("Edition", dcc.Input(id="ad-report", className="text-input", placeholder="FY2025")),
                                        _field("Edition year", dcc.Input(id="ad-fiscal", type="number", className="text-input")),
                                        _field("Table number", dcc.Input(id="ad-number", className="text-input", placeholder="2.3")),
                                        _field("Title", dcc.Input(id="ad-title", className="text-input", debounce=True), "span-2"),
                                        _field("Units", dcc.Input(id="ad-units", className="text-input", placeholder="Pieces per Household per Week")),
                                        _field("Notes / source", dcc.Input(id="ad-notes", className="text-input"), "span-2"),
                                    ],
                                    className="grid-3",
                                ),
                                subtitle="Describe where the table comes from. If this data continues a table that is already published, use "
                                         "exactly the same title, so its rows join up with the earlier years instead of starting new series.",
                            ),
                            panel(
                                "Matches",
                                html.Div(
                                    [
                                        dcc.RadioItems(id="ad-match-pick", className="match-list"),
                                        html.Div([html.Button("Use this table's title and number", id="ad-match-use", className="btn btn-ghost", n_clicks=0),
                                                  html.Button("Rename rows to match", id="ad-rename", className="btn btn-ghost", n_clicks=0)],
                                                 className="filter-actions"),
                                        html.Div(id="ad-renames"),
                                    ],
                                    className="stack-sm",
                                ),
                                subtitle="Published tables whose title and rows look like this data, most alike first. Pick one to copy its title "
                                         "and number, or to rename your rows so they match its row names exactly.",
                            ),
                        ],
                        className="grid-2",
                    ),
            ],
            id="ad-editor-details", className="stack",
        ),
        step_nav("add-data", "details", back="data", next_="submit"),
    ]
    submit = [
            panel("Checks", subtitle="Automatic checks for common problems, such as cells that aren't numbers, percentages outside 0 to 100, "
                             "values far from the last published year, and years that would replace existing values. They also run when you "
                             "save or submit.",
                  body=html.Div([html.Button("Run the checks", id="ad-check", className="btn btn-ghost", n_clicks=0),
                                      dcc.Loading(html.Div(id="ad-problems"), type="dot", color="#22d3ee")], className="stack-sm")),
        cv.commit_panel("ad"),
        step_nav("add-data", "submit", back="details"),
    ]
    info = [
        how_it_works([
            ("Moving through the steps", ["Four numbered steps: 1 Source, 2 Data, 3 Details & matches, 4 Check & submit. Click a step's "
                                          "tab or use ‹ Back and Next at the bottom of each one. Your work stays as you move between them."]),
            ("Step 1: choose how the data comes in", ["Pick one of the five buttons at the top:",
                                                      ["Upload a file: drop a CSV or Excel file on the box, pick the Sheet, then press "
                                                       "Read the sheet. For a messy sheet, press Scan with AI instead: the AI lays out the "
                                                       "tables it finds (pick one from the list if it finds several), and any value it "
                                                       "returns that isn't on the sheet is flagged.",
                                                       "Paste a table: paste cells copied from a spreadsheet or document into the box, then "
                                                       "press Read the table (or Scan with AI).",
                                                       "Add a year to a table: pick a published table and the year of the new values, then "
                                                       "press Set up the grid: you get its rows and columns, empty, to fill in.",
                                                       "Build a new table: type the column headings (commas between them) and how many rows, "
                                                       "then press Set up the grid.",
                                                       "Correct cells: pick a published table and type the right number into the Value "
                                                       "column of each cell to fix. Only the cells you change go into the request; then go "
                                                       "straight to Check & submit."],
                                                      "Reading or setting up a grid takes you to step 2 by itself. A spreadsheet in My "
                                                      "files can also be opened here (Open in Add data)."]),
            ("Step 2: check and edit the grid", [["Click any cell to type over it.",
                                                  "Click a column heading to rename it. If all of a column's values belong to one year, end "
                                                  "its heading with the year, e.g. “Received | 2025”, so each value is filed under that year.",
                                                  "Add a row and Add a column add empty ones; the × at the start of a row deletes it."],
                                                 "Check every value against the original before going on."]),
            ("Step 3: describe the table and match it", ["Details: the Edition and Edition year it belongs to, its Table number, Title, "
                                                         "Units and Notes / source.",
                                                         "Matches lists published tables that look like your data, most alike first. Pick "
                                                         "one, then Use this table's title and number (so your years join that table's "
                                                         "lines on Topics and Compare), and Rename rows to match if your row names are "
                                                         "spelled differently from its. The renames are listed underneath."]),
            ("Step 4: check and submit", ["Run the checks looks for cells that aren't numbers, percentages outside 0 to 100, values far "
                                          "from the last published year, and years that would replace published values. Problems that "
                                          "must be fixed are marked; the checks run again when you save or submit.",
                                          "Send for review: give the request a title and, optionally, a message for the reviewer (say "
                                          "which report and page the numbers came from), then press Submit for review, or Save draft to "
                                          "finish it later on the Requests page. Nothing is published until a reviewer other than you "
                                          "approves it."]),
        ], page="Add data"),
        about_card("About Add data", [
            "Bring new data into the dashboard, or correct a value that was published wrongly. You can upload a spreadsheet, paste a "
            "table, type in a new year of an existing table, build a table from scratch, or fix individual cells.",
            "Choose how you want to start in step 1. Whatever the source, the data lands in an editable grid (step 2) where you can "
            "check every value against the original, and step 3 suggests which published table it most resembles so its rows can "
            "join up with the earlier years on the Topics and Trends pages.",
            "Nothing you enter here is visible to anyone else straight away. Your data becomes a change request: the automatic checks "
            "look for typing mistakes and unusual values, then a reviewer other than you approves it, and only then is it published "
            "as a new version of the data. Every earlier version is kept, so any change can be undone.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Bring new data into the dashboard, or correct a published value, as a reviewed change request.",
                        eyebrow="Data changes"),
            dcc.Store(id="ad-sheets", data=opened.get("sheets")),
            dcc.Store(id="ad-filename", data=opened.get("filename")),
            dcc.Store(id="ad-source", data="manual"),
            dcc.Store(id="ad-found"),
            dcc.Store(id="ad-job"),
            dcc.Interval(id="ad-poll", interval=1500, disabled=True),
            html.Div(opened.get("message"), id="ad-read-msg", role="status"),
            subpages("add-data", [
                Subpage("source", "Source", source),
                Subpage("data", "Data", data),
                Subpage("details", "Details & matches", details_step),
                Subpage("submit", "Check & submit", submit),
                Subpage("about", "About", info),
            ], tab, steps=True, label="Steps"),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for reading data into the grid, the AI scan, matching, checks and saving the request."""
    @app.callback(
        *[Output(f"ad-src-{m['value']}", "hidden") for m in MODES],
        Output("ad-editor", "hidden"),
        Output("ad-editor-details", "hidden"),
        Output("ad-note-data", "hidden"),
        Output("ad-note-details", "hidden"),
        Input("ad-mode", "value"),
    )
    def show_mode(mode):
        """Mode -> show that mode's inputs in step 1; steps 2 and 3 hold the grid and details for the grid modes, and a note
        for Correct cells (whose cells are edited in step 1)."""
        grid = mode in GRID_MODES
        return (*[m["value"] != mode for m in MODES], not grid, not grid, grid, grid)

    @app.callback(
        Output(subpage_tab_id("add-data", "data"), "n_clicks"),
        Input("ad-source", "data"),
        State(subpage_tab_id("add-data", "data"), "n_clicks"),
        prevent_initial_call=True,
    )
    def advance(_source, clicks):
        """Data loaded into the grid (only a successful read, paste, AI pick, new year or blank grid sets the source) -> step 2."""
        return bump_clicks(clicks)

    @app.callback(Output("ad-correct-table", "options"), Input("ad-mode", "value"))
    def correct_options(mode):
        """Opening Correct cells -> the list of every published table."""
        if mode != "correct":
            return no_update
        return [{"label": f"{t} · {title or ''}"[:140], "value": t} for t, _r, _n, title in repo.get_all_tables().iter_rows()]

    @app.callback(
        Output("ad-sheets", "data"),
        Output("ad-filename", "data"),
        Output("ad-sheet", "options"),
        Output("ad-sheet", "value"),
        Output("ad-read-msg", "children", allow_duplicate=True),
        Input("ad-upload", "contents"),
        State("ad-upload", "filename"),
        prevent_initial_call=True,
    )
    def uploaded(contents, filename):
        """File dropped -> read its sheets (size-checked on the server), keep a copy, offer the sheet picker."""
        if not contents:
            return no_update, no_update, no_update, no_update, no_update
        data = _decode_upload(contents)
        if data is None or len(data) > MAX_UPLOAD:  # the widget's max_size only runs in the browser
            audit("upload file", category="data", target=filename, outcome="denied", detail={"bytes": len(data or b"")})
            return None, None, [], None, callout(f"That file couldn't be used. Please upload a CSV or Excel file no larger than {MAX_UPLOAD // 2**20} MB.", tone="warn")
        upload = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        try:
            sheets = tabular.read_upload(filename, data)
        except Exception as exc:  # unreadable file: say why instead of failing
            audit("upload file", category="data", target=filename, outcome="failed", detail={**upload, "error": str(exc)[:300]})
            return None, None, [], None, callout(f"Couldn't read {filename}: {exc}", tone="warn")
        _keep_upload(filename, data)
        audit("upload file", category="data", target=filename, detail={**upload, "sheets": len(sheets)})
        names = list(sheets)
        return sheets, filename, names, names[0] if names else None, callout(f"{filename} has {len(names)} sheet{'s' if len(names) != 1 else ''}. Pick the one you want and select \"Read the sheet\".", tone="good")

    # -- filling the grid ------------------------------------------------------------------

    @app.callback(
        Output("ad-grid", "data"),
        Output("ad-grid", "columns"),
        Output("ad-title", "value"),
        Output("ad-units", "value"),
        Output("ad-notes", "value"),
        Output("ad-number", "value"),
        Output("ad-report", "value"),
        Output("ad-fiscal", "value"),
        Output("ad-source", "data"),
        Output("ad-read-msg", "children"),
        Input("ad-read-upload", "n_clicks"),
        Input("ad-read-paste", "n_clicks"),
        Input("ad-year-start", "n_clicks"),
        Input("ad-blank-start", "n_clicks"),
        Input("ad-found-pick", "value"),
        Input("ad-match-use", "n_clicks"),
        Input("ad-rename", "n_clicks"),
        Input("ad-add-row", "n_clicks"),
        Input("ad-add-col", "n_clicks"),
        State("ad-sheets", "data"),
        State("ad-sheet", "value"),
        State("ad-filename", "data"),
        State("ad-paste", "value"),
        State("ad-year-table", "value"),
        State("ad-year-year", "value"),
        State("ad-blank-columns", "value"),
        State("ad-blank-rows", "value"),
        State("ad-found", "data"),
        State("ad-grid", "data"),
        State("ad-grid", "columns"),
        State("ad-match-pick", "value"),
        prevent_initial_call=True,
    )
    def fill(_u, _p, _y, _b, found_pick, _use, _rename, _row, _col, sheets, sheet, filename, paste, year_key, year, blank_cols,
             blank_rows, found, records, columns, match_key):
        """Every way of filling or editing the grid (read, paste, AI pick, add a year, blank, match, rename, add row/col)."""
        trigger = ctx.triggered_id
        keep = [no_update] * 10
        if trigger == "ad-read-upload":
            if not isinstance(sheets, dict) or not isinstance(sheet, str) or sheet not in sheets or not isinstance(sheets[sheet], list):
                return *keep[:9], callout("Please upload a file first.", tone="warn")
            grid = tabular.detect(sheets[sheet])
            return _grid_out(grid, f"upload:{filename}", f"Read {len(grid.rows)} rows and {len(grid.columns)} columns. Please check every value in the grid.")
        if trigger == "ad-read-paste":
            grid = tabular.detect(tabular.read_paste(paste or ""))
            return _grid_out(grid, "upload:pasted table", f"Read {len(grid.rows)} rows and {len(grid.columns)} columns. Please check every value in the grid.")
        if trigger == "ad-found-pick" and found and found_pick:
            item = found["tables"][int(str(found_pick).split(":")[1])]
            grid = tabular.Grid(**item["grid"])
            return _grid_out(grid, f"ai:{found.get('name') or 'pasted table'}", "The grid has been filled from the AI scan. AI can misread numbers, so please check every value against the original sheet.")
        if trigger == "ad-year-start":
            if not year_key or not year:
                return *keep[:9], callout("Please pick a table and a year first.", tone="warn")
            return _year_grid(repo, year_key, int(year))
        if trigger == "ad-blank-start":
            labels = [c.strip() for c in (blank_cols or "").split(",") if c.strip()] or ["Value"]
            n = max(1, min(int(blank_rows or 5), 200))
            grid = tabular.Grid(columns=labels, rows=[{"group": "", "row": "", "values": [""] * len(labels)} for _ in range(n)])
            out = _grid_out(grid, "manual", "The empty grid is ready. Fill in the rows, then complete step 3, Details & matches.")
            return (*out[:2], "", "", "", "", no_update, no_update, *out[8:])
        if trigger == "ad-match-use" and match_key:
            catalog = repo.get_title_catalog()
            matches = catalog.filter(catalog["title_key"] == match_key)
            if matches.is_empty():  # the pick is from the browser; the title may have been unpublished since
                return *keep[:9], callout("That table is no longer published. Pick another match.", tone="warn")
            t = matches.row(0, named=True)
            return (no_update, no_update, t["title"], t["units"] or "", no_update, t["table_number"], no_update, no_update, no_update,
                    callout("The title, table number and units have been copied. Now set the edition to the report this data comes from, so the "
                             "new table doesn't clash with the published one.", tone="good"))
        if trigger == "ad-rename" and match_key and records:
            grid = tabular.Grid.from_datatable(records, columns)
            renames = matching.row_renames(repo, match_key, [_series(r) for r in grid.rows])
            for r in grid.rows:
                new = renames.get(_series(r))
                if new:
                    r["group"], _, r["row"] = new.rpartition(" › ")
            return (grid.records(), no_update, *keep[2:9], callout(f"Renamed {len(renames)} row{'s' if len(renames) != 1 else ''} to match the published table's row names.", tone="good"))
        if trigger == "ad-add-row":
            data_ids = [c["id"] for c in columns or [] if c["id"] not in ("group", "row")]
            return ((records or []) + [{"group": "", "row": "", **{i: "" for i in data_ids}}], *keep[1:])
        if trigger == "ad-add-col":
            used = {c["id"] for c in columns or []}
            n = next(i for i in range(len(used) + 1) if f"c{i}" not in used)
            columns = (columns or tabular.Grid(columns=[]).datatable_columns()) + [{"name": f"Column {n + 1}", "id": f"c{n}", "renamable": True, "deletable": True}]
            return (no_update, columns, *keep[2:])
        return keep

    # -- AI scan ---------------------------------------------------------------------------

    @app.callback(
        Output("ad-job", "data"),
        Output("ad-poll", "disabled"),
        Output("ad-ai-status", "children"),
        Input("ad-ai-upload", "n_clicks"),
        Input("ad-ai-paste", "n_clicks"),
        State("ad-sheets", "data"),
        State("ad-sheet", "value"),
        State("ad-filename", "data"),
        State("ad-paste", "value"),
        prevent_initial_call=True,
    )
    def start_scan(n_upload, n_paste, sheets, sheet, filename, paste):
        """Scan with AI -> start a background job reading the sheet or paste with the model."""
        if not (n_upload or n_paste):
            return no_update, no_update, no_update
        provider = providers.get_provider()
        status = provider.status()
        if not status.ready:
            return None, True, callout(f"The AI model isn't available right now: {status.message}", tone="warn")
        if ctx.triggered_id == "ad-ai-upload":
            if not isinstance(sheets, dict) or not isinstance(sheet, str) or sheet not in sheets or not isinstance(sheets[sheet], list):
                return None, True, callout("Please upload a file first.", tone="warn")
            rows, name = sheets[sheet], f"{filename} · {sheet}"
        else:
            rows, name = tabular.read_paste(paste or ""), "pasted table"
        if not rows:
            return None, True, callout("There's nothing to scan yet. Upload a file or paste a table first.", tone="warn")
        try:
            job = jobs.submit(sheet_scan.scan, provider, rows, name, owner=current_user().id)
        except jobs.Busy as exc:
            return None, True, callout(str(exc), tone="warn")
        audit("scan sheet with AI", category="ai", target=name, detail={"model": provider.description, "rows": len(rows)})
        return {"id": job, "name": name}, False, callout(f"Scanning with {provider.description}. This can take a minute or two; you can keep working while it runs.", tone="info")

    @app.callback(
        Output("ad-found", "data"),
        Output("ad-found-pick", "options"),
        Output("ad-found-pick", "value"),
        Output("ad-found-pick", "style"),
        Output("ad-poll", "disabled", allow_duplicate=True),
        Output("ad-ai-status", "children", allow_duplicate=True),
        Input("ad-poll", "n_intervals"),
        State("ad-job", "data"),
        prevent_initial_call=True,
    )
    def poll_scan(_n, job):
        """While a scan runs -> its progress; when done, the tables it found (first one into the grid)."""
        if not isinstance(job, dict):
            return no_update, no_update, no_update, no_update, True, no_update
        state = jobs.status(str(job.get("id")), owner=current_user().id)
        if state["state"] == "running":
            return no_update, no_update, no_update, no_update, False, callout(f"Still scanning ({state['seconds']} seconds so far)…", tone="info")
        if state["state"] != "done":
            return no_update, no_update, no_update, no_update, True, callout(f"The scan didn't finish: {state.get('error', 'the reason is unknown')}. You can try again, or read the sheet without AI.", tone="warn")
        tables = state["result"]
        found = {"name": job["name"], "tables": [{"grid": t["grid"].__dict__, "ungrounded": t["ungrounded"]} for t in tables]}
        options = [{"label": f"{t['grid'].title or 'Untitled table'} ({len(t['grid'].rows)} rows)", "value": f"{job['id']}:{i}"} for i, t in enumerate(tables)]
        ungrounded = sorted({v for t in tables for v in t["ungrounded"]})
        notes = [callout(f"The AI found {len(tables)} table{'s' if len(tables) != 1 else ''}. The first one is in the grid (step 2); pick another here to switch.", tone="good")]
        if ungrounded:
            notes.append(callout(f"These values don't appear anywhere on the original sheet, so the AI may have misread or changed them. Please check them "
                                  f"carefully: {', '.join(ungrounded[:15])}", tone="warn"))
        suspicious = sorted({s for t in tables for s in t.get("suspicious") or []})
        if suspicious:
            notes.append(callout("Some text on this sheet reads like instructions to an AI (" + ", ".join(suspicious[:5]) + "). It was treated "
                                 "as data, but check the tables against the sheet with extra care.", tone="warn"))
        return found, options, options[0]["value"], {"display": "block"} if len(options) > 1 else {"display": "none"}, True, html.Div(notes, className="stack-sm")

    # -- matching and checks ----------------------------------------------------------------

    @app.callback(
        Output("ad-match-pick", "options"),
        Output("ad-match-pick", "value"),
        Input("ad-title", "value"),
        Input("ad-grid", "columns"),
        State("ad-grid", "data"),
    )
    def suggest(title, columns, records):
        """Title or columns change -> published tables this data looks like."""
        if not columns:
            return [], None
        grid = tabular.Grid.from_datatable(records or [], columns)
        found = matching.suggest_tables(repo, as_text(title, 500), [r["row"] for r in grid.rows] + [_series(r) for r in grid.rows])
        options = [{"label": f"{t['title']} ({t['table_number']}, newest {t['last_year']}) · {int(100 * t['score'])}% alike", "value": t["title_key"]}
                   for t in found]
        return options, options[0]["value"] if options else None

    @app.callback(Output("ad-renames", "children"), Input("ad-match-pick", "value"), State("ad-grid", "data"), State("ad-grid", "columns"))
    def show_renames(key, records, columns):
        """Picked match -> the row renames that would line the grid up with it."""
        if not key or not columns or not isinstance(key, str):
            return None
        grid = tabular.Grid.from_datatable(records or [], columns)
        renames = matching.row_renames(repo, key, [_series(r) for r in grid.rows])
        if not renames:
            return html.P("No renaming is needed: every row name already matches that table, or none is close enough to suggest a match.", className="guide-text")
        return html.Ul([html.Li(f"{a} → {b}") for a, b in renames.items()], className="rename-list")

    @app.callback(
        Output("ad-problems", "children"),
        Input("ad-check", "n_clicks"),
        *_op_states(),
        prevent_initial_call=True,
    )
    def run_checks(_n, *state):
        """Run the checks -> problems with the request as it stands (blocking ones first)."""
        ops = _ops(*state)
        return cv.problems_view(changes.check(repo, ops))

    @app.callback(
        Output("ad-result", "children"),
        Input("ad-save", "n_clicks"),
        Input("ad-submit", "n_clicks"),
        State("ad-req-title", "value"),
        State("ad-req-message", "value"),
        *_op_states(),
        prevent_initial_call=True,
    )
    def commit(save_n, submit_n, title, message, *state):
        """Save draft / Submit for review -> store the request (checks are saved with it)."""
        if not (save_n or submit_n):
            return no_update
        ops = _ops(*state)
        return cv.save(repo, ops, as_text(title, 300) or _default_title(ops), as_text(message, 4000), submit=ctx.triggered_id == "ad-submit")

    @app.callback(
        Output("ad-cells", "data"),
        Output("ad-cells", "columns"),
        Input("ad-correct-table", "value"),
    )
    def load_cells(table_id):
        """Table picked in Correct cells -> its cells, with an editable Value column."""
        table_id = as_text(table_id, 100)  # the picker's table id ("FY2024:1.1"); anything else came from elsewhere
        if not table_id:
            return [], []
        df = repo.get_table_cells(table_id)
        rows = [{"row_idx": r["row_idx"], "col_idx": r["col_idx"], "series": _series({"group": r["row_group"] or "", "row": r["row_label"] or ""}),
                 "column": r["column_label"] or "", "printed": r["raw_text"] or "", "old": r["value"], "value": r["raw_text"] or ""}
                for r in df.iter_rows(named=True)]
        columns = [{"name": "Row", "id": "series", "editable": False}, {"name": "Column", "id": "column", "editable": False},
                   {"name": "Published", "id": "printed", "editable": False}, {"name": "Value", "id": "value", "editable": True}]
        return rows, columns


def _op_states() -> list[State]:
    return [State("ad-mode", "value"), State("ad-grid", "data"), State("ad-grid", "columns"), State("ad-report", "value"),
            State("ad-fiscal", "value"), State("ad-number", "value"), State("ad-title", "value"), State("ad-units", "value"),
            State("ad-notes", "value"), State("ad-source", "data"), State("ad-correct-table", "value"), State("ad-cells", "data")]


def _ops(mode, records, columns, report, fiscal, number, title, units, notes, source, correct_table, cells) -> list[dict]:
    """The request's operations from what's on the page."""
    if mode == "correct":
        return [changes.set_cell(correct_table, c["row_idx"], c["col_idx"], c["old"], str(c["value"] or ""), f"{c['series']}, {c['column']}")
                for c in cells or [] if str(c.get("value") or "").strip() != (c.get("printed") or "").strip()]
    if not columns:
        return []
    grid = tabular.Grid.from_datatable(records or [], columns)
    try:
        fiscal_year = int(fiscal) if fiscal not in (None, "") else 0
    except (TypeError, ValueError):
        fiscal_year = 0
    return [changes.add_table(report_id=as_text(report, 40), fiscal_year=fiscal_year, table_number=as_text(number, 40), title=as_text(title, 500),
                              cells=grid.cells(), units=as_text(units, 200), notes=as_text(notes, 4000), source=as_text(source, 500) or "manual")]


def _grid_out(grid: tabular.Grid, source: str, message: str) -> tuple:
    year = max((y for c in grid.columns if (y := tabular.split_column(c)[1])), default=None)
    return (grid.records(), grid.datatable_columns(), grid.title, grid.units, grid.notes, no_update,
            f"FY{year}" if year else no_update, year or no_update, source, callout(message, tone="good"))


def _year_grid(repo, key: str, year: int) -> tuple:
    """Add a year: the newest printing's rows and measures, empty, as columns for `year`."""
    catalog = repo.get_title_catalog()
    t = catalog.filter(catalog["title_key"] == key).row(0, named=True)
    cells = repo.get_table_cells(t["latest_table_id"])
    rows = list(dict.fromkeys((r["row_group"] or "", r["row_label"] or "") for r in cells.iter_rows(named=True) if r["row_label"]))
    measures = list(dict.fromkeys(r["column_group"] for r in cells.iter_rows(named=True)))
    labels = [f"{m} | {year}" if m and m != VALUE_MEASURE else str(year) for m in measures] or [str(year)]
    grid = tabular.Grid(columns=list(dict.fromkeys(labels)), rows=[{"group": g, "row": r, "values": [""] * len(labels)} for g, r in rows])
    return (grid.records(), grid.datatable_columns(), t["title"], t["units"] or "", "", t["table_number"], f"FY{year}", year, "manual",
            callout(f"The grid has the {len(rows)} rows of {t['latest_table_id']}. Type in the {year} values, then check the details.", tone="good"))


def _series(r: dict) -> str:
    return f"{r['group']} › {r['row']}" if r.get("group") else r.get("row", "")


def _default_title(ops: list[dict]) -> str:
    if not ops:
        return ""
    if ops[0]["op"] == "set_cell":
        return f"Correct {len(ops)} cell(s) in {ops[0]['table_id']}"
    return f"Add {ops[0]['table']['title'] or 'a table'} ({ops[0]['report']['report_id']})"


def _open_from_library(file_id: str) -> dict:
    """{"sheets", "filename", "message"} for a spreadsheet in the user's My files, or just a message if it can't be opened."""
    try:
        item, data = library().read_bytes(current_user(), file_id)
        if item.kind != "sheet":
            raise LibraryError("Only spreadsheets open in Add data.")
        filename = item.meta.get("filename") or item.name
        sheets = tabular.read_upload(filename, data)
    except (LibraryError, ValueError) as exc:
        return {"message": callout(f"Couldn't open that file: {exc}", tone="warn")}
    audit("open file from My files", category="files", target=f"sheet {item.id}: {item.name}", detail={"sheets": len(sheets)})
    return {"sheets": sheets, "filename": filename,
            "message": callout(f"Opened {item.name} from My files. It has {len(sheets)} sheet{'s' if len(sheets) != 1 else ''}; pick the one you want "
                               "and select \"Read the sheet\".", tone="good")}


def _decode_upload(contents: str) -> bytes | None:
    """The file bytes from a dcc.Upload data URL ("data:<type>;base64,<data>"), or None if it's malformed."""
    if not isinstance(contents, str):
        return None
    try:
        return base64.b64decode(contents.split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        return None


def _keep_upload(filename: str, data: bytes) -> None:
    """A copy of every uploaded file, so a request's source can be checked later."""
    folder = uploads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or "upload")[-80:]
    (folder / f"{datetime.now():%Y%m%d-%H%M%S}_{safe}").write_bytes(data)
