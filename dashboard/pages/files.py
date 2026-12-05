"""My files: each user's Drive-style storage for the reports, charts, graph drafts and spreadsheets they keep.

Browse folders (click a folder row to open it, the path above the list to go
back), or switch the view to every report, chart, graph draft or spreadsheet at
once. Pick an item to open, download, rename, move or delete it. Charts reopen as
live charts here and spreadsheets open in Add data (for accounts that can use it).
Graph drafts from the retired Graph builder are kept (rename, move or delete them).
Work is saved here from the Reports page, the charts' "Save to My files" buttons
(Make a graph's among them) and What if.

Everything is private to its owner; models/library.py checks ownership on every
call, so ids sent from the browser can't reach anyone else's files.

Google Drive (when GOOGLE_CLIENT_ID/SECRET are set): Connect Google Drive sends the
browser through Google's consent (dashboard/google_auth.py); then Save to Google Drive
uploads the selected report (as a PDF) or spreadsheet (converted to a Google Sheet)
into a "ChallengeX Analytics" folder in the user's Drive (auth/google.py).
"""
from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
from typing import Optional

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update
from flask import current_app, session

from auth import google
from dashboard.auth import audit, can, current_user
from dashboard.components import SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages
from dashboard.sources_view import viewer_href
from dashboard.google_auth import drive_tokens
from dashboard.library_view import clean_figure
from dashboard.state import bump, library, picked_row
from models.library import MAX_FILE, Item, LibraryError

PATH = "/files"
NAME = "My files"
ICON = "▣"
SECTION = "Workspace"
PERMISSION = "explore"

