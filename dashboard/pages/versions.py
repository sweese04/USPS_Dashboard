"""Data versions: every published version of the data, what changed in it, and (root) rolling back."""
from __future__ import annotations

from dash import Dash, Input, Output, State, dcc, html, no_update

from dashboard.auth import current_user
from dashboard.components import SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages
from dashboard.state import bump, data_service
from models.requests import RequestError
from utils.versions import VersionError

PATH = "/versions"
NAME = "Data versions"
ICON = "⟲"
SECTION = "Data changes"
PERMISSION = "explore"

COLUMNS = [
    {"name": "Version", "id": "version", "type": "numeric"},
    {"name": "", "id": "live"},
    {"name": "Published", "id": "at"},
    {"name": "Change", "id": "title"},
    {"name": "Author", "id": "author"},
    {"name": "Approved by", "id": "reviewer"},
    {"name": "Request", "id": "request"},
    {"name": "What changed", "id": "summary"},
]


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: History, Roll back (root only: the tab isn't drawn for anyone else), About."""
    user = current_user()
    history = [
        panel("History", data_table("ver-table", page_size=25),
              subtitle="Every published version, newest first, with who wrote the change, who approved it, and a summary of what changed. "
                       "The version marked live is the one everyone is currently seeing."),
    ]
    rollback = [
        panel(
            "Roll back",
            html.Div(
                [
                    html.P("Switch everyone to a different saved version, earlier or later than the current one. Use this if a "
                           "published change turns out to be wrong. Nothing is deleted when you roll back, so you can always switch "
                           "forward again. Everyone sees the version you choose the next time their page refreshes.", className="guide-text"),
                    dcc.Dropdown(id="ver-pick", placeholder="Pick the version to make live"),
                    dcc.ConfirmDialogProvider(html.Button("Make this version live", className="btn btn-danger"), id="ver-rollback",
                                              message="Switch everyone to this version of the data? You can switch back at any time."),
                    html.Div(id="ver-msg"),
                ],
                className="form-stack",
            ),
        ),
    ]
    info = [
        how_it_works([
            ("Read the history", ["The History tab lists every published version, newest first: who wrote the change, who approved "
                                  "it, and a summary of what changed. The version marked live is the one everyone sees now. " + SORT_TABLE,
                                  "The “Data v…” chip in the top bar always shows the live version; click it to come here."]),
            ("Roll back (root only)", ["On the Roll back tab, pick a version in the list and press Make this version live, then "
                                       "confirm. Everyone switches to it the next time their page refreshes, and a message says it's "
                                       "done. Nothing is deleted, so you can switch forward again the same way."]),
            ("Where new versions come from", ["A new version is published each time a reviewer approves a change request on the "
                                              "Requests page. To change the data, use Add data or the Graph builder, not this page."]),
        ], page="Data versions"),
        about_card("About Data versions", [
            "A complete history of the data. Every time a reviewer approves a change request, a new version of the data is "
            "published, and every earlier version is kept.",
            "Nobody edits the live data directly. Each change is written as a request, checked by a reviewer, and then published as "
            "a whole new version, which keeps a permanent record of who changed what and when. Because old versions are never "
            "deleted, any mistake can be undone by switching back to an earlier version (the root account does this under Roll back).",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "Every published version of the data, who changed it and who approved it.", eyebrow="Data changes"),
            dcc.Store(id="ver-changed", data=0),
            subpages("versions", [
                Subpage("history", "History", history),
                Subpage("rollback", "Roll back", rollback) if user and user.can("rollback") else None,
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for the history and rolling back."""
    @app.callback(
        Output("ver-table", "data"),
        Output("ver-table", "columns"),
        Input("ver-changed", "data"),
    )
    def load(_changed):
        """The version history, newest first."""
        rows = data_service().history()
        return [{**r, "live": "● live" if r["live"] else "", "at": r["at"].replace("T", " ")[:16],
                 "request": f"#{r['request_id']}" if r["request_id"] else "", "summary": r["summary"][:300]} for r in rows], COLUMNS

    @app.callback(Output("ver-pick", "options"), Input("ver-changed", "data"))
    def options(_changed):
        """Versions to roll back to."""
        return [{"label": f"Version {r['version']}: {r['title']}" + (" (live)" if r["live"] else ""), "value": r["version"]}
                for r in data_service().history()]

    @app.callback(
        Output("ver-msg", "children"),
        Output("ver-changed", "data"),
        Input("ver-rollback", "submit_n_clicks"),
        State("ver-pick", "value"),
        State("ver-changed", "data"),
        prevent_initial_call=True,
    )
    def rollback(n, number, changed):
        """Make this version live -> switch everyone to it (DataService re-checks the rollback permission)."""
        if not n:
            return no_update, no_update
        if number is None or not str(number).isdigit():  # the picker sends a version number; anything else came from elsewhere
            return callout("Please pick a version from the list first.", tone="warn"), no_update
        try:
            data_service().rollback(int(number), current_user())
        except (RequestError, VersionError) as exc:
            return callout(str(exc), tone="warn"), no_update
        return callout(f"Version {number} is now live. Everyone will see it the next time their page refreshes.", tone="good"), bump(changed)
