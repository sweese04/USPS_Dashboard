"""Data versions: every published version of the data, what changed in it, and (root) rolling back."""
from __future__ import annotations

from dash import Dash, Input, Output, State, dcc, html, no_update

from dashboard.auth import current_user
from dashboard.components import callout, data_table, page_header, panel
from dashboard.state import data_service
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


def layout(**_kwargs) -> html.Div:
    """Version history, plus the roll-back panel for root."""
    user = current_user()
    parts = [
        page_header(
            NAME,
            "A complete history of the data. Every time a reviewer approves a change request, a new version of the data is "
            "published, and every earlier version is kept.",
            eyebrow="Data changes",
            intro="Nobody edits the live data directly. Each change is written as a request, checked by a reviewer, and then "
                  "published as a whole new version, which keeps a permanent record of who changed what and when. Because old "
                  "versions are never deleted, any mistake can be undone by switching back to an earlier version.",
        ),
        dcc.Store(id="ver-changed", data=0),
        panel("History", data_table("ver-table", page_size=25),
              subtitle="Every published version, newest first, with who wrote the change, who approved it, and a summary of what changed. "
                       "The version marked live is the one everyone is currently seeing."),
    ]
    if user and user.can("rollback"):
        parts.append(panel(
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
        ))
    return html.Div(parts, className="stack")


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
        if number is None:
            return callout("Please pick a version from the list first.", tone="warn"), no_update
        try:
            data_service().rollback(int(number), current_user())
        except (RequestError, VersionError) as exc:
            return callout(str(exc), tone="warn"), no_update
        return callout(f"Version {number} is now live. Everyone will see it the next time their page refreshes.", tone="good"), (changed or 0) + 1
