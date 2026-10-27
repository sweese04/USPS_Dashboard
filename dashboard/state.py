"""Application state contract.

Client-side state lives in two `dcc.Store`s in the app shell so it survives
page navigation:

- FILTER_STORE: the global filters (report editions, data-year range), derived
  from the sidebar controls. Pages read it and turn it into `HdsFilters`.
- REFRESH_STORE: a counter bumped by "Refresh data". The server clears its
  query cache, and every page callback listening to it recomputes.

Server-side state (the DuckDB connection and query cache) lives on the
`DuckDBManager` created once in the app factory - never in module globals
that callbacks mutate.
"""
from __future__ import annotations

from dash import Input

FILTER_STORE = "filter-state"
REFRESH_STORE = "refresh-token"

# Every data-bound page callback should depend on both.
STATE_INPUTS = [Input(FILTER_STORE, "data"), Input(REFRESH_STORE, "data")]
