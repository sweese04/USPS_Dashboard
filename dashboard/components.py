"""Reusable layout primitives. Styling lives in assets/styles.css, not inline."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from dash import dash_table, dcc, html

from dashboard.theme import CHART_TYPES, FONT, INK, INK_MUTED, INK_SECONDARY, SERIES

# KPI accent colors, in palette order, so the tiles echo the chart colors.
KPI_ACCENTS = SERIES[:4]
# Rows per page for tables that can run to hundreds of rows; smaller tables stay on one page.
LARGE_TABLE_PAGE = 100


# Cinzel (engraved Roman capitals) for titles and plaques, Libre Franklin (Franklin Gothic, American
# public signage) for everything read; the stylesheets fall back to system fonts if these can't load.
# Self-hosted (scripts/fetch_fonts.py), so browsers never contact Google Fonts. Dash loads every stylesheet under
# assets/ by itself; the sign-in and privacy pages (plain HTML, outside Dash) link this one.
FONT_CSS = "/assets/fonts/fonts.css"
BRAND_DIR = Path(__file__).resolve().parent / "assets" / "brand"
OFFICIAL_LOGOS = ("usps-logo.svg", "usps-logo.png", "usps-logo.webp")


def brand_logo_src() -> tuple[str, str]:
    """(src, alt): the official USPS logo if its file is in assets/brand/, else the dashboard's own postal seal."""
    official = next((name for name in OFFICIAL_LOGOS if (BRAND_DIR / name).exists()), None)
    if official:
        return f"/assets/brand/{official}", "United States Postal Service"
    return "/assets/brand/emblem.svg", "Household Diary Study seal"


def brand_logo(class_name: str = "brand-logo") -> html.Img:
    """The logo as an <img> (see `brand_logo_src` for which file)."""
    src, alt = brand_logo_src()
    return html.Img(src=src, className=class_name, alt=alt)


def page_header(title: str, subtitle: str, eyebrow: str = "Household Diary Study", intro: Any = None) -> html.Div:
    """Eyebrow, title and subtitle at the top of a page, plus optional `intro` paragraphs (a string or a list of strings).

    The subtitle says what the page is in a sentence or two; `intro` explains how to use it and why it works the way it does.
    """
    paragraphs = [intro] if isinstance(intro, str) else list(intro or [])
    return html.Div(
        [
            html.Div(eyebrow, className="page-eyebrow"),
            html.H1(title, className="page-title"),
            html.P(subtitle, className="page-subtitle"),
            *[html.P(text, className="page-intro") for text in paragraphs],
        ],
        className="page-header",
    )


# --- Sub-pages: the tab bar under a page's header ------------------------------------------------------------------
#
# Every tab's content is in the layout from the start and only hidden, so component ids, callbacks and what a person has
# picked all survive switching tabs. One clientside callback in the shell (layout.register_shell_callbacks, JS in
# assets/subpages.js) switches the tabs of every page by their pattern-matching ids, and keeps the tab in the URL
# (?tab=<key>), so a refresh, the back button or a shared link lands on the same tab. Pages read it from their layout's
# `tab` keyword. Tabs a role can't use are simply left out of the list (their callbacks are still checked on the server).

SUBPAGE_TAB, SUBPAGE_PANEL, SUBPAGE_GOTO = "cx-tab", "cx-panel", "cx-goto"


@dataclass(frozen=True)
class Subpage:
    """One tab: its URL key, label, content, and optionally the id of a badge (a count a callback fills in)."""
    key: str
    label: str
    content: Any
    badge: Optional[str] = None


def subpage_tab_id(group: str, key: str) -> dict:
    """The pattern-matching id of a tab button (a server callback can switch tabs by setting its n_clicks)."""
    return {"type": SUBPAGE_TAB, "group": group, "tab": key}


def bump_clicks(clicks: Any) -> int:
    """One more than a tab's n_clicks (from the browser, so anything that isn't a whole number counts as 0): a server callback
    returns this as the tab's n_clicks to switch to it."""
    return (clicks if isinstance(clicks, int) and not isinstance(clicks, bool) and clicks >= 0 else 0) + 1


def _tab_class(index: int, current: int) -> str:
    """The same classes the clientside switcher sets: active, and done (steps before the current one)."""
    return "cx-tab" + (" is-active" if index == current else " is-done" if index < current else "")


