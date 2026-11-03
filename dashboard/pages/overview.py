"""Overview: what has been extracted (KPIs, a stone column chart of values per year, and the reports table)."""
from __future__ import annotations

import base64
from functools import lru_cache

import polars as pl
from dash import Dash, Output, html

from dashboard import crystal_chart
from dashboard.components import data_table, kpi_card, page_header, panel, table_columns
from dashboard.state import STATE_INPUTS
from models.repository import AnalyticsRepository, HdsFilters

# Stone, darkening: pale travertine for a year printed once, dark granite for one reprinted in many editions.
EDITION_SCALE = ((0.0, "#cfc1a4"), (0.5, "#9a8f7b"), (1.0, "#4b505b"))
# The 1987 study baseline, reprinted by every early report, towers over the rest; the chart leaves it out
# (display only: the data, KPIs, filters and other pages keep it).
HIDDEN_YEARS = (1987,)

PATH = "/overview"
NAME = "Overview"
ICON = "▦"


def layout(**_kwargs) -> html.Div:
    """KPI tiles, the values-by-year chart, the reports table and how the numbers are counted."""
    return html.Div(
        [
            page_header(NAME, "What has been extracted from the Household Diary Study reports."),
            html.Div(
                [
                    kpi_card("kpi-reports", "Reports", "Report editions loaded", icon="▤", accent=0),
                    kpi_card("kpi-tables", "Tables", "Extracted from the PDFs", icon="▦", accent=1),
                    kpi_card("kpi-values", "Values", "Numeric table cells", icon="∑", accent=2),
                    kpi_card("kpi-years", "Years covered", "Years the values describe", icon="◷", accent=3),
                ],
                className="kpi-grid",
            ),
            panel(
                "Values by data year",
                # A static picture of the data (SVG, drawn per filter state): no hover or 3D scene needed.
                html.Div(html.Img(id="overview-years-chart", className="years-image"), className="years-scroll"),
                subtitle="Each column is a year; its height is how many values describe it, its stone how many report editions printed it.",
                class_name="chart-stage",
            ),
            panel("Reports", data_table("overview-reports-table"), class_name="plane-tilt"),
            panel(
                "How these numbers are counted",
                html.Ul(
                    [
                        html.Li("Reports: report editions loaded that match the Report editions filter."),
                        html.Li("Tables: tables extracted from those reports (the Data years filter doesn't apply)."),
                        html.Li("Values: numeric table cells whose year falls in the Data years range. Text cells such as labels and "
                                "footnotes aren't counted, which is why the top bar's total of all cells is higher."),
                        html.Li("Years covered: the earliest and latest year those values describe."),
                        html.Li("Chart: one column per year. Its height is how many numeric values describe that year; the darkness of its stone "
                                "is how many report editions printed them. The 1987 baseline is left out of the chart only, because "
                                "every early report reprinted it and it dwarfs the rest."),
                        html.Li("Reports table: Table cells counts every extracted cell (text included); Issues to review counts what "
                                "the extraction flagged, leaving out routine notes (continued tables and uncaptioned grids)."),
                    ],
                    className="guide-list",
                ),
            ),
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
            reports.to_dicts(),
            table_columns(reports),
        )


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
        return crystal_chart.empty("No data for the current filters"), "No data for the current filters."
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
