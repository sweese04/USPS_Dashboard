"""Reusable layout primitives. Styling lives in assets/styles.css, not inline."""
from __future__ import annotations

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
    """
    return dash_table.DataTable(
        id=table_id,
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
