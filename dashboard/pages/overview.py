"""Overview: what has been extracted (KPIs, a stone column chart of values per year, and the reports table)."""
from __future__ import annotations

import base64
from functools import lru_cache

import polars as pl
from dash import Dash, Input, Output, html

from dashboard import crystal_chart
from dashboard.auth import current_user
from dashboard.components import (
    OPEN_PAGE, SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, kpi_card, page_header, panel, subpages, table_columns,
)
from dashboard.sources_view import markdown_pdf_link, pdf_href, report_files, source_library, viewer_href
from dashboard.state import REFRESH_STORE, STATE_INPUTS
from models.repository import AnalyticsRepository, HdsFilters

# Stone, darkening: pale travertine for a year printed once, dark granite for one reprinted in many editions.
EDITION_SCALE = ((0.0, "#cfc1a4"), (0.5, "#9a8f7b"), (1.0, "#4b505b"))
# The 1987 study baseline, reprinted by every early report, towers over the rest; the chart leaves it out
# (display only: the data, KPIs, filters and other pages keep it).
HIDDEN_YEARS = (1987,)

PATH = "/overview"
NAME = "Overview"
ICON = "▦"


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Summary (KPI tiles and the values-by-year chart), Reports (every edition), About (how the numbers are counted)."""
    summary = [
        html.Div(
            [
                kpi_card("kpi-reports", "Reports", "Yearly report editions loaded into the dashboard", icon="▤", accent=0),
                kpi_card("kpi-tables", "Tables", "Tables extracted from those reports' PDFs", icon="▦", accent=1),
                kpi_card("kpi-values", "Values", "Individual numbers read from the tables", icon="∑", accent=2),
                kpi_card("kpi-years", "Years covered", "The span of years those numbers describe", icon="◷", accent=3),
            ],
            className="kpi-grid",
        ),
        panel(
            "Values by data year",
            # A static picture of the data (SVG, drawn per filter state): no hover or 3D scene needed.
            html.Div(html.Img(id="overview-years-chart", className="years-image"), className="years-scroll"),
            subtitle="Each column is one year. Its height shows how many values describe that year, and the darkness of its stone "
                     "shows how many report editions printed them. Darker columns are years that have been checked and reprinted many times.",
            class_name="chart-stage",
        ),
    ]
    reports = [
        panel("Reports", _linked(data_table("overview-reports-table")), class_name="plane-tilt",
              subtitle="Every report edition, with how much was extracted from it, how many extraction issues are waiting to be "
                       "reviewed, and its PDF to open or download. Select a column heading to sort by it."),
    ]
    pdfs = [
        panel("Household Diary Study reports", html.Div([html.Div(id="overview-pdf-note"), _linked(data_table("overview-pdfs"))],
                                                         className="stack-sm"),
              subtitle="Every report PDF on this server, newest first: open it in your browser or download it to your computer. "
                       "\"The same file the data was extracted from\" means its fingerprint matches the one recorded when its tables "
                       "were read, so the page numbers shown with every table in the dashboard point to the right pages."),
        panel("Reports built in the dashboard", html.Div([html.Div(id="overview-built-note"), _linked(data_table("overview-built"))],
                                                         className="stack-sm"),
              subtitle="The PDF reports you have built (on the Reports page or by the AI assistant) and kept in My files, newest "
                       "first. Only you can see them. Build a new one on the Reports page; it appears here when it's kept in My files."),
    ]
    info = [
        how_it_works([
            ("The Summary tab", ["Four tiles count what the dashboard holds: report editions, tables, values and the span of years they "
                                 "describe. Under them, Values by data year has one column per year: the taller the column, the more "
                                 "values describe that year; the darker its stone, the more reports printed them. It's a picture, so "
                                 "scroll sideways if it's wider than the screen. The counts are explained under “How these numbers are "
                                 "counted” below."]),
            ("The Reports tab", ["One row per report edition: how many tables, cells and values were read from it, how many extraction "
                                 "issues are waiting for a look, and its PDF (Open shows it in the dashboard's viewer, Download saves "
                                 "it). " + SORT_TABLE]),
            ("The PDF library tab", ["Household Diary Study reports: every report PDF on this server, newest first, with its size and a "
                                     "Status saying whether it's the same file the data was read from (so its page links are right). "
                                     "Open or download each one.",
                                     "Reports built in the dashboard: the PDF reports you built on the Reports page, or that the AI "
                                     "assistant built for you, and kept in My files. Only you see your own list.", OPEN_PAGE]),
            ("Keeping it current", ["Everything on this page updates on its own when a new version of the data is published. Refresh "
                                    "data in the top bar re-reads it straight away."]),
        ], page="the Overview"),
        about_card("About the Overview", [
            "A summary of everything that has been extracted from the Household Diary Study reports: how many reports, tables and "
            "values the dashboard holds, and which years they describe.",
            "This page is about the data itself rather than what it says about the mail. Use it to check how complete the "
            "collection is, to see which years are well covered and which rely on a single report, and to find reports whose "
            "extraction flagged problems that may need a closer look.",
        ]),
        panel(
            "How these numbers are counted",
            html.Ul(
                [
                    html.Li("Reports counts the yearly report editions loaded into the dashboard."),
                    html.Li("Tables counts the tables extracted from those reports. A single table usually covers several years."),
                    html.Li("Values counts the numeric table cells. Text cells, such as row labels and footnotes, aren't counted, "
                            "which is why the total of all cells shown in the top bar is higher."),
                    html.Li("Years covered is the earliest and latest year that those values describe."),
                    html.Li("The chart has one column per year. Its height is how many numeric values describe that year, and the "
                            "darkness of its stone is how many report editions printed them. The 1987 baseline year is left out of "
                            "the chart only, because every early report reprinted it and its column would dwarf all the others; it "
                            "is still counted everywhere else."),
                    html.Li("In the reports table, \"Table cells\" counts every extracted cell, text included. \"Issues to review\" "
                            "counts the problems the extraction flagged, such as numbers it couldn't read cleanly. Routine notes, like "
                            "tables that continue onto the next page or grids without a caption, are left out of that count."),
                ],
                className="guide-list",
            ),
        ),
    ]
    return html.Div(
        [
            page_header(NAME, "Everything extracted from the Household Diary Study reports: reports, tables, values and the years they describe."),
            subpages("overview", [
                Subpage("summary", "Summary", summary),
                Subpage("reports", "Reports", reports),
                Subpage("pdfs", "PDF library", pdfs),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def warm(repo: AnalyticsRepository, filters: HdsFilters) -> None:
    """Run this page's default queries and figure build at startup."""
    repo.get_totals(filters)
    repo.get_report_summary(filters)
    _cached_years_image(repo.get_cells_by_data_year(filters))


