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


def uploads_dir() -> Path:
    """Where uploaded spreadsheets are kept (a copy of each, so a request's source can be checked later)."""
    return current_app.extensions["cx_uploads"]
