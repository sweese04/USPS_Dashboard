"""App shell: sidebar navigation, global filters, top bar and page container."""
from __future__ import annotations

from datetime import datetime

import dash
from dash import ALL, Dash, Input, Output, State, dcc, html

from dashboard.config import Settings
from dashboard.pages import PAGES, SECTIONS, in_nav, page_for, section
from dashboard.state import FILTER_STORE, REFRESH_STORE
from models.repository import AnalyticsRepository
from utils.db import DuckDBManager


def build_shell(settings: Settings, repo: AnalyticsRepository) -> html.Div:
    options = repo.get_filter_options()
    return html.Div(
        [
            dcc.Location(id="url"),
            dcc.Store(id=FILTER_STORE, storage_type="session"),
            dcc.Store(id=REFRESH_STORE, data=0),
            _sidebar(settings, options),
            html.Main(
                [
                    html.Header(
                        [
                            html.Div(id="topbar-title", className="topbar-title"),
                            html.Div(
                                [
                                    html.Span(
                                        "Mock data" if settings.use_mock_db else "Live data",
                                        className=f"badge badge-{settings.data_mode}",
                                    ),
                                    html.Span(f"{options['value_count']:,} values", className="topbar-meta"),
                                    html.Span(id="last-refreshed", className="topbar-meta"),
                                ],
                                className="topbar-right",
                            ),
                        ],
                        className="topbar",
                    ),
                    html.Div(dash.page_container, className="content"),
                ],
                className="main",
            ),
        ],
        className="shell",
    )


def _year_bounds(options: dict) -> tuple[int, int]:
    lo, hi = options["min_year"], options["max_year"]
    return (int(lo), int(hi)) if lo is not None and hi is not None else (2000, 2025)


def _year_marks(lo: int, hi: int) -> list[int]:
    step = max(1, (hi - lo) // 4)
    marks = list(range(lo, hi + 1, step))
    if hi - marks[-1] < step / 2:
        marks[-1] = hi  # don't crowd the last label
    else:
        marks.append(hi)
    return marks


def _sidebar(settings: Settings, options: dict) -> html.Aside:
    lo, hi = _year_bounds(options)
    nav = []
    for name in SECTIONS:
        nav.append(html.Div(name, className="nav-section"))
        nav += [
            dcc.Link(
                [html.Span(page.ICON, className="nav-icon", **{"aria-hidden": "true"}), html.Span(page.NAME)],
                href=page.PATH,
                id={"type": "nav-link", "index": page.PATH},
                className="nav-link",
            )
            for page in PAGES
            if in_nav(page) and section(page) == name
        ]
    return html.Aside(
        [
            html.Div(
                [
                    html.Div("CX", className="brand-mark"),
                    html.Div([settings.app_name, html.Span("Household Diary Study explorer", className="brand-tag")], className="brand-name"),
                ],
                className="brand",
            ),
            html.Nav(nav, className="nav"),
            html.Details(
                [
                    html.Summary("Filters", className="filters-summary"),
                    html.Div(
                        [
                            html.Label("Report editions", className="field-label"),
                            dcc.Dropdown(
                                id="filter-reports",
                                options=options["reports"],
                                multi=True,
                                placeholder="All reports",
                                persistence=True,
                                persistence_type="session",
                            ),
                            html.Label("Data years", className="field-label"),
                            dcc.RangeSlider(
                                id="filter-years",
                                min=lo,
                                max=hi,
                                step=1,
                                value=[lo, hi],
                                marks={y: str(y) for y in _year_marks(lo, hi)},
                                tooltip={"placement": "bottom", "always_visible": False},
                                allowCross=False,
                                persistence=True,
                                persistence_type="session",
                            ),
                            html.Div(
                                [
                                    html.Button("Reset", id="filter-reset", className="btn btn-ghost", n_clicks=0),
                                    html.Button("Refresh data", id="refresh-btn", className="btn btn-primary", n_clicks=0),
                                ],
                                className="filter-actions",
                            ),
                        ],
                        className="filters-body",
                    ),
                ],
                open=True,
                className="filters",
            ),
            html.Div(f"DuckDB · {'in-memory mock' if settings.use_mock_db else 'local file'}", className="sidebar-foot"),
        ],
        className="sidebar",
    )


def register_shell_callbacks(app: Dash, db: DuckDBManager, repo: AnalyticsRepository) -> None:
    @app.callback(
        Output({"type": "nav-link", "index": ALL}, "className"),
        Output("topbar-title", "children"),
        Input("url", "pathname"),
        State({"type": "nav-link", "index": ALL}, "id"),
    )
    def highlight_nav(pathname, link_ids):
        page = page_for(pathname)
        active = getattr(page, "PARENT", page.PATH) if page else None
        classes = ["nav-link active" if link["index"] == active else "nav-link" for link in link_ids]
        return classes, page.NAME if page else "Not found"

    @app.callback(
        Output(FILTER_STORE, "data"),
        Input("filter-reports", "value"),
        Input("filter-years", "value"),
    )
    def sync_filters(reports, years):
        year_min, year_max = years or (None, None)
        return {"reports": reports or [], "year_min": year_min, "year_max": year_max}

    @app.callback(
        Output("filter-reports", "value"),
        Output("filter-years", "value"),
        Input("filter-reset", "n_clicks"),
        prevent_initial_call=True,
    )
    def reset_filters(_n):
        return [], list(_year_bounds(repo.get_filter_options()))

    @app.callback(
        Output(REFRESH_STORE, "data"),
        Output("last-refreshed", "children"),
        Input("refresh-btn", "n_clicks"),
    )
    def refresh(n_clicks):
        if n_clicks:
            db.cache.clear()
        return n_clicks, f"Updated {datetime.now():%H:%M:%S}"