def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
    """The one callback that fills the page from the filters."""
    @app.callback(
        Output("kpi-reports-value", "children"),
        Output("kpi-tables-value", "children"),
        Output("kpi-values-value", "children"),
        Output("kpi-years-value", "children"),
        Output("overview-years-chart", "src"),
        Output("overview-years-chart", "alt"),
        Output("overview-reports-table", "data"),
        Output("overview-reports-table", "columns"),
        *STATE_INPUTS,
    )
    def update_overview(filter_state, _refresh):
        """Filters or refresh -> KPIs, the chart (an SVG data URI, memoised on the data) and the reports table."""
        filters = HdsFilters.from_state(filter_state)
        totals = repo.get_totals(filters)
        reports = repo.get_report_summary(filters)
        years = f"{totals['first_year']}–{totals['last_year']}" if totals["first_year"] else "—"
        return (
            f"{totals['reports']:,}",
            f"{totals['tables']:,}",
            f"{totals['numeric_cells']:,}",
            years,
            *_cached_years_image(repo.get_cells_by_data_year(filters)),  # src, alt
            *_with_pdf_links(reports),
        )

    @app.callback(
        Output("overview-pdfs", "data"),
        Output("overview-pdfs", "columns"),
        Output("overview-pdf-note", "children"),
        Output("overview-built", "data"),
        Output("overview-built", "columns"),
        Output("overview-built-note", "children"),
        Input(REFRESH_STORE, "data"),
    )
    def pdf_library(_refresh):
        """Page load or Refresh data -> every report PDF (with its status), and the signed-in user's own built reports."""
        docs = [d for d in source_library().documents(verify=True) if d.category == "annual"]  # user reports live in the Report Library
        rows = [{
            "edition": d.report_id or "—", "year": d.fiscal_year, "title": d.title, "pages": d.page_count, "tables": d.tables or None,
            "size": _size(d.size) if d.available else "—", "status": d.status_label,
            "open": markdown_pdf_link(d.key, None, d.available, "Open"),
            "download": f"[Download]({pdf_href(d.key, download=True)})" if d.available else "",
        } for d in docs]
        columns = [{"name": n, "id": i, **({"presentation": "markdown"} if i in ("open", "download") else {})} for n, i in (
            ("Edition", "edition"), ("Year", "year"), ("Title", "title"), ("Pages", "pages"), ("Tables", "tables"), ("Size", "size"),
            ("Status", "status"), ("Open", "open"), ("Download", "download"))]
        missing = sum(1 for d in docs if not d.available)
        changed = sum(1 for d in docs if d.status == "changed")
        notes = []
        if missing:
            notes.append(callout(f"{missing} report PDF{'s are' if missing != 1 else ' is'} not on this server, so {'they' if missing != 1 else 'it'} "
                                 "can't be opened here. An administrator can put the files in the reports folder (SOURCE_PDF_DIR).", tone="warn"))
        if changed:
            notes.append(callout(f"{changed} PDF{'s differ' if changed != 1 else ' differs'} from the file the data was extracted from "
                                 "(the fingerprints don't match). Page numbers may not line up; an administrator should check the file.", tone="warn"))
        built = [{
            "name": item.name, "built": item.created_at.replace("T", " ")[:16], "size": _size(item.size),
            "open": f"[Open]({viewer_href(file=item.id)})", "download": f"[Download](/files/item/{item.id}/download)",
        } for item in report_files(current_user())]
        built_columns = [{"name": n, "id": i, **({"presentation": "markdown"} if i in ("open", "download") else {})} for n, i in (
            ("Report", "name"), ("Built", "built"), ("Size", "size"), ("Open", "open"), ("Download", "download"))]
        built_note = None if built else callout("You haven't kept any reports yet. Build one on the Reports page (or export a "
                                                "Topics graph) with \"Keep a copy in My files\" ticked, and it appears here to "
                                                "download again at any time.")
        return rows, columns, notes or None, built, built_columns, built_note