ICONS = {"folder": "📁", "report": "📄", "chart": "📈", "graph": "✚", "sheet": "▦"}
VIEW_NAMES = {"browse": "Folders", "report": "Reports", "chart": "Charts", "graph": "Graph drafts", "sheet": "Spreadsheets"}
VIEWS = [{"label": html.Span(text), "value": value} for value, text in VIEW_NAMES.items()]
SHEET_SUFFIXES = (".csv", ".txt", ".tsv", ".xlsx", ".xlsm")
TOP = "top"  # the breadcrumb / move-target value for the top level
COLUMNS = [
    {"name": "Name", "id": "name"},
    {"name": "Kind", "id": "kind"},
    {"name": "Modified", "id": "modified"},
    {"name": "Size", "id": "size"},
]


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Files (toolbar, list and the selected item's panel), Google Drive (when Google is set up), About."""
    table = data_table("files-table", page_size=50)
    table.style_cell_conditional = [{"if": {"column_id": "name"}, "fontWeight": "600"}]
    drive = _drive_panel()
    files = [
        html.Section(
            [
                html.Div([html.Nav(id="files-crumbs", className="files-crumbs", **{"aria-label": "Folder path"}),
                          html.Span(id="files-usage", className="topbar-meta files-usage")], className="files-bar"),
                dcc.RadioItems(id="files-view", options=VIEWS, value="browse", inline=True, className="chart-types"),
                html.Div(
                    [
                        dcc.Input(id="files-folder-name", className="text-input", placeholder="Name for a new folder", debounce=False),
                        html.Button("New folder", id="files-new-folder", className="btn btn-ghost", n_clicks=0),
                        dcc.Upload(html.Button("⤒  Upload", className="btn btn-primary", type="button"), id="files-upload", multiple=True,
                                   max_size=MAX_FILE, accept=",".join(SHEET_SUFFIXES + (".pdf",))),
                    ],
                    className="filter-actions files-tools",
                ),
                html.P(f"Upload spreadsheets (CSV or Excel) and PDFs up to {MAX_FILE // 2**20} MB each into the open folder. Select a "
                       "folder to open it, or any other item to see it and rename, move, download or delete it.", className="guide-text"),
                html.Div(id="files-msg"),
                table,
            ],
            className="card panel stack-sm",
        ),
        html.Section(
            [
                html.Div(id="files-detail"),
                html.Div(
                    [
                        html.Div([html.Button("⤓ Download", id="files-download-btn", className="btn btn-primary", n_clicks=0, hidden=True),
                                  html.Button("Save to Google Drive", id="files-drive-save", className="btn btn-ghost", n_clicks=0, hidden=True)],
                                 className="filter-actions"),
                        dcc.Loading(html.Div(id="files-drive-msg"), type="dot"),
                        html.Div([html.Label("Rename", className="field-label", htmlFor="files-rename-to"),
                                  dcc.Input(id="files-rename-to", className="text-input"),
                                  html.Button("Rename", id="files-rename", className="btn btn-ghost", n_clicks=0)], className="files-manage-row"),
                        html.Div([html.Label("Move to", className="field-label", htmlFor="files-move-to"),
                                  dcc.Dropdown(id="files-move-to", clearable=False),
                                  html.Button("Move", id="files-move", className="btn btn-ghost", n_clicks=0)], className="files-manage-row"),
                        dcc.ConfirmDialogProvider(html.Button("Delete", className="btn btn-danger"), id="files-delete",
                                                  message="Delete this permanently? Deleting a folder also deletes everything inside it. This can't be undone."),
                    ],
                    className="form-stack",
                ),
            ],
            # The controls stay in the page (hidden until something is picked) so the callbacks that read them always can.
            id="files-detail-card", className="card panel stack-sm", hidden=True,
        ),
    ]
    info = [
        how_it_works([
            ("Find your files", [["Folders (the first button above the list) shows one folder at a time. Click a folder in the list to "
                                  "open it; the path above the list shows where you are, and clicking a part of it goes back up.",
                                  "Reports, Charts, Graph drafts and Spreadsheets list every file of that kind, wherever it's filed."],
                                 "The list shows each file's name, kind, when it was last changed and its size. " + SORT_TABLE]),
            ("Add files", [["New folder: type a name in the box and press New folder. It's made inside the folder you have open.",
                            "⤒ Upload: choose CSV or Excel spreadsheets and PDFs (several at once if you like) to put them in the open "
                            "folder. A message says what was uploaded, and what wasn't and why.",
                            "Elsewhere in the dashboard: building a report on the Reports page, Save to My files beside a chart "
                            "(on Make a graph too), and Keep in My files on the Dashboard's What if tab all put their result here."]]),
            ("Open a file", ["Click any file to show it underneath the list, with what it is and when it was made. What you can do "
                             "depends on its kind:",
                             ["Report (PDF): Open in the viewer, or Publish to the Report Library to share it with everyone.",
                              "Chart: the chart itself is drawn, just as you saved it.",
                              "Graph draft (from the old Graph builder): kept for you to rename, move or delete; Make a graph "
                              "replaced the builder.",
                              "Spreadsheet: Preview in the viewer, or Open in Add data to propose it as data (Analyst accounts and above)."]]),
            ("Download, rename, move or delete", [["⤓ Download saves the file to your computer.",
                                                   "Rename: type the new name and press Rename.",
                                                   "Move to: pick a folder (or the top level) and press Move.",
                                                   "Delete: asks you to confirm, then deletes it for good. Deleting a folder deletes "
                                                   "everything inside it."]]),
            ("Google Drive (when it's set up)", ["On the Google Drive tab, Connect Google Drive once; after that, Save to Google Drive "
                                                 "appears next to Download for a file you've opened. The dashboard can only see the files "
                                                 "it saves there. Disconnect ends the connection."]),
        ], page="My files"),
        about_card("About My files", [
            "Your own private space for the work you do in the dashboard: PDF reports, saved charts, graph drafts and spreadsheets. "
            "Everything here is kept with your account, so it is still here the next time you sign in.",
            "Work arrives here in several ways. The Reports page keeps a copy of each report you build, the \"Save to My files\" "
            "button beside charts on Topics, Trends and Make a graph keeps a chart exactly as you had it, and What if keeps "
            "a scenario as a spreadsheet. You can also upload your own spreadsheets and PDFs.",
            "Only you can see your files; not even administrators can open them from the dashboard. Organize them into folders, or "
            "use the buttons above the list to see every report, chart, draft or spreadsheet at once wherever it is filed.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Your private space for reports, saved charts, graph drafts and spreadsheets.", eyebrow="Explore"),
            _notice(),
            dcc.Store(id="files-folder", storage_type="session"),  # open folder id (None: top level)
            dcc.Store(id="files-selected"),                        # selected item id
            dcc.Store(id="files-changed", data=0),
            dcc.Download(id="files-download"),
            subpages("files", [
                Subpage("files", "Files", files),
                Subpage("drive", "Google Drive", [drive]) if drive is not None else None,
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for listing, navigating, the file actions, the selected item's panel and downloads."""

    @app.callback(
        Output("files-table", "data"),
        Output("files-table", "columns"),
        Output("files-crumbs", "children"),
        Output("files-usage", "children"),
        Input("files-folder", "data"),
        Input("files-view", "value"),
        Input("files-changed", "data"),
    )
    def listing(folder_id, view, _changed):
        """Folder, view or a change -> the items to list, the folder path and the storage used."""
        store, user = library(), current_user()
        try:
            view = view if isinstance(view, str) and view in VIEW_NAMES else "browse"  # the view picker's value; anything else came from elsewhere
            if view != "browse":
                items, crumbs = store.recent(user, kind=view, limit=500), [html.Span(f"All your {VIEW_NAMES.get(view, 'files').lower()}", className="files-crumb-here")]
            else:
                chain = store.breadcrumbs(user, folder_id)
                items, crumbs = store.list(user, folder_id), _crumbs(chain)
        except LibraryError:  # the open folder was deleted (or the stored id is stale): back to the top
            items, crumbs = store.list(user, None), _crumbs([])
        used = store.usage(user)
        quota = f" of {store.quota // 2**20} MB" if store.quota else ""
        return [_row(i) for i in items], COLUMNS, crumbs, f"{_size(used) or '0 KB'}{quota} used"

    @app.callback(
        Output("files-folder", "data"),
        Output("files-selected", "data"),
        Output("files-table", "active_cell"),
        Input("files-table", "active_cell"),
        Input({"type": "files-crumb", "index": ALL}, "n_clicks"),
        State("files-table", "derived_viewport_data"),
        prevent_initial_call=True,
    )
    def navigate(active, crumb_clicks, rows):
        """Folder row clicked -> open it; other row -> select it; path segment clicked -> go back up to it."""
        trigger = ctx.triggered_id
        if isinstance(trigger, dict):  # a breadcrumb
            if not any(crumb_clicks or []):
                return no_update, no_update, no_update
            index = trigger["index"]
            if index == TOP:
                return None, None, None
            if not (isinstance(index, str) and index.isdigit()):  # a folder id as a string (see _crumbs); anything else came from elsewhere
                return no_update, no_update, no_update
            return int(index), None, None
        row = picked_row(active, rows)
        if not row:
            return no_update, no_update, no_update
        if row.get("_kind") == "folder":
            return row.get("_id"), None, None
        return no_update, row.get("_id"), None

    @app.callback(
        Output("files-msg", "children"),
        Output("files-changed", "data"),
        Output("files-folder-name", "value"),
        Output("files-selected", "data", allow_duplicate=True),
        Input("files-new-folder", "n_clicks"),
        Input("files-upload", "contents"),
        Input("files-rename", "n_clicks"),
        Input("files-move", "n_clicks"),
        Input("files-delete", "submit_n_clicks"),
        State("files-upload", "filename"),
        State("files-folder-name", "value"),
        State("files-folder", "data"),
        State("files-view", "value"),
        State("files-selected", "data"),
        State("files-rename-to", "value"),
        State("files-move-to", "value"),
        State("files-changed", "data"),
        prevent_initial_call=True,
    )
    def act(_new, contents, _rename, _move, _delete, filenames, folder_name, folder_id, view, selected, rename_to, move_to, changed):
        """New folder / Upload / Rename / Move / Delete -> do it, then refresh the list."""
        trigger = ctx.triggered_id
        value = ctx.triggered[0]["value"] if ctx.triggered else None
        if not value:  # a button appearing (n_clicks 0) or an empty upload isn't an action
            return no_update, no_update, no_update, no_update
        store, user = library(), current_user()
        here = folder_id if view == "browse" else None
        clear_name, keep_selected = no_update, no_update
        try:
            if trigger == "files-new-folder":
                item = store.create_folder(user, folder_name or "", here)
                msg, clear_name = callout(f"Created the folder “{item.name}”.", tone="good"), ""
            elif trigger == "files-upload":
                msg = _upload(store, user, contents, filenames, here)
            elif trigger == "files-rename":
                item = store.rename(user, selected, rename_to or "")
                msg = callout(f"The item has been renamed to “{item.name}”.", tone="good")
            elif trigger == "files-move":
                if move_to not in (None, TOP) and not isinstance(move_to, int):
                    raise LibraryError("Please pick a folder to move it to.")  # the picker only offers folder ids; anything else came from elsewhere
                item = store.move(user, selected, None if move_to in (None, TOP) else move_to)
                msg = callout(f"“{item.name}” has been moved.", tone="good")
            else:
                item = store.get(user, selected)
                removed = store.delete(user, selected)
                msg = callout(f"Deleted “{item.name}”" + (f" and the {removed - 1} item{'s' if removed != 2 else ''} inside it." if removed > 1 else "."), tone="good")
                keep_selected = None
        except LibraryError as exc:
            return callout(str(exc), tone="warn"), no_update, no_update, no_update
        return msg, bump(changed), clear_name, keep_selected

    @app.callback(
        Output("files-detail", "children"),
        Output("files-detail-card", "hidden"),
        Output("files-download-btn", "hidden"),
        Output("files-drive-save", "hidden"),
        Output("files-rename-to", "value"),
        Output("files-move-to", "options"),
        Output("files-move-to", "value"),
        Input("files-selected", "data"),
        Input("files-changed", "data"),
    )
    def show_selected(selected, _changed):
        """Selected item -> its panel: what it is and how to open it, with rename / move / delete (and download for files)."""
        hide = None, True, True, True, no_update, no_update, no_update
        if selected is None:
            return hide
        store, user = library(), current_user()
        try:
            item = store.get(user, selected)
        except LibraryError:
            return hide
        folders = [{"label": "Top level", "value": TOP}] + [{"label": path, "value": fid} for fid, path in store.folders(user) if fid != item.id]
        is_file = item.kind in ("report", "sheet")
        drive = drive_tokens()
        return (_detail(store, user, item), False, not is_file, not (is_file and drive is not None and drive.email(user.id)), item.name, folders,
                item.parent_id if item.parent_id is not None else TOP)

    @app.callback(
        Output("files-drive-msg", "children"),
        Input("files-drive-save", "n_clicks"),
        State("files-selected", "data"),
        prevent_initial_call=True,
    )
    def save_to_drive(n, selected):
        """Save to Google Drive -> upload the selected report (PDF) or spreadsheet (as a Google Sheet) to the user's Drive."""
        if not n:
            return no_update
        drive, user = drive_tokens(), current_user()
        if drive is None:
            return callout("Google Drive hasn't been set up on this dashboard. An administrator can switch it on; see docs/GOOGLE_SETUP.md.", tone="warn")
        try:
            item, data = library().read_bytes(user, selected)
            name, mime, convert = _drive_format(item)
            result = google.upload(current_app.extensions["cx_google"], drive, user.id, name, data, mime, convert)
        except (LibraryError, google.GoogleError) as exc:
            audit("save to google drive", category="files", outcome="failed", target=str(selected), detail={"reason": str(exc)[:200]})
            return callout(str(exc), tone="warn")
        audit("save to google drive", category="files", target=f"{item.kind} {item.id}: {item.name}", detail={"drive_file": result.get("id")})
        link = result.get("webViewLink") or ""
        opened = [html.A("Open it in Google Drive ↗", href=link, target="_blank", rel="noopener noreferrer", className="text-link")] \
            if link.startswith("https://") else []  # only ever link to an https address Google gave back
        return html.Div([callout(f"Saved “{result.get('name', name)}” to your Google Drive, in the “{google.DRIVE_FOLDER}” folder.", tone="good"), *opened],
                        className="stack-sm")

    @app.callback(
        Output("files-drive-status", "children"),
        Output("files-drive-connect", "hidden"),
        Output("files-drive-disconnect-wrap", "hidden"),
        Output("files-drive-save", "hidden", allow_duplicate=True),
        Input("files-drive-disconnect", "submit_n_clicks"),
        prevent_initial_call=True,
    )
    def disconnect_drive(n):
        """Disconnect -> revoke the dashboard's Drive access with Google and forget the stored token."""
        drive = drive_tokens()
        if not n or drive is None:
            return no_update, no_update, no_update, no_update
        user = current_user()
        google.revoke(drive, user.id)
        audit("disconnect google drive", category="files")
        return _drive_status(drive, user), False, True, True

    @app.callback(
        Output("files-download", "data"),
        Output("files-msg", "children", allow_duplicate=True),
        Input("files-download-btn", "n_clicks"),
        State("files-selected", "data"),
        prevent_initial_call=True,
    )
    def download(n, selected):
        """Download -> the selected report or spreadsheet, under its name."""
        if not n:
            return no_update, no_update
        try:
            item, data = library().read_bytes(current_user(), selected)
        except LibraryError as exc:
            return no_update, callout(str(exc), tone="warn")
        return dcc.send_bytes(data, _download_name(item)), no_update


# -- pieces ------------------------------------------------------------------------


def _notice():
    """A one-time message left in the session (the result of connecting Google Drive)."""
    message = session.pop("files_notice", None)
    return callout(message, tone="info") if message else None


def _drive_panel():
    """Google Drive: connected as whom, Connect / Disconnect. Nothing when Google isn't configured."""
    drive = drive_tokens()
    if drive is None:
        return None
    connected = bool(drive.email(current_user().id))
    return panel(
        "Google Drive",
        html.Div(
            [
                html.Div(_drive_status(drive, current_user()), id="files-drive-status"),
                html.Div(
                    [
                        # A real link: connecting is a full-page trip to Google's consent screen and back.
                        html.A("Connect Google Drive", href="/auth/google/drive", id="files-drive-connect", className="btn btn-primary",
                               hidden=connected),
                        html.Div(dcc.ConfirmDialogProvider(html.Button("Disconnect", className="btn btn-ghost"), id="files-drive-disconnect",
                                                           message="Disconnect Google Drive? The dashboard will no longer be able to save to it. Files already in your Drive stay there."),
                                 id="files-drive-disconnect-wrap", hidden=not connected),
                    ],
                    className="filter-actions files-drive-actions",
                ),
                html.P("Your privacy is protected: the dashboard can only see the files it saves to your Drive, which go into a "
                       "\u201cChallengeX Analytics\u201d folder. It can never see, open or change anything else in your Drive, and you "
                       "can disconnect at any time, here or in your Google account settings.", className="guide-text"),
            ],
            className="stack-sm",
        ),
        subtitle="Connect your Google account to save copies of your reports and spreadsheets to Google Drive. Reports are saved as "
                 "PDFs, and spreadsheets are converted to Google Sheets so you can keep working on them there.",
    )


def _drive_status(drive, user) -> html.P:
    email = drive.email(user.id)
    return html.P(f"Connected to the Google account {email}." if email else "Google Drive isn't connected yet. Connect it to start saving files there.",
                  className="guide-text files-drive-state")


def _drive_format(item: Item) -> tuple[str, str, Optional[str]]:
    """(file name, MIME type, Google type to convert to or None) for uploading an item to Drive."""
    if item.kind == "report":
        return _download_name(item), "application/pdf", None
    name = _download_name(item)
    mime = {".csv": "text/csv", ".tsv": "text/tab-separated-values", ".txt": "text/plain",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12"}.get(Path(name).suffix.lower(), "text/csv")
    return Path(name).stem, mime, google.SHEETS_MIME


def _upload(store, user, contents: list, filenames: list, folder_id: Optional[int]):
    """Store each uploaded file: spreadsheets as sheets, PDFs as reports. Sizes and types are checked here, not just in the browser."""
    saved, refused = [], []
    for content, name in zip(contents or [], filenames or []):
        name = Path(str(name or "file")).name
        data = _decode(content)
        lower = name.lower()
        if lower.endswith(".pdf") and data.startswith(b"%PDF-"):
            kind = "report"
        elif lower.endswith(SHEET_SUFFIXES) and data:
            kind = "sheet"
        else:
            refused.append(name)
            continue
        try:
            store.save_bytes(user, kind, Path(name).stem if kind == "report" else name, data, parent_id=folder_id,
                             meta={"filename": name, "source": "upload"})
            saved.append(name)
        except LibraryError as exc:
            refused.append(f"{name} ({exc})")
    parts = []
    if saved:
        parts.append(callout(f"Uploaded {', '.join(saved)}. You'll find {'them' if len(saved) != 1 else 'it'} in the list below.", tone="good"))
    if refused:
        parts.append(callout(f"Not uploaded: {', '.join(refused)}. Only CSV, Excel and PDF files up to {MAX_FILE // 2**20} MB can be uploaded, "
                              "and a file named .pdf must really be a PDF.", tone="warn"))
    return html.Div(parts, className="stack-sm")


def _detail(store, user, item: Item) -> html.Div:
    """What the selected item is, and how to open it (the manage controls are static, in the layout)."""
    open_part, actions = [], []
    if item.kind == "chart":
        try:
            figure = clean_figure(store.read_json(user, item.id)[1])
        except LibraryError as exc:
            figure, open_part = None, [callout(str(exc), tone="warn")]
        if figure is None and not open_part:
            open_part = [callout("This chart has nothing to draw, because it was saved before any data had been shown on it.", tone="info")]
        if figure:
            open_part = [dcc.Graph(figure=figure, config={"displaylogo": False, "responsive": True}, className="graph", style={"height": "420px"})]
    elif item.kind == "graph":
        open_part = [html.P("A draft from the Graph builder, which Make a graph has replaced: there you give it the data and the "
                            "dashboard draws the graphs. The draft is kept; you can rename, move or delete it.", className="guide-text")]
    elif item.kind == "sheet":
        actions.append(dcc.Link("Preview in the viewer", href=viewer_href(file=item.id), className="btn btn-ghost"))
        if can("contribute"):
            actions.append(dcc.Link("Open in Add data →", href=f"/add-data?file={item.id}", className="btn btn-primary"))
    elif item.kind == "report":
        # Reports are PDFs: read them in the dashboard's viewer, and share them in the Report Library (no review needed).
        actions.append(dcc.Link("Open in the viewer", href=viewer_href(file=item.id), className="btn btn-primary"))
        if can("publish"):
            actions.append(dcc.Link("Publish to the Report Library →", href=f"/library?tab=publish&file={item.id}", className="btn btn-ghost"))
    facts = [("Kind", item.kind_label), ("Modified", _when(item.updated_at)), ("Created", _when(item.created_at))]
    if item.size and not item.is_folder:
        facts.append(("Size", _size(item.size)))
    if item.meta.get("indicators"):
        facts.append(("Graphs included", ", ".join(item.meta["indicators"])[:300]))
    return html.Div(
        [
            html.H2(f"{ICONS.get(item.kind, '')} {item.name}", className="panel-title"),
            html.Dl([part for k, v in facts for part in (html.Dt(k), html.Dd(v))], className="facts"),
            html.Div(actions, className="filter-actions") if actions else None,
            *open_part,
        ],
        className="stack-sm",
    )


def _crumbs(chain: list[Item]) -> list:
    """The folder path as buttons: My files / Folder / Subfolder (the last one, where you are, isn't a button)."""
    parts = [(TOP, "My files")] + [(str(f.id), f.name) for f in chain]
    out = []
    for i, (index, label) in enumerate(parts):
        if i:
            out.append(html.Span("/", className="files-crumb-sep", **{"aria-hidden": "true"}))
        if i == len(parts) - 1:
            out.append(html.Span(label, className="files-crumb-here", **{"aria-current": "page"}))
        else:
            out.append(html.Button(label, id={"type": "files-crumb", "index": index}, className="files-crumb", n_clicks=0))
    return out


def _row(item: Item) -> dict:
    return {"name": f"{ICONS.get(item.kind, '')}  {item.name}", "kind": item.kind_label, "modified": _when(item.updated_at),
            "size": "" if item.is_folder else _size(item.size), "_id": item.id, "_kind": item.kind}


def _decode(content: str) -> bytes:
    """A dcc.Upload data URL's bytes; empty if it's malformed (the caller refuses empty files)."""
    try:
        return base64.b64decode(str(content).split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        return b""


def _download_name(item: Item) -> str:
    """A safe download file name: the item's name, with the right extension."""
    original = item.meta.get("filename") or ""
    suffix = ".pdf" if item.kind == "report" else (Path(original).suffix.lower() if Path(original).suffix.lower() in SHEET_SUFFIXES else ".csv")
    stem = "".join(c if c.isalnum() or c in " ._-" else "_" for c in item.name).strip(" .") or "file"
    return stem if stem.lower().endswith(suffix) else f"{stem}{suffix}"


def _size(n: int) -> str:
    if not n:
        return ""
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / 2**20:.1f} MB"


def _when(stamp: Optional[str]) -> str:
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M") if stamp else ""
    except ValueError:
        return stamp or ""
