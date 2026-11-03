"""Shared pieces for saving work to My files (models/library.py) from other pages.

`save_button(prefix)` is a "Save to My files" button with a message line under it;
`register_save_chart(...)` wires one to a dcc.Graph so its current figure (with the
user's chart type and zoom) is stored as a chart they can reopen from My files.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Optional

from dash import Input, Output, State, dcc, html, no_update

from dashboard.auth import current_user
from dashboard.components import callout
from dashboard.state import library
from models.library import LibraryError

FILES_PATH = "/files"


def save_button(prefix: str, label: str = "Save to My files") -> html.Div:
    """Button `<prefix>-save-file` and the message area `<prefix>-save-file-msg`."""
    return html.Div(
        [html.Button(["🗀 ", label], id=f"{prefix}-save-file", className="btn btn-ghost btn-small", n_clicks=0,
                     title="Keep a copy of this in your My files, so you can come back to it in a later session"),
         html.Div(id=f"{prefix}-save-file-msg", className="save-file-msg")],
        className="save-file",
    )


def saved_message(item, updated: bool = False) -> html.Div:
    """"Saved <name> to My files" (or "Updated ... in My files"), with a link there."""
    done = f"Updated “{item.name}” in My files" if updated else f"Saved “{item.name}” to My files"
    return html.Div([callout(f"{done}. You can open, rename, move or download it there at any time.", tone="good"),
                     dcc.Link("Open My files →", href=FILES_PATH, className="text-link")], className="stack-sm")


def clean_figure(figure: Any) -> Optional[dict]:
    """The figure as {"data": [...], "layout": {...}} if it has that shape, else None (it comes from the browser)."""
    if not isinstance(figure, dict) or not isinstance(figure.get("data"), list) or not isinstance(figure.get("layout", {}), dict):
        return None
    if not figure["data"]:
        return None
    return {"data": figure["data"], "layout": figure.get("layout", {})}


def register_save_chart(app, prefix: str, graph_id: str, states: list[State], name_for: Callable[..., str], page: str) -> None:
    """On `<prefix>-save-file` click, store `graph_id`'s figure as a chart named `name_for(*state values)`."""

    @app.callback(
        Output(f"{prefix}-save-file-msg", "children"),
        Input(f"{prefix}-save-file", "n_clicks"),
        State(graph_id, "figure"),
        *states,
        prevent_initial_call=True,
    )
    def save_chart(n, figure, *values):
        """Save to My files -> store the chart as it's drawn now."""
        if not n:
            return no_update
        fig = clean_figure(figure)
        if fig is None:
            return callout("There's no chart to save yet. Make your choices above so a chart is drawn, then try again.", tone="warn")
        try:
            name = f"{name_for(*values) or 'Chart'} · {datetime.now():%Y-%m-%d}"
        except Exception:  # a name is a nicety; never block the save on it
            name = f"Chart · {datetime.now():%Y-%m-%d}"
        try:
            item = library().save_json(current_user(), "chart", name, fig, meta={"page": page})
        except LibraryError as exc:
            return callout(str(exc), tone="warn")
        return saved_message(item)