def subpages(group: str, pages: list[Optional[Subpage]], active: Optional[str] = None, *, steps: bool = False,
             label: str = "Sections of this page") -> html.Div:
    """A tab bar and its panels. `active` comes from the URL's ?tab= (untrusted: an unknown key opens the first tab).

    `None` entries are skipped, so a page can write `Subpage(...) if user.can("rollback") else None`. `steps=True` numbers
    the tabs for a workflow (Add data, Graph builder); pair it with `step_nav` buttons at the end of each step.
    """
    pages = [p for p in pages if p is not None]
    keys = [p.key for p in pages]
    current = keys.index(active) if active in keys else 0
    tabs = []
    for i, page in enumerate(pages):
        children = [html.Span(str(i + 1), className="cx-step-num", **{"aria-hidden": "true"})] if steps else []
        children.append(html.Span(page.label, className="cx-tab-label"))
        if page.badge:
            children.append(html.Span(id=page.badge, className="cx-tab-badge"))
        tabs.append(html.Button(children, id=subpage_tab_id(group, page.key), n_clicks=0, type="button", role="tab",
                                className=_tab_class(i, current), **{"aria-selected": "true" if i == current else "false",
                                                                    "data-tab": page.key}))
    bar = html.Div(tabs, className="cx-tabs" + (" cx-steps" if steps else ""), role="tablist", **{"aria-label": label})
    panels = [html.Div(page.content, id={"type": SUBPAGE_PANEL, "group": group, "tab": page.key}, hidden=i != current,
                       role="tabpanel", className="cx-panel stack") for i, page in enumerate(pages)]
    return html.Div([bar, *panels], className="cx-subpages", **{"data-group": group})


def step_nav(group: str, here: str, back: Optional[str] = None, next_: Optional[str] = None, next_label: str = "Next") -> html.Div:
    """Back / Next buttons at the bottom of a step (they switch tabs through the same clientside callback)."""
    buttons = []
    if back:
        buttons.append(html.Button("‹ Back", id={"type": SUBPAGE_GOTO, "group": group, "tab": back, "from": here}, n_clicks=0,
                                   type="button", className="btn btn-ghost"))
    if next_:
        buttons.append(html.Button(f"{next_label} ›", id={"type": SUBPAGE_GOTO, "group": group, "tab": next_, "from": here}, n_clicks=0,
                                   type="button", className="btn btn-primary step-next"))
    return html.Div(buttons, className="step-nav")


def context_line(line_id: str) -> html.Div:
    """The "Showing: ..." line at the top of a tab that depends on choices made on another tab (a callback fills it)."""
    return html.Div(id=line_id, className="context-line", role="status")


def showing(title: str, *details: Any) -> list:
    """The children of a context line: "Showing <title> · detail · detail" (empty details are skipped)."""
    rest = [str(d) for d in details if d not in (None, "", [])]
    return [html.Span("Showing ", className="context-label"), html.Strong(title)] + ([" · " + " · ".join(rest)] if rest else [])


def short_list(items: Any, limit: int = 4) -> str:
    """Row names for a context line: the last part of each ("Group › Row" -> "Row"), the first few, then "and N more"."""
    names = [str(i).split(" › ")[-1] for i in (items if isinstance(items, list) else [items] if items else [])]
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def about_card(title: str, paragraphs: Any, *, subtitle: Optional[str] = None) -> html.Section:
    """A card of explanation for an About tab: `paragraphs` is a string, a list of strings, or ready-made components."""
    items = [paragraphs] if isinstance(paragraphs, str) else list(paragraphs or [])
    body = [html.P(t, className="guide-text") if isinstance(t, str) else t for t in items]
    return panel(title, html.Div(body, className="guide"), subtitle=subtitle, class_name="about-card")


# How the shared controls are used, said the same way on every About tab that has them (how_it_works steps).
PICK_ONE = ("Click the button to open the picker: categories down the left, choices as cards on the right, and a search box at the top "
            "(type any part of a name or number). Click a card and press Confirm selection, or double-click it. Esc closes the picker "
            "without changing anything.")
PICK_MANY = ("This picker takes several choices: click cards to tick or untick them (Select shown ticks everything the search is "
             "showing, Clear unticks them), then press Confirm selection, or Ctrl+Enter.")
CTRL_K = "Ctrl+K (⌘K on a Mac) opens the page's main picker from anywhere on the page."
CHART_TYPE = ("The Line / Bar / Dots / Area / Step switch above the chart changes only how the values are drawn, never the values. "
              "Your choice is kept while the browser tab is open.")
CHART_HOVER = ("Hover over a point to see its exact value. Drag across the chart to zoom into part of it, and double-click to zoom back "
               "out. Where there's a legend, click a name in it to hide or show that line. The camera icon in the chart's corner saves "
               "a picture of it.")
