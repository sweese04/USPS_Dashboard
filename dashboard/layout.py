"""App shell: sidebar navigation (an icon rail that expands to show the page names), a slim top bar (with Refresh data)
and the page container."""
from __future__ import annotations

from datetime import datetime

import dash
from flask import current_app
from dash import ALL, MATCH, ClientsideFunction, Dash, Input, Output, State, dcc, html

from dashboard import ai_chat, auth
from dashboard.components import SUBPAGE_GOTO, SUBPAGE_PANEL, SUBPAGE_TAB, brand_logo
from dashboard.config import Settings
from dashboard.pages import PAGES, SECTIONS, in_nav, page_for, required_permission, section
from dashboard.state import FILTER_STORE, REFRESH_STORE, VERSION_STORE, bump, data_service
from models.repository import AnalyticsRepository


def build_shell(settings: Settings, repo: AnalyticsRepository) -> html.Div:
    """The page frame every page sits in: sidebar (navigation only), top bar, version banner, the page container and, for
    accounts with AI, the conversation's stores and the pop-up chat (dashboard/ai_chat.py)."""
    options = repo.get_filter_options()
    version = data_service().version
    user = auth.current_user()
    chat = [*ai_chat.stores(), ai_chat.overlay(user)] if ai_chat.mode_for(user) else []
    return html.Div(
        [
            dcc.Location(id="url"),
            *chat,
            # Pages still take the shared filter state, but nothing sets it any more: empty means every report and every year.
            dcc.Store(id=FILTER_STORE, data={}),
            dcc.Store(id=REFRESH_STORE, data=0),
            dcc.Store(id=VERSION_STORE, data=version),
            dcc.Interval(id="version-poll", interval=30_000),
            # Whether the rail shows page names: a display choice for this browser tab only (no personal data).
            dcc.Store(id="nav-open", storage_type="session", data=False),
            _sidebar(settings),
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
                                    # Reviewers: published user reports no reviewer has read yet (filled by `review_alert`).
                                    html.A(id="review-alert", href="/library?tab=review", className="topbar-meta review-alert", hidden=True,
                                           title="Reports published to the Report Library that no reviewer has read yet"),
                                    html.Button("↻ Refresh data", id="refresh-btn", className="btn btn-ghost btn-small topbar-refresh", n_clicks=0,
                                                title="Reload every page's numbers from the newest published version of the data"),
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
        id="shell",
        className="shell",
    )


def _sidebar(settings: Settings) -> html.Aside:
    """The brand and the navigation links the account can open, grouped by section."""
    nav = []
    for name in SECTIONS:
        links = [
            dcc.Link(
                [html.Span(page.ICON, className="nav-icon", **{"aria-hidden": "true"}), html.Span(page.NAME, className="nav-text")],
                href=page.PATH,
                id={"type": "nav-link", "index": page.PATH},
                className="nav-link",
                title=page.NAME,  # the rail shows only the icon: the name appears on hover, and screen readers read the text
            )
            for page in PAGES
            if in_nav(page) and section(page) == name and auth.can(required_permission(page))
        ]
        if links:  # a section the account can't open anything in isn't shown at all
            nav += [html.Div(name, className="nav-section"), *links]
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
            html.Div("Mock data" if settings.use_mock_db else "United States Postal Service", className="sidebar-foot"),
            html.Button([html.Span("»", className="nav-toggle-icon", **{"aria-hidden": "true"}), html.Span("Hide page names", className="nav-text")],
                        id="nav-toggle", type="button", className="nav-toggle", n_clicks=0, title="Show or hide the page names",
                        **{"aria-label": "Show or hide the page names"}),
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
                    # Full page loads (Flask routes, not Dash pages).
                    html.A("Privacy notice", href="/privacy", className="account-item"),
                    # A full page load, not a Dash link: /logout is a Flask route.
                    html.A("Sign out", href="/logout", className="account-item account-signout"),
                ],
                className="account-pop",
            ),
        ],
        className="account-menu",
    )


def register_shell_callbacks(app: Dash, data, repo: AnalyticsRepository) -> None:
    """Callbacks for the shell itself: nav highlighting, Refresh data, the new-version banner, every page's sub-page tabs, and
    the AI chat shared by the assistant page and the pop-up (each of its callbacks checks the account's permission)."""
    ai_chat.register(app)
    # Tab, step Back/Next, or a server callback bumping a tab's n_clicks -> show that tab's panel (components.subpages).
    # Runs in the browser (assets/subpages.js) and only shows or hides panels the page already drew for this account, so
    # it needs no permission of its own: what's in each panel was gated when the page's layout was built.
    # The rail's » button -> show or hide the page names (kept for the browser tab), in the browser (assets/nav.js).
    app.clientside_callback(ClientsideFunction(namespace="shell", function_name="toggleNav"), Output("nav-open", "data"),
                            Input("nav-toggle", "n_clicks"), State("nav-open", "data"), prevent_initial_call=True)
    app.clientside_callback(ClientsideFunction(namespace="shell", function_name="navClass"), Output("shell", "className"),
                            Input("nav-open", "data"))
    app.clientside_callback(
        ClientsideFunction(namespace="cx", function_name="selectSubpage"),
        Output({"type": SUBPAGE_PANEL, "group": MATCH, "tab": ALL}, "hidden"),
        Output({"type": SUBPAGE_TAB, "group": MATCH, "tab": ALL}, "className"),
        Output({"type": SUBPAGE_TAB, "group": MATCH, "tab": ALL}, "aria-selected"),
        Input({"type": SUBPAGE_TAB, "group": MATCH, "tab": ALL}, "n_clicks"),
        Input({"type": SUBPAGE_GOTO, "group": MATCH, "tab": ALL, "from": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )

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
        return bump(token), f"Updated {datetime.now():%H:%M:%S}", version, f"Data v{version}"

    @app.callback(
        Output("review-alert", "children"),
        Output("review-alert", "hidden"),
        Input("version-poll", "n_intervals"),
        Input("url", "pathname"),
    )
    def review_alert(_n, _path):
        """Every 30 s and on each page -> for reviewers only, how many published user reports await a review (the shell's
        callbacks aren't gated by a page's permission, so this checks `review` itself and shows nothing to anyone else)."""
        if not auth.can("review"):
            return None, True
        count = current_app.extensions["cx_documents"].unreviewed_count()
        return (f"★ {count} report{'s' if count != 1 else ''} to review" if count else None), not count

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
