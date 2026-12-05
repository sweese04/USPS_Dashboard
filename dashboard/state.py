"""Application state contract.

Client-side state lives in two `dcc.Store`s in the app shell so it survives
page navigation:

- FILTER_STORE: the global filters (report editions, data-year range). Pages read
  it and turn it into `HdsFilters`. The sidebar filter controls were removed, so the
  shell sets it to {} (every report, every year) and nothing changes it; it is kept
  so the filtering plumbing still works if filters are ever added back on a page.
- REFRESH_STORE: a counter bumped by "Refresh data" (or the "new data
  published" banner). Every page callback listening to it recomputes.
- VERSION_STORE: the data version this browser last loaded, so the shell can
  tell when a newer one has been published.

Server-side state (the DuckDB connection and query cache, the version and
request stores) lives on objects the app factory creates once and keeps in the
Flask app's `extensions` - never in module globals that callbacks mutate. The
helpers below fetch them inside a callback or layout.
"""
from __future__ import annotations

from pathlib import Path

from dash import Input
from flask import current_app


# --- values from the browser -------------------------------------------------------------------------------------------
# Every callback input is untrusted: a hand-made request can put any JSON in any of them. These turn one into the type the
# widget sends, or a harmless default, so odd input gets a calm answer instead of a crash (scripts/callback_fuzz.py).

def bump(counter) -> int:
    """A change counter (a dcc.Store) plus one; anything but a whole number counts as 0."""
    return (counter if type(counter) is int and 0 <= counter < 2**53 else 0) + 1


def as_text(value, limit: int = 100_000) -> str:
    """A text box's value: the string (at most `limit` characters), or "" for anything else."""
    return value[:limit] if isinstance(value, str) else ""


def as_int(value):
    """An id or number as an int (a whole number, or digits in a string), or None for anything else (bools and floats too)."""
    if type(value) is int:
        return value if abs(value) < 2**53 else None
    if isinstance(value, str) and value.strip().isdigit() and len(value.strip()) < 16:
        return int(value)
    return None


def as_strings(value, limit: int = 1000) -> list[str]:
    """A multi-select's value: its strings (a lone string becomes a list of one), at most `limit`; other items are dropped."""
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)][:limit] if isinstance(value, list) else []


def picked_row(cell, rows) -> dict:
    """The table row a DataTable's active cell points at ({} when nothing valid is selected): the cell and the rows both come
    from the browser, so the row index has to be a whole number inside the rows, and the row a dict."""
    if not isinstance(cell, dict) or not isinstance(rows, list) or type(cell.get("row")) is not int or not 0 <= cell["row"] < len(rows):
        return {}
    return rows[cell["row"]] if isinstance(rows[cell["row"]], dict) else {}


def as_dict(value) -> dict:
    """A store that should hold a dict: the dict, or {}."""
    return value if isinstance(value, dict) else {}

FILTER_STORE = "filter-state"
REFRESH_STORE = "refresh-token"
VERSION_STORE = "data-version"

# Every data-bound page callback should depend on both.
STATE_INPUTS = [Input(FILTER_STORE, "data"), Input(REFRESH_STORE, "data")]


def data_service():
    """The app's `models.publishing.DataService`."""
    return current_app.extensions["cx_data"]


def current_repo():
    """The app's `AnalyticsRepository` (for layouts, which aren't handed one)."""
    return current_app.extensions["cx_repo"]


def library():
    """The app's `models.library.LibraryStore` (each user's My files)."""
    return current_app.extensions["cx_library"]


def layouts():
    """The app's `models.dashboard_layout.LayoutStore` (each person's own Dashboard)."""
    return current_app.extensions["cx_layouts"]


def insights():
    """The app's `models.insights.InsightService` (the Insights tab's scans)."""
    return current_app.extensions["cx_insights"]


def documents():
    """The app's `models.documents.DocumentStore` (the Report Library)."""
    return current_app.extensions["cx_documents"]


def proposals():
    """The app's `dashboard.assistant.ProposalStore`: changes the AI assistant prepared, waiting for their owner's button."""
    return current_app.extensions["cx_proposals"]


def turn_log():
    """The app's `ai.guard.TurnLog`: each AI chat's last turn, kept on the server for confirming ("yes, go ahead")."""
    return current_app.extensions["cx_turns"]


def uploads_dir() -> Path:
    """Where uploaded spreadsheets are kept (a copy of each, so a request's source can be checked later)."""
    return current_app.extensions["cx_uploads"]