SAVE_CHART = ("Save to My files keeps a copy of the chart exactly as it is now, so you can open it again in a later session (My files, "
              "where it's listed as a Chart). A message under the button confirms it was saved.")
SORT_TABLE = "Click a column heading to sort the table by it; click again to reverse the order. Long tables are split into pages, with page buttons underneath."
OPEN_PAGE = ("Links such as “Open at page 12” open the report the numbers came from in the dashboard's PDF viewer, at that page, in the "
             "same tab. Use ‹ Back to return, and ⛶ Full screen to read it on the whole screen. Download PDF saves the whole report.")


def how_it_works(steps: list[tuple[str, Any]], *, page: str, lead: Optional[str] = None) -> html.Section:
    """The "How this page works" card at the top of an About tab: numbered, folded sections (click a heading to open it).

    Each step is (heading, text): text is a string, a list of strings (one paragraph each, or a list inside the list for
    bullet points), or ready-made components. Write it about using the page (what you can click, choose or type, and what
    you get back), not about the data; keep it in step with the page's controls (docs/DEVELOPMENT.md §5.8).
    """
    def body(text):
        """One step's text as paragraphs, bullet lists and components."""
        items = [text] if isinstance(text, str) else list(text or [])
        out = []
        for t in items:
            if isinstance(t, str):
                out.append(html.P(t, className="guide-text"))
            elif isinstance(t, (list, tuple)):
                out.append(html.Ul([html.Li(x) for x in t], className="how-list"))
            else:
                out.append(t)
        return out

    sections = [html.Details([html.Summary([html.Span(f"{i}", className="how-num", **{"aria-hidden": "true"}), html.Span(heading)],
                                           className="how-summary"),
                              html.Div(body(text), className="how-body")], className="how-step")
                for i, (heading, text) in enumerate(steps, start=1)]
    intro = [html.P(lead, className="guide-text how-lead")] if lead else []
    return panel(f"How {page} works", html.Div(intro + sections, className="how-steps"),
                 subtitle="Click a step to open it.", class_name="about-card how-card")


def explainer(sections: list[tuple[str, Any]], lead: Optional[str] = None) -> html.Div:
    """Headed paragraphs of explanation ("What it measures", "How to read it", ...) for a panel body.

    Each section is (heading, text), where text is a string or a list of strings (one paragraph each); empty sections are skipped.
    """
    body = [html.P(lead, className="guide-lead")] if lead else []
    for heading, text in sections:
        paragraphs = [text] if isinstance(text, str) else [t for t in (text or []) if t]
        if not paragraphs:
            continue
        body.append(html.H3(heading, className="guide-heading"))
        body += [html.P(t, className="guide-text") for t in paragraphs]
    return html.Div(body, className="guide")


def kpi_card(card_id: str, label: str, hint: str, icon: str = "◆", accent: int = 0) -> html.Div:
    """KPI tile whose value is filled by a callback via `<card_id>-value`."""
    color = KPI_ACCENTS[accent % len(KPI_ACCENTS)]
    return html.Div(
        [
            html.Div(
                [html.Span(icon, className="kpi-icon", **{"aria-hidden": "true"}), html.Span(label, className="kpi-label")],
                className="kpi-head",
            ),
            html.Div("—", id=f"{card_id}-value", className="kpi-value"),
            html.Div(hint, id=f"{card_id}-hint", className="kpi-hint"),
        ],
        className="card kpi-card",
        style={"--accent-color": color},
    )


def panel(title: str, body: Any, *, subtitle: Optional[str] = None, actions: Any = None, class_name: str = "") -> html.Section:
    """Titled card; `actions` (e.g. a chart-type switch) sit at the right of the title."""
    head = [html.H2(title, className="panel-title")]
    if subtitle:
        head.append(html.P(subtitle, className="panel-subtitle"))
    if actions is not None:
        head = [html.Div(head, className="panel-head-text"), html.Div(actions, className="panel-actions")]
    return html.Section([html.Div(head, className="panel-head"), body], className=f"card panel {class_name}".strip())


def chart_type_picker(picker_id: str) -> dcc.RadioItems:
    """Segmented Line / Bar / Dots / Area / Step switch; feed its value to `theme.restyle`."""
    return dcc.RadioItems(
        id=picker_id,
        options=[
            {"label": html.Span([html.Span(icon, className="chart-type-icon", **{"aria-hidden": "true"}), label]), "value": key}
            for key, label, icon in CHART_TYPES
        ],
        value="line",
        inline=True,
        className="chart-types",
        persistence=True,
        persistence_type="session",
    )