def _with_pdf_links(reports) -> tuple[list, list]:
    """The reports table's rows and columns, with each edition's PDF to open or download."""
    available = source_library().available()
    rows = [{**r, "pdf": markdown_pdf_link(r["report"], None, r["report"] in available, "Open"),
             "pdf_download": f"[Download]({pdf_href(r['report'], download=True)})" if r["report"] in available else "Not on this server"}
            for r in reports.to_dicts()]
    columns = table_columns(reports) + [{"name": "PDF", "id": "pdf", "presentation": "markdown"},
                                        {"name": "", "id": "pdf_download", "presentation": "markdown"}]
    return rows, columns


def _size(n: int) -> str:
    """A file size in KB or MB."""
    return f"{n / 2**20:.1f} MB" if n >= 2**20 else f"{max(1, round(n / 1024))} KB"


def _linked(table):
    """A table whose markdown links open in the same tab (downloads still download; the viewer's Back button returns here)."""
    table.markdown_options = {"link_target": "_self", "html": False}
    return table


def _cached_years_image(df) -> tuple[str, str]:
    """(src, alt) for the chart image, memoised on the data."""
    return _years_image_from_rows(tuple(df.columns), tuple(df.iter_rows()))


@lru_cache(maxsize=32)
def _years_image_from_rows(columns: tuple, rows: tuple) -> tuple[str, str]:
    df = pl.DataFrame(list(rows), schema=list(columns), orient="row") if rows else pl.DataFrame()
    svg, alt = _years_svg(df)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii"), alt


def _years_svg(df) -> tuple[str, str]:
    """The stone column chart (`dashboard.crystal_chart`) for this data, plus alt text.

    One column per year with data; height is how many values describe it and
    the stone's darkness how many report editions printed it.
    """
    if not df.is_empty():
        df = df.filter(~pl.col("data_year").is_in(HIDDEN_YEARS))
    if df.is_empty():
        return crystal_chart.empty("No values have been extracted yet"), "No values have been extracted yet."
    years = df["data_year"].to_list()
    values = [int(v) for v in df["values"].to_list()]
    editions = df["editions"].to_list()
    cmax = max(2, max(editions))
    peak = crystal_chart.peak_at(values)
    svg = crystal_chart.render(
        years, values, [_edition_color((e - 1) / (cmax - 1)) for e in editions],
        legend=(
            "Darker stone: printed in more report editions",
            "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in EDITION_SCALE),
            "1 edition", f"{cmax} editions",
        ),
        note=f"values describe {years[peak]}",
    )
    alt = (
        f"Column chart of how many values describe each year, {min(years)}–{max(years)}"
        + (f" ({', '.join(map(str, HIDDEN_YEARS))} left out)" if HIDDEN_YEARS else "")
        + f". The most is {values[peak]:,} values describing {years[peak]}."
    )
    return svg, alt


def _edition_color(t: float) -> str:
    """Point on EDITION_SCALE (0..1) as a hex color."""
    t = min(max(t, 0.0), 1.0)
    for (o1, c1), (o2, c2) in zip(EDITION_SCALE, EDITION_SCALE[1:]):
        if t <= o2:
            f = (t - o1) / (o2 - o1)
            rgb = [round(int(c1[i:i + 2], 16) + (int(c2[i:i + 2], 16) - int(c1[i:i + 2], 16)) * f) for i in (1, 3, 5)]
            return "#" + "".join(f"{v:02x}" for v in rgb)
    return EDITION_SCALE[-1][1]
