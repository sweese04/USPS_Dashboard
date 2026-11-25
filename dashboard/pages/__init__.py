"""Page modules, in navigation order.

Each module exposes PATH, NAME, ICON, `layout(**kwargs)` and
`register_callbacks(app, repo)`, and optionally `warm(repo, filters)`, which the
factory runs at startup to fill the query cache for the page's default view.
Optional too: SECTION (the sidebar group, default "Analyst workspace"), NAV = False
to leave a page out of the sidebar, PATH_TEMPLATE for pages with a variable in their
URL, PARENT (the sidebar entry to highlight while the page is open), and PERMISSION,
what an account needs to open the page and run its callbacks (default "workspace";
see PERMISSIONS in auth/users.py). Pages are registered explicitly by the
app factory rather than auto-discovered, so import order and dependencies
stay obvious.

`welcome` (the glass-map lobby that used to sit at `/`) is kept in the package but left out of PAGES:
sign-in and `/` now open Topics directly (`dashboard.auth.HOME`).
"""
from dashboard.pages import (
    account, add_data, assistant, audit, builder, compare, files, insights, overview, quality, report_library, reports, requests, tables,
    topic_detail, topics, users, versions, viewer,
)

PAGES = (
    topics, topic_detail, reports, report_library, files, assistant, overview, tables, compare, insights, quality,
    requests, builder, add_data, versions, users, audit, account, viewer,
)
SECTIONS = ("Explore", "AI", "Analyst workspace", "Data changes", "Administration")


def section(page) -> str:
    """The sidebar group the page sits in."""
    return getattr(page, "SECTION", "Analyst workspace")


def required_permission(page) -> str:
    """What an account needs to open the page and run its callbacks."""
    return getattr(page, "PERMISSION", "workspace")


def in_nav(page) -> bool:
    """Whether the page has a sidebar link (some are reached from elsewhere, e.g. My account, topic pages)."""
    return getattr(page, "NAV", True)


def page_for(pathname: str):
    """The page a URL belongs to: an exact PATH, else the page whose PATH_TEMPLATE prefix matches."""
    for page in PAGES:
        if page.PATH == pathname:
            return page
    for page in PAGES:
        template = getattr(page, "PATH_TEMPLATE", None)
        if template and pathname and pathname.startswith(template.split("<", 1)[0]):
            return page
    return None