def graph(graph_id: str, height: int = 340, config: Optional[dict] = None) -> dcc.Loading:
    """Themed graph; `config` entries override the Plotly config defaults."""
    return dcc.Loading(
        dcc.Graph(
            id=graph_id,
            config={"displaylogo": False, "responsive": True, "modeBarButtonsToRemove": ["lasso2d", "select2d"], **(config or {})},
            style={"height": f"{height}px"},
            className="graph",
        ),
        type="circle",
        color=SERIES[0],
        parent_className="graph-loading",
    )


def data_table(table_id: str, page_size: Optional[int] = None) -> dash_table.DataTable:
    """Dark table that fills its card and wraps long text instead of scrolling sideways.

    By default every row is on one page. Tables that can run to hundreds of rows
    pass `page_size`, so the browser only renders one page at a time (1,045 rows
    took ~270 ms to draw). Native sorting orders the whole table either way.

    Horizontal scrolling only kicks in when the window is too narrow for the
    columns even with wrapping (`overflowX: auto` on the container).

    Links in markdown cells open in the same tab: Dash's DataTable opens them in a
    new one unless told otherwise, and every link here is a dashboard page, the
    viewer (whose Back button returns here) or a download.
    """
    return dash_table.DataTable(
        id=table_id,
        markdown_options={"link_target": "_self", "html": False},
        page_action="native" if page_size else "none",
        **({"page_size": page_size} if page_size else {}),
        sort_action="native",
        style_as_list_view=True,
        fill_width=True,
        style_table={"overflowX": "auto", "width": "100%", "minWidth": "100%"},
        style_header={
            "backgroundColor": "transparent",
            "fontWeight": "700",
            "color": INK_SECONDARY,
            "border": "none",
            "borderBottom": "3px double #9a7a43",  # a ledger's double rule, in bronze
            "fontSize": "13px",
            "fontFamily": FONT,
            "whiteSpace": "normal",
            "height": "auto",
            "padding": "12px 14px",
        },
        style_cell={
            "padding": "12px 14px",
            "textAlign": "left",
            "fontFamily": FONT,
            "fontSize": "14px",
            "color": INK,
            "backgroundColor": "transparent",
            "border": "none",
            "borderBottom": "1px solid #e4e0d7",
            "fontVariantNumeric": "tabular-nums",
            "whiteSpace": "normal",
            "height": "auto",
            "minWidth": "72px",
            "maxWidth": "420px",
            "overflow": "hidden",
            "textOverflow": "ellipsis",
        },
        style_data_conditional=[{"if": {"row_index": "odd"}, "backgroundColor": "rgba(176, 138, 62, 0.045)"}],
        style_cell_conditional=[{"if": {"column_type": "numeric"}, "textAlign": "right"}],
        css=[
            {"selector": ".dash-spreadsheet-menu", "rule": "display: none;"},
            {"selector": ".previous-next-container", "rule": f"color: {INK_MUTED};"},
        ],
    )


# Plain-English headers for repository column names; anything else is title-cased.
COLUMN_LABELS = {
    "data_year": "Year",
    "fiscal_year": "Report year",
    "report_id": "Report edition",
    "report": "Report",
    "series": "Row",
    "value": "Value",
    "unit": "Unit",
    "pages": "Pages",
    "cells": "Table cells",
    "issues": "Issues to review",
    "source_file": "Source PDF",
    "first_year": "First year",
    "last_year": "Last year",
    "kind": "Issue type",
    "reports": "Reports",
    "table": "Table",
}
# Integer columns shown without thousands separators (2019, not 2,019).
PLAIN_INTEGER_COLUMNS = {"data_year", "fiscal_year", "first_year", "last_year", "latest_year", "forecast_year", "page", "pages", "year"}


def table_columns(df, labels: Optional[dict[str, str]] = None, hidden: tuple[str, ...] = ()) -> list[dict]:
    """DataTable column specs for a Polars frame: friendly headers (COLUMN_LABELS), numeric formatting, `hidden` left out."""
    from dash.dash_table.Format import Format, Group

    names = {**COLUMN_LABELS, **(labels or {})}
    cols = []
    for name, dtype in zip(df.columns, df.dtypes):
        if name in hidden:
            continue
        col = {"name": names.get(name, name.replace("_", " ").capitalize()), "id": name}
        if dtype.is_numeric():
            col["type"] = "numeric"
            col["format"] = Format() if name in PLAIN_INTEGER_COLUMNS else Format(group=Group.yes)
        cols.append(col)
    return cols


def callout(text: str, tone: str = "info") -> html.Div:
    """A tinted message box; `tone` is info, good or warn (styles.css .callout-*)."""
    return html.Div(text, className=f"callout callout-{tone}")
