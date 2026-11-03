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
        page_header(NAME, "Each approved change request publishes a new version of the data. Every version is kept.", eyebrow="Data changes"),
        dcc.Store(id="ver-changed", data=0),
        panel("History", data_table("ver-table", page_size=25), subtitle="Newest first. The live version is what everyone sees."),
    ]
    if user and user.can("rollback"):
        parts.append(panel(
            "Roll back",
            html.Div(
                [
                    html.P("Switch everyone to an earlier (or later) saved version. Nothing is deleted, so you can switch back.", className="guide-text"),
                    dcc.Dropdown(id="ver-pick", placeholder="Pick a version"),
                    dcc.ConfirmDialogProvider(html.Button("Make this version live", className="btn btn-danger"), id="ver-rollback",
                                              message="Switch everyone to this data version?"),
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
            return callout("Pick a version first.", tone="warn"), no_update
        try:
            data_service().rollback(int(number), current_user())
        except (RequestError, VersionError) as exc:
            return callout(str(exc), tone="warn"), no_update
        return callout(f"Version {number} is live. Everyone sees it after refreshing.", tone="good"), (changed or 0) + 1
