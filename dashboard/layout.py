"""App shell: sidebar navigation, global filters, top bar and page container."""
from __future__ import annotations

from datetime import datetime

import dash
from dash import ALL, Dash, Input, Output, State, dcc, html

from dashboard import auth
from dashboard.components import brand_logo
from dashboard.config import Settings
from dashboard.pages import PAGES, SECTIONS, in_nav, page_for, required_permission, section
from dashboard.state import FILTER_STORE, REFRESH_STORE, VERSION_STORE, data_service
from models.repository import AnalyticsRepository


def build_shell(settings: Settings, repo: AnalyticsRepository) -> html.Div:
    """The page frame every page sits in: sidebar (nav + filters), top bar, version banner and the page container."""
    options = repo.get_filter_options()
    version = data_service().version
    return html.Div(
        [
            dcc.Location(id="url"),
            dcc.Store(id=FILTER_STORE, storage_type="session"),
            dcc.Store(id=REFRESH_STORE, data=0),
            dcc.Store(id=VERSION_STORE, data=version),
            dcc.Interval(id="version-poll", interval=30_000),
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
                                        title="Made-up data for testing the dashboard; these are not real Household Diary Study figures" if settings.use_mock_db
                                        else "Real figures from the Household Diary Study reports",
                                    ),
                                    html.Span(f"{options['value_count']:,} values", className="topbar-meta"),
                                    dcc.Link(f"Data v{version}", id="version-chip", href="/versions", className="topbar-meta version-chip",
                                             title="The version of the data everyone is seeing now. Select it to see the full version history."),
                                    html.Span(id="last-refreshed", className="topbar-meta"),
                                    _account_menu(),
                                ],
                                className="topbar-right",
                            ),
                        ],
                        className="topbar",
                    ),
                    html.Div(
                        [
                            html.Span(id="version-banner-text"),
                            html.Button("Refresh now", id="version-refresh", className="btn btn-primary", n_clicks=0),
                        ],
                        id="version-banner",
                        className="version-banner",
                        hidden=True,
                        role="status",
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
        links = [
            dcc.Link(
                [html.Span(page.ICON, className="nav-icon", **{"aria-hidden": "true"}), html.Span(page.NAME)],
                href=page.PATH,
                id={"type": "nav-link", "index": page.PATH},
                className="nav-link",
            )
            for page in PAGES
            if in_nav(page) and section(page) == name and auth.can(required_permission(page))
        ]
        if links:  # a section the account can't open anything in isn't shown at all
            nav += [html.Div(name, className="nav-section"), *links]
    actions = [
        html.Button("Reset", id="filter-reset", className="btn btn-ghost", n_clicks=0, title="Go back to every report and the full range of years"),
        html.Button("Refresh data", id="refresh-btn", className="btn btn-primary", n_clicks=0,
                    title="Reload every page's numbers from the newest published version of the data"),
    ]
    return html.Aside(
        [
            html.Div(
                [
                    brand_logo("brand-mark"),
                    html.Div([settings.app_name, html.Span("Household Diary Study archive", className="brand-tag")], className="brand-name"),
                ],
                className="brand",
            ),
            html.Nav(nav, className="nav"),
            html.Details(
                [
                    html.Summary("Filters", className="filters-summary"),
                    html.Div(
                        [
                            html.P("These filters apply to every page.", className="filters-hint"),
                            html.Label("Report editions", className="field-label"),
                            dcc.Dropdown(
                                id="filter-reports",
                                options=options["reports"],
                                multi=True,
                                placeholder="Every report edition",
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
                            html.Div(actions, className="filter-actions"),
                        ],
                        className="filters-body",
                    ),
                ],
                open=True,
                className="filters",
            ),
            html.Div("Mock data" if settings.use_mock_db else "United States Postal Service", className="sidebar-foot"),
        ],
        className="sidebar",
    )


def _account_menu() -> html.Details:
    user = auth.current_user()
    if user is None:
        return html.Details()
    return html.Details(
        [
            html.Summary(
                [
                    html.Span(user.name[:1].upper(), className="account-avatar", **{"aria-hidden": "true"}),
                    html.Span([html.Span(user.name, className="account-name"), html.Span(user.role_label, className=f"account-role role-{user.role}")], className="account-who"),
                ],
                className="account-summary",
                title=f"Signed in as {user.username}",
            ),
            html.Div(
                [
                    dcc.Link("My files", href="/files", className="account-item"),
                    dcc.Link("My account", href="/account", className="account-item"),
                    # A full page load, not a Dash link: /logout is a Flask route.
                    html.A("Sign out", href="/logout", className="account-item account-signout"),
                ],
                className="account-pop",
            ),
        ],
        className="account-menu",
    )


def register_shell_callbacks(app: Dash, data, repo: AnalyticsRepository) -> None:
    """Callbacks for the shell itself: nav highlighting, filters, Refresh data and the new-version banner."""
    @app.callback(
        Output({"type": "nav-link", "index": ALL}, "className"),
        Output("topbar-title", "children"),
        Input("url", "pathname"),
        State({"type": "nav-link", "index": ALL}, "id"),
    )
    def highlight_nav(pathname, link_ids):
        """URL change -> highlight the current page's sidebar link and set the top-bar title."""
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
        """Sidebar filter controls -> the shared filter-state store every page reads."""
        year_min, year_max = years or (None, None)
        return {"reports": reports or [], "year_min": year_min, "year_max": year_max}

    @app.callback(
        Output("filter-reports", "value"),
        Output("filter-years", "value"),
        Input("filter-reset", "n_clicks"),
        prevent_initial_call=True,
    )
    def reset_filters(_n):
        """Reset button -> all reports and the full year range."""
        return [], list(_year_bounds(repo.get_filter_options()))

    @app.callback(
        Output(REFRESH_STORE, "data"),
        Output("last-refreshed", "children"),
        Output(VERSION_STORE, "data"),
        Output("version-chip", "children"),
        Input("refresh-btn", "n_clicks"),
        Input("version-refresh", "n_clicks"),
        State(REFRESH_STORE, "data"),
    )
    def refresh(_n, _banner_n, token):
        """Like a pull: every page recomputes against the newest published version."""
        data.sync(force=True)
        version = data.version
        return (token or 0) + 1, f"Updated {datetime.now():%H:%M:%S}", version, f"Data v{version}"

    @app.callback(
        Output("version-banner", "hidden"),
        Output("version-banner-text", "children"),
        Input("version-poll", "n_intervals"),
        Input(VERSION_STORE, "data"),
    )
    def check_version(_n, seen):
        """Every 30 s: show the banner when a newer data version was published (or rolled back) elsewhere."""
        data.sync()
        version = data.version
        if seen is None or version == seen:
            return True, ""
        return False, f"A new version of the data has been published (version {version}). Select Refresh now to see the latest numbers."
