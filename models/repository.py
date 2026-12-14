"""The query layer: every SQL statement the dashboard runs against the HDS data lives here.

Pages and models call `AnalyticsRepository` methods and get Polars DataFrames (or
plain dicts) back; nothing else touches DuckDB directly. Results are memoised by
`utils.db.QueryCache`, keyed on (SQL, params), and the cache is cleared whenever
the app switches to a newly published data version.

Conventions for editing this file:
- Always bind values with `?` parameters, never by formatting them into the SQL.
  The only f-string pieces are fixed fragments (`MEASURE_SQL`, `HdsFilters.where()`
  clauses, the `latest` QUALIFY), none of which contain user input.
- Query `v_hds_values` (values joined to their table, with `data_year`) for
  anything year-based; `hds_values` only for a table's raw cells.
- A row's display key is "Group › Row" (`_row_key`), the same string the SQL
  builds with `CASE WHEN row_group IS NULL ...`; keep the two in step.
- "Newest edition wins": when a year was printed by several reports, take the
  value from the highest fiscal_year (`QUALIFY row_number() ... = 1`).
- Queries that join years across reports (Trends, the Category tracker, Topics,
  title-wide table graphs) read `LINKED` instead of `v_hds_values`: the printed
  values plus the linked-table rows of `models/table_links.py` (older series
  carried into the newest reports' tables, converted to their layout), minus the
  cells whose year those rows repair. Call `self._links()` first. One printed
  table (Trends' As printed tab, its PDF links) always reads the values as printed.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import duckdb
import polars as pl

from utils.db import DuckDBManager

# Name of the measure for a column whose header is only a year (appendix trend tables).
VALUE_MEASURE = "Value"
MEASURE_SQL = f"COALESCE(column_group, '{VALUE_MEASURE}')"
# Category-tracker choice for rows that have no row group.
ALL_ROWS = "All rows"
# The printed values plus the linked-table rows (models/table_links.py), without the cells those rows replace. The two
# relations are registered on every cursor by `AnalyticsRepository._links` (utils/db.py: DuckDBManager.set_relations).
LINKED_ROWS, LINKED_HIDDEN = "hds_linked", "hds_link_hidden"
LINKED = (f"(SELECT * FROM v_hds_values v WHERE NOT EXISTS (SELECT 1 FROM {LINKED_HIDDEN} h WHERE h.table_id = v.table_id "
          f"AND h.row_idx = v.row_idx AND h.col_idx = v.col_idx) UNION ALL BY NAME SELECT * FROM {LINKED_ROWS})")


@dataclass(frozen=True)
class HdsFilters:
    """Global filter state shared by every page (mirrors the `filter-state` store)."""

    reports: tuple[str, ...] = field(default_factory=tuple)
    year_min: Optional[int] = None
    year_max: Optional[int] = None

    @classmethod
    def from_state(cls, state: Optional[dict]) -> "HdsFilters":
        """Filters from the `filter-state` store (dashboard/state.py). The store lives in the browser, so bad values become "no filter"."""
        state = state if isinstance(state, dict) else {}
        reports = state.get("reports") or ()
        return cls(
            reports=tuple(str(r) for r in reports) if isinstance(reports, (list, tuple)) else (),
            year_min=_int(state.get("year_min")),
            year_max=_int(state.get("year_max")),
        )

    def where(self, *, years: bool = True) -> tuple[str, list[Any]]:
        """SQL predicate over `report_id` and (on value rows) `data_year`."""
        clauses, params = ["TRUE"], []
        if self.reports:
            clauses.append("list_contains(?::VARCHAR[], report_id)")
            params.append(list(self.reports))
        if years and self.year_min is not None:
            clauses.append("data_year >= ?")
            params.append(self.year_min)
        if years and self.year_max is not None:
            clauses.append("data_year <= ?")
            params.append(self.year_max)
        return " AND ".join(clauses), params


NO_FILTERS = HdsFilters()


class AnalyticsRepository:
    """All SQL lives here; pages ask for shaped DataFrames, never touch DuckDB directly."""

    def __init__(self, db: DuckDBManager):
        self.db = db
        self._linked_for: Optional[str] = None  # the database file the registered linked rows were worked out from
        self._link_lock = threading.Lock()
        self.link_build: Any = None             # the last models.table_links.Build (what was linked, and what couldn't be)

    def _links(self) -> None:
        """Work out the linked-table rows for the database being served, once per data version, and register them."""
        if self._linked_for == self.db.database_path and LINKED_ROWS in self.db.relations:
            return
        with self._link_lock:
            path = self.db.database_path
            if self._linked_for == path and LINKED_ROWS in self.db.relations:
                return
            from models import table_links  # imports this module
            build = table_links.build(self)
            self.db.set_relations({LINKED_ROWS: build.rows, LINKED_HIDDEN: build.hidden})
            self.link_build, self._linked_for = build, path

    # -- reference data -------------------------------------------------------

    def get_filter_options(self) -> Dict[str, Any]:
        """Report ids, the data-year range and the value count, for the sidebar and top bar."""
        reports = self.db.query("SELECT report_id, fiscal_year FROM hds_reports ORDER BY fiscal_year, report_id")
        bounds = self.db.query("SELECT MIN(data_year) AS lo, MAX(data_year) AS hi, COUNT(*) AS n FROM v_hds_values")
        return {
            "reports": reports["report_id"].to_list(),
            "min_year": bounds["lo"][0],
            "max_year": bounds["hi"][0],
            "value_count": int(bounds["n"][0]),
        }

    def get_latest_data_year(self) -> Optional[int]:
        """Latest year any loaded table reports, ignoring filters: forecasts start after it."""
        return _int(self.db.scalar("SELECT MAX(data_year) FROM v_hds_values"))

    # -- overview -------------------------------------------------------------

    def get_totals(self, filters: HdsFilters = NO_FILTERS) -> Dict[str, Any]:
        """Headline counts: reports, tables, cells, numeric cells and the year range, under `filters` (the retired Overview
        page showed them; tests/test_smoke.py uses them to check the loaded data)."""
        where, params = filters.where()
        report_where, report_params = filters.where(years=False)
        row = self.db.query(
            f"""
            SELECT
                (SELECT COUNT(*) FROM hds_reports WHERE {report_where}) AS reports,
                (SELECT COUNT(*) FROM hds_tables WHERE {report_where}) AS tables,
                COUNT(*) AS cells,
                COUNT(value) AS numeric_cells,
                MIN(data_year) AS first_year,
                MAX(data_year) AS last_year
            FROM v_hds_values
            WHERE {where}
            """,
            report_params + report_params + params,
        ).row(0, named=True)
        return {k: (v if v is not None else 0) for k, v in row.items()}

    def get_report_summary(self, filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """One row per report: tables, cells and issues to review."""
        where, params = filters.where(years=False)
        return self.db.query(
            f"""
            SELECT
                r.report_id AS report,
                r.fiscal_year,
                r.page_count AS pages,
                (SELECT COUNT(*) FROM hds_tables t WHERE t.report_id = r.report_id) AS tables,
                (SELECT COUNT(*) FROM hds_values v WHERE v.report_id = r.report_id) AS cells,
                (SELECT COUNT(*) FROM hds_issues i WHERE i.report_id = r.report_id
                    AND i.kind NOT IN ('continuation', 'uncaptioned_grid')) AS issues,
                r.source_file
            FROM hds_reports r
            WHERE {where}
            ORDER BY r.fiscal_year, r.report_id
            """,
            params,
        )

    def get_cells_by_data_year(self, filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """How many numeric values describe each year, and in how many editions they were printed."""
        where, params = filters.where()
        return self.db.query(
            f"""
            SELECT data_year, COUNT(value) AS values, COUNT(DISTINCT report_id) AS editions
            FROM v_hds_values
            WHERE {where} AND value IS NOT NULL
            GROUP BY ALL
            ORDER BY data_year
            """,
            params,
        )

    # -- table explorer -------------------------------------------------------

    def get_report_tables(self, report_id: str) -> pl.DataFrame:
        """A report's tables in page order, for the table picker on Trends' As printed tab."""
        return self.db.query(
            """
            SELECT table_id, table_number, part, title, page_start, units, method
            FROM hds_tables
            WHERE report_id = ?
            ORDER BY page_start, table_id
            """,
            [report_id],
        )

    def get_report_table_counts(self) -> Dict[str, int]:
        """Tables extracted from each report, keyed by report_id."""
        df = self.db.query("SELECT report_id, COUNT(*) AS n FROM hds_tables GROUP BY report_id")
        return dict(df.iter_rows())

    def get_table(self, table_id: str) -> Optional[Dict[str, Any]]:
        """One hds_tables row as a dict, or None (also for an id that isn't text)."""
        table_id = _table_id(table_id)
        if table_id is None:
            return None
        df = self.db.query("SELECT * FROM hds_tables WHERE table_id = ?", [table_id])
        return df.row(0, named=True) if df.height else None

    def get_table_context(self, table_id: str) -> Dict[str, Any]:
        """Background facts for the "About this table" panel on Trends' As printed tab.

        Row groups in printed order, the years the values describe, whether any row
        has enough years to forecast, and how many reports printed this title.
        """
        groups = self.db.query(
            """
            SELECT row_group FROM hds_values
            WHERE table_id = ? AND row_group IS NOT NULL
            GROUP BY row_group ORDER BY MIN(row_idx)
            """,
            [table_id],
        )
        years = self.db.query(
            """
            WITH per_row AS (
                SELECT row_group, row_label, COUNT(DISTINCT data_year) AS years
                FROM v_hds_values WHERE table_id = ? AND value IS NOT NULL
                GROUP BY ALL
            )
            SELECT
                (SELECT MIN(data_year) FROM v_hds_values WHERE table_id = ?) AS first_year,
                (SELECT MAX(data_year) FROM v_hds_values WHERE table_id = ?) AS last_year,
                (SELECT COALESCE(MAX(years), 0) FROM per_row) AS max_row_years
            """,
            [table_id, table_id, table_id],
        ).row(0, named=True)
        reach = self.db.query(
            """
            SELECT COUNT(DISTINCT t.report_id) AS reports, MIN(r.fiscal_year) AS first_report, MAX(r.fiscal_year) AS last_report,
                   (SELECT r2.fiscal_year FROM hds_tables t2 JOIN hds_reports r2 USING (report_id) WHERE t2.table_id = ?) AS fiscal_year
            FROM hds_tables t JOIN hds_reports r USING (report_id)
            WHERE t.title_key = (SELECT title_key FROM hds_tables WHERE table_id = ?)
            """,
            [table_id, table_id],
        ).row(0, named=True)
        return {"row_groups": groups["row_group"].to_list(), **years, **reach}

    def get_table_grid(self, table_id: str) -> pl.DataFrame:
        """The table as printed: one row per row label, one column per column header.

        Side-by-side panels share row indices, so rows are keyed by their first
        column too and listed panel by panel.
        """
        cells = self.db.query(
            """
            SELECT row_idx, col_idx, row_group, row_label, column_label, raw_text
            FROM hds_values
            WHERE table_id = ?
            ORDER BY row_idx, col_idx
            """,
            [table_id],
        )
        if cells.is_empty():
            return pl.DataFrame()
        columns = cells.group_by("col_idx").agg(pl.col("column_label").first()).sort("col_idx")
        names, seen = {}, set()
        for col_idx, label in columns.iter_rows():
            name = label or f"Column {col_idx}"
            while name in seen:
                name += " "  # duplicate headers stay distinct DataTable columns
            seen.add(name)
            names[col_idx] = name
        rows = (
            cells.with_columns(pl.col("col_idx").min().over(["row_idx", "row_label"]).alias("first_col"))
            .with_columns(pl.col("col_idx").replace_strict(names, return_dtype=pl.Utf8).alias("column"))
        )
        grid = rows.pivot(
            on="column",
            index=["first_col", "row_idx", "row_group", "row_label"],
            values="raw_text",
            aggregate_function="first",
        )
        grid = grid.with_columns(pl.col("first_col").min().over("row_group").alias("panel")).sort(["panel", "row_idx"])
        ordered = [names[c] for c in sorted(names) if names[c] in grid.columns]
        return grid.select(
            pl.col("row_group").fill_null("").alias("Group"),
            pl.col("row_label").fill_null("").alias("Row"),
            *ordered,
        )

    # -- comparison across reports --------------------------------------------

    def get_trend_tables(self, filters: HdsFilters = NO_FILTERS, min_years: int = 4) -> pl.DataFrame:
        """Tables worth following over time (the Trends page): printed in two or more reports, or with a row that has
        `min_years` years of data (a trend table printed once, such as an appendix table with 2014-2024 columns).

        One row per title_key: title, table_number and last_year from the newest printing, first_year, how many reports
        printed it, the most years any row has (`max_years`) and how many rows have enough years to forecast
        (`forecast_rows`). Most widely repeated first, then longest history.
        """
        self._links()
        printed, printed_params = filters.where(years=False)
        valued, valued_params = filters.where()
        return self.db.query(
            f"""
            WITH printings AS (
                SELECT title_key,
                       arg_max(hds_tables.title, fiscal_year) AS title,
                       arg_max(table_number, fiscal_year) AS table_number,
                       COUNT(DISTINCT report_id) AS reports,
                       MIN(fiscal_year) AS first_year,
                       MAX(fiscal_year) AS last_year
                FROM hds_tables
                JOIN hds_reports USING (report_id)
                WHERE {printed} AND title_key IS NOT NULL
                GROUP BY title_key
            ),
            per_row AS (
                SELECT title_key, row_group, row_label, {MEASURE_SQL} AS measure, COUNT(DISTINCT data_year) AS years
                FROM {LINKED}
                WHERE {valued} AND value IS NOT NULL AND title_key IS NOT NULL AND row_label IS NOT NULL
                GROUP BY ALL
            ),
            history AS (
                SELECT title_key, MAX(years) AS max_years, COUNT(*) FILTER (WHERE years >= ?) AS forecast_rows
                FROM per_row
                GROUP BY title_key
            )
            SELECT p.title_key, p.title, p.table_number, p.reports, p.first_year, p.last_year,
                   COALESCE(h.max_years, 0) AS max_years, COALESCE(h.forecast_rows, 0) AS forecast_rows
            FROM printings p
            LEFT JOIN history h USING (title_key)
            WHERE p.reports >= 2 OR h.max_years >= ?
            ORDER BY p.reports DESC, max_years DESC, p.title
            """,
            [*printed_params, *valued_params, min_years, min_years],
        )

    def get_compare_options(self, title_key: str, filters: HdsFilters = NO_FILTERS) -> Dict[str, list]:
        """A title's rows and measures under `filters` (rows with the most years first), with counts."""
        self._links()
        where, params = filters.where()
        rows = self.db.query(
            f"""
            SELECT row_group, row_label, COUNT(DISTINCT data_year) AS years
            FROM {LINKED}
            WHERE title_key = ? AND {where} AND value IS NOT NULL AND row_label IS NOT NULL
            GROUP BY ALL
            ORDER BY years DESC, row_group NULLS FIRST, row_label
            """,
            [title_key, *params],
        )
        measures = self.db.query(
            f"""
            SELECT {MEASURE_SQL} AS measure, COUNT(*) AS n
            FROM {LINKED}
            WHERE title_key = ? AND {where} AND value IS NOT NULL
            GROUP BY ALL
            ORDER BY n DESC, measure
            """,
            [title_key, *params],
        )
        return {
            "rows": [_row_key(g, l) for g, l, _ in rows.iter_rows()],
            "measures": measures["measure"].to_list(),
            "row_years": {_row_key(g, l): years for g, l, years in rows.iter_rows()},
            "measure_counts": dict(measures.iter_rows()),
        }

    def get_compare_series(
        self,
        title_key: str,
        row_keys: list[str],
        measure: str,
        filters: HdsFilters = NO_FILTERS,
        *,
        all_editions: bool = False,
    ) -> pl.DataFrame:
        """Values of the chosen rows over time.

        Reports restate earlier years, so a year can be printed in several
        editions. By default each year takes the value from the newest report
        that printed it; `all_editions` keeps every report's value. `link_how` is
        set for values carried over from an older table (models/table_links.py).
        """
        if not row_keys:
            return pl.DataFrame(schema={"data_year": pl.Int32, "series": pl.Utf8, "report_id": pl.Utf8, "value": pl.Float64, "unit": pl.Utf8,
                                        "link_how": pl.Utf8})
        self._links()
        where, params = filters.where()
        latest = "" if all_editions else "QUALIFY row_number() OVER (PARTITION BY series, data_year ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) = 1"
        return self.db.query(
            f"""
            SELECT data_year, series, report_id, value, unit, link_how
            FROM (
                SELECT
                    data_year, fiscal_year, report_id, table_id, value, unit, link_how,
                    CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series
                FROM {LINKED}
                WHERE title_key = ? AND {MEASURE_SQL} = ? AND {where} AND value IS NOT NULL
            )
            WHERE list_contains(?::VARCHAR[], series)
            {latest}
            ORDER BY series, data_year, report_id
            """,
            [title_key, measure, *params, row_keys],
        )

    def get_title_info(self, title_key: str) -> Dict[str, Any]:
        """Title, table number and units from the newest report that printed this table."""
        df = self.db.query(
            """
            SELECT hds_tables.title, table_number, units, report_id
            FROM hds_tables
            JOIN hds_reports USING (report_id)
            WHERE title_key = ?
            ORDER BY fiscal_year DESC, page_start
            LIMIT 1
            """,
            [title_key],
        )
        return df.row(0, named=True) if df.height else {"title": title_key, "table_number": None, "units": None, "report_id": None}

    def get_newest_printing(self, title_key: str) -> Optional[str]:
        """The table_id of the newest report's printing of this title (its first part, the one `get_title_info` describes),
        for Trends' As printed tab; None when no report printed it."""
        df = self.db.query(
            """
            SELECT table_id
            FROM hds_tables
            JOIN hds_reports USING (report_id)
            WHERE title_key = ?
            ORDER BY fiscal_year DESC, page_start, table_id
            LIMIT 1
            """,
            [title_key],
        )
        return df["table_id"][0] if df.height else None

    # -- future insights ------------------------------------------------------

    def get_category_groups(self, title_key: str, measure: str, filters: HdsFilters = NO_FILTERS) -> list[str]:
        """Row groups ('Income', 'Age of Head of Household', ...) with two or more rows.

        Rows without a group are offered as ALL_ROWS.
        """
        self._links()
        where, params = filters.where()
        df = self.db.query(
            f"""
            SELECT COALESCE(row_group, ?) AS grp, COUNT(DISTINCT row_label) AS rows, MIN(row_idx) AS first_row
            FROM {LINKED}
            WHERE title_key = ? AND {MEASURE_SQL} = ? AND {where} AND value IS NOT NULL AND row_label IS NOT NULL
            GROUP BY ALL
            HAVING COUNT(DISTINCT row_label) >= 2
            ORDER BY first_row, grp
            """,
            [ALL_ROWS, title_key, measure, *params],
        )
        return df["grp"].to_list()

    def get_group_series(self, title_key: str, measure: str, group: str, filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """Every row of one group over time, newest edition per year (for the category tracker)."""
        self._links()
        where, params = filters.where()
        return self.db.query(
            f"""
            SELECT row_label AS series, data_year, value, unit, report_id
            FROM {LINKED}
            WHERE title_key = ? AND {MEASURE_SQL} = ? AND COALESCE(row_group, ?) = ?
              AND {where} AND value IS NOT NULL AND row_label IS NOT NULL
            QUALIFY row_number() OVER (PARTITION BY row_label, data_year ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) = 1
            ORDER BY series, data_year
            """,
            [title_key, measure, ALL_ROWS, group, *params],
        )

    # -- curated indicators (Topics) -------------------------------------------

    def get_stitched_series(
        self, title_keys: list[str], measures: list[str], rows: list[str], filters: HdsFilters = NO_FILTERS
    ) -> pl.DataFrame:
        """One series stitched from every place it was printed under different names.

        A value counts when its table, column and row are each one of the given
        aliases. Each year takes the newest report's value; within a report, the
        earlier alias in each list wins. Linked-table rows count too: `link_how`
        says how such a value was carried over (else it's null: printed as is),
        `link_value` / `link_units` what was printed, and `link_hh_report` /
        `link_hh_table` the household count it was divided by, if any.
        """
        self._links()
        where, params = filters.where()
        return self.db.query(
            f"""
            SELECT data_year, value, unit, report_id, table_number, link_how, link_value, link_units, link_hh_report, link_hh_table
            FROM (
                SELECT *, {MEASURE_SQL} AS measure,
                       CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series
                FROM {LINKED}
                WHERE list_contains(?::VARCHAR[], title_key) AND {where} AND value IS NOT NULL
            )
            WHERE list_contains(?::VARCHAR[], measure) AND list_contains(?::VARCHAR[], series)
            QUALIFY row_number() OVER (
                PARTITION BY data_year
                ORDER BY fiscal_year DESC, list_position(?::VARCHAR[], series), list_position(?::VARCHAR[], measure),
                         list_position(?::VARCHAR[], title_key), link_how NULLS FIRST, table_id
            ) = 1
            ORDER BY data_year
            """,
            [title_keys, *params, measures, rows, rows, measures, title_keys],
        )

    # -- insights (models/insights.py) ----------------------------------------------------------

    def get_series_points(self) -> pl.DataFrame:
        """Every series of every table (title, row, measure), one value per year: the newest printing, linked rows included
        (the same values Trends draws). For the insights scan: title_key, series, measure, data_year, value, unit (the
        cell's), report_id, linked (the value was carried over from an older table)."""
        self._links()
        return self.db.query(
            f"""
            SELECT title_key, CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series,
                   {MEASURE_SQL} AS measure, data_year, value, unit, report_id, link_how IS NOT NULL AS linked
            FROM {LINKED}
            WHERE value IS NOT NULL AND title_key IS NOT NULL AND row_label IS NOT NULL
            QUALIFY row_number() OVER (PARTITION BY title_key, series, measure, data_year
                                       ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) = 1
            ORDER BY title_key, series, measure, data_year
            """
        )

    # -- linked tables (models/table_links.py) ---------------------------------------------------

    def get_link_cells(self, title_keys: list[str], before: int) -> pl.DataFrame:
        """Every value printed under `title_keys` by reports before fiscal year `before`, as printed (no linked rows):
        the raw material of models/table_links.build. `series` is "Group › Row", `measure` the column group or "Value"."""
        if not title_keys:
            return pl.DataFrame()
        return self.db.query(
            f"""
            SELECT title_key, CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series,
                   {MEASURE_SQL} AS measure, period_year, data_year, value, raw_text, report_id, fiscal_year, table_id, table_number, units
            FROM v_hds_values
            WHERE list_contains(?::VARCHAR[], title_key) AND fiscal_year < ? AND value IS NOT NULL AND row_label IS NOT NULL
            """,
            [list(title_keys), before],
        )

    def get_heading_year_cells(self, since: int) -> pl.DataFrame:
        """Cells of reports from fiscal year `since` on whose column heading starts with a year ("2019 All Households") and
        which have no printed year of their own (models/table_links.repair_year decides which to repair)."""
        return self.db.query(
            """
            SELECT * FROM v_hds_values
            WHERE fiscal_year >= ? AND period_year IS NULL AND regexp_matches(column_group, '^(19|20)[0-9][0-9] ')
            """,
            [since],
        )

    def get_newest_titles(self, title_keys: list[str]) -> pl.DataFrame:
        """title_key, title and units of the newest printing of each title."""
        if not title_keys:
            return pl.DataFrame(schema={"title_key": pl.Utf8, "title": pl.Utf8, "units": pl.Utf8})
        return self.db.query(
            """
            SELECT t.title_key, arg_max(t.title, r.fiscal_year) AS title, arg_max(t.units, r.fiscal_year) AS units
            FROM hds_tables t JOIN hds_reports r USING (report_id)
            WHERE list_contains(?::VARCHAR[], t.title_key)
            GROUP BY t.title_key
            """,
            [list(title_keys)],
        )

    def get_revisions(self, since: Optional[int] = None) -> pl.DataFrame:
        """Every value a newer report changed: for each table title, row, measure and year printed (or linked) by more than
        one report, the value the newest report gives (used everywhere years are joined up) beside each older report's
        value that differs from it. With `since`, only revisions made by reports from that fiscal year on.

        Columns: title_key, title, series, measure, data_year, new_value, new_report, new_table, new_page, new_how,
        old_value, old_report, old_table, old_page, old_how, old_raw (the older report's printed text).
        """
        self._links()
        return self.db.query(
            f"""
            WITH v AS (
                SELECT title_key, title, CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series,
                       {MEASURE_SQL} AS measure, data_year, value, raw_text, report_id, fiscal_year, table_id, table_number, link_how
                FROM {LINKED}
                WHERE value IS NOT NULL AND row_label IS NOT NULL AND title_key IS NOT NULL
                QUALIFY row_number() OVER (PARTITION BY title_key, series, measure, data_year, report_id
                                           ORDER BY link_how NULLS FIRST, table_id) = 1
            ),
            ranked AS (
                SELECT *, row_number() OVER (PARTITION BY title_key, series, measure, data_year
                                             ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) AS rank
                FROM v
            )
            SELECT n.title_key, n.title, n.series, n.measure, n.data_year,
                   n.value AS new_value, n.report_id AS new_report, n.table_number AS new_table, tn.page_start AS new_page, n.link_how AS new_how,
                   o.value AS old_value, o.report_id AS old_report, o.table_number AS old_table, tobj.page_start AS old_page,
                   o.link_how AS old_how, o.raw_text AS old_raw, n.raw_text AS new_raw
            FROM ranked n
            JOIN ranked o ON o.title_key = n.title_key AND o.series = n.series AND o.measure = n.measure
                         AND o.data_year = n.data_year AND o.rank > 1
            LEFT JOIN hds_tables tn ON tn.table_id = n.table_id
            LEFT JOIN hds_tables tobj ON tobj.table_id = o.table_id
            WHERE n.rank = 1 AND o.value <> n.value AND (? IS NULL OR n.fiscal_year >= ?)
            ORDER BY n.title_key, n.series, n.measure, n.data_year, o.fiscal_year DESC
            """,
            [since, since],
        )

    def get_household_counts(self) -> pl.DataFrame:
        """Every printed count of U.S. households (millions), for converting national totals to per-household figures:
        the "Total Households" row of "Households by Type of Internet Access" (the sum of its groups, FY2005-FY2023) and
        "Total US Households (millions)" (FY2024 Table 1.4, FY2025 Table 1.3). One row per year and report, newest report
        first: data_year, value, report_id, fiscal_year, table_id, table_number, page_start."""
        return self.db.query(
            f"""
            SELECT v.data_year, v.value, v.report_id, v.fiscal_year, v.table_id, v.table_number, t.page_start
            FROM v_hds_values v JOIN hds_tables t USING (table_id)
            WHERE v.value IS NOT NULL AND {MEASURE_SQL} = '{VALUE_MEASURE}' AND (
                (v.title_key = 'households by type of internet access' AND v.row_label ILIKE 'Total%')
                OR v.row_label = 'Total US Households (millions)')
            QUALIFY row_number() OVER (PARTITION BY v.data_year, v.report_id ORDER BY v.table_number, v.table_id) = 1
            ORDER BY v.data_year, v.fiscal_year DESC
            """
        )

    # -- sources: which printed tables supplied a view's numbers, and the report PDFs -----------

    def get_report_documents(self) -> pl.DataFrame:
        """One row per report edition: its PDF's file name, page count and fingerprint (SHA-256) as extracted."""
        return self.db.query(
            """
            SELECT r.report_id, r.fiscal_year, r.title, r.source_file, r.page_count, r.sha256,
                   (SELECT COUNT(*) FROM hds_tables t WHERE t.report_id = r.report_id) AS tables
            FROM hds_reports r
            ORDER BY r.fiscal_year, r.report_id
            """
        )

    def get_table_sources(self, table_ids: list[str]) -> pl.DataFrame:
        """Where each table was printed (report, number, title, pages, PDF file), and for tables added later through a change
        request, which request and version (no PDF pages then)."""
        if not table_ids:
            return pl.DataFrame(schema={"table_id": pl.Utf8})
        select = """
            SELECT t.table_id, t.report_id, r.fiscal_year, t.table_number, t.part, t.title, t.page_start, t.page_end,
                   r.source_file, r.page_count, t.source, t.change_id{change_cols}
            FROM hds_tables t JOIN hds_reports r USING (report_id){change_join}
            WHERE list_contains(?::VARCHAR[], t.table_id)
            ORDER BY r.fiscal_year, t.report_id, t.page_start, t.table_id
        """
        try:
            return self.db.query(select.format(change_cols=", c.request_id, c.version",
                                               change_join=" LEFT JOIN hds_changes c ON c.change_id = t.change_id"), [list(table_ids)])
        except duckdb.Error:  # a database made before version history (no hds_changes or change_id yet)
            return self.db.query(select.replace(", t.source, t.change_id", "").format(change_cols="", change_join=""), [list(table_ids)])

    def get_series_tables(self, title_key: str, row_keys: list[str], measure: str, filters: HdsFilters = NO_FILTERS, *,
                          all_editions: bool = False) -> pl.DataFrame:
        """The printed tables behind `get_compare_series` (same choice of values), with the years each one supplied, and the
        household-count tables that linked values were divided by (models/table_links.py)."""
        if not row_keys:
            return pl.DataFrame(schema={"table_id": pl.Utf8, "y0": pl.Int32, "y1": pl.Int32})
        self._links()
        where, params = filters.where()
        latest = "" if all_editions else "QUALIFY row_number() OVER (PARTITION BY series, data_year ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) = 1"
        return self.db.query(
            f"""
            WITH chosen AS (
                SELECT data_year, table_id, link_hh_table
                FROM (
                    SELECT data_year, fiscal_year, table_id, link_how, link_hh_table,
                        CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series
                    FROM {LINKED}
                    WHERE title_key = ? AND {MEASURE_SQL} = ? AND {where} AND value IS NOT NULL
                )
                WHERE list_contains(?::VARCHAR[], series)
                {latest}
            )
            SELECT table_id, MIN(data_year) AS y0, MAX(data_year) AS y1
            FROM (SELECT data_year, table_id FROM chosen
                  UNION ALL SELECT data_year, link_hh_table FROM chosen WHERE link_hh_table IS NOT NULL)
            GROUP BY table_id
            """,
            [title_key, measure, *params, row_keys],
        )

    def get_category_tables(self, title_key: str, measure: str, filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """Every printed table of `title_key` that has values in `measure`, with the years each covers (the Category tracker's sources)."""
        self._links()
        where, params = filters.where()
        return self.db.query(
            f"""
            WITH chosen AS (
                SELECT data_year, table_id, link_hh_table FROM {LINKED}
                WHERE title_key = ? AND {MEASURE_SQL} = ? AND {where} AND value IS NOT NULL
            )
            SELECT table_id, MIN(data_year) AS y0, MAX(data_year) AS y1
            FROM (SELECT data_year, table_id FROM chosen
                  UNION ALL SELECT data_year, link_hh_table FROM chosen WHERE link_hh_table IS NOT NULL)
            GROUP BY table_id
            """,
            [title_key, measure, *params],
        )

    def get_tables_by_number(self, pairs: list[str]) -> pl.DataFrame:
        """Tables named as "report_id|table_number" (how the Topics graphs record their values' sources), every part of each."""
        if not pairs:
            return pl.DataFrame(schema={"table_id": pl.Utf8, "report_id": pl.Utf8, "table_number": pl.Utf8})
        return self.db.query(
            "SELECT table_id, report_id, table_number FROM hds_tables WHERE list_contains(?::VARCHAR[], report_id || '|' || table_number)",
            [list(pairs)],
        )

    # -- published graphs and change history ------------------------------------

    def get_indicator_definitions(self) -> list[tuple[str, Optional[str]]]:
        """The Topics graphs as (JSON definition, change id that last wrote it), in page order (empty before version history starts)."""
        try:
            df = self.db.query("SELECT definition, change_id FROM hds_indicators ORDER BY position, indicator_id")
        except duckdb.CatalogException:
            return []
        return list(zip(df["definition"].to_list(), df["change_id"].to_list()))

    def get_changes(self) -> pl.DataFrame:
        """Published change requests, newest first."""
        try:
            return self.db.query("SELECT * FROM hds_changes ORDER BY version DESC, published_at DESC")
        except duckdb.CatalogException:
            return pl.DataFrame()

    # -- lookups for adding and correcting data ---------------------------------

    def get_title_catalog(self) -> pl.DataFrame:
        """Every table title (by title_key) with its newest printing: one row per title_key."""
        return self.db.query(
            """
            SELECT t.title_key,
                   arg_max(t.title, r.fiscal_year) AS title,
                   arg_max(t.table_number, r.fiscal_year) AS table_number,
                   arg_max(t.units, r.fiscal_year) AS units,
                   arg_max(t.table_id, r.fiscal_year) AS latest_table_id,
                   COUNT(DISTINCT t.report_id) AS reports,
                   MAX(r.fiscal_year) AS last_year
            FROM hds_tables t JOIN hds_reports r USING (report_id)
            WHERE t.title_key IS NOT NULL
            GROUP BY title_key
            ORDER BY reports DESC, title
            """
        )

    def get_title_rows(self) -> pl.DataFrame:
        """Distinct (title_key, row) pairs, rows written 'Group › Row' like everywhere else."""
        return self.db.query(
            """
            SELECT DISTINCT title_key,
                   CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series
            FROM v_hds_values
            WHERE title_key IS NOT NULL AND row_label IS NOT NULL
            """
        )

    def get_points(self, title_key: str) -> pl.DataFrame:
        """Newest published value per (row, measure, year) of a title, for checking new data against."""
        return self.db.query(
            f"""
            SELECT series, measure, data_year, value, report_id
            FROM (
                SELECT *, {MEASURE_SQL} AS measure,
                       CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series
                FROM v_hds_values
                WHERE title_key = ? AND value IS NOT NULL AND row_label IS NOT NULL
            )
            QUALIFY row_number() OVER (PARTITION BY series, measure, data_year ORDER BY fiscal_year DESC, table_id) = 1
            ORDER BY series, measure, data_year
            """,
            [title_key],
        )

    def get_latest_points(self, title_keys: list[str], before: int) -> pl.DataFrame:
        """The newest value per (title, row, measure, year) that reports before fiscal year `before` printed (or that is linked
        into these titles: models/table_links.py), with its report, table and printed text: what a new report is checked
        against (`table_links.import_checks`)."""
        if not title_keys:
            return pl.DataFrame(schema={"title_key": pl.Utf8, "series": pl.Utf8, "measure": pl.Utf8, "data_year": pl.Int32,
                                        "value": pl.Float64, "raw_text": pl.Utf8, "report_id": pl.Utf8, "table_number": pl.Utf8,
                                        "link_how": pl.Utf8})
        self._links()
        return self.db.query(
            f"""
            SELECT title_key, CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series,
                   {MEASURE_SQL} AS measure, data_year, value, raw_text, report_id, table_number, link_how
            FROM {LINKED}
            WHERE list_contains(?::VARCHAR[], title_key) AND fiscal_year < ? AND value IS NOT NULL AND row_label IS NOT NULL
            QUALIFY row_number() OVER (PARTITION BY title_key, series, measure, data_year ORDER BY fiscal_year DESC, link_how NULLS FIRST, table_id) = 1
            """,
            [list(title_keys), before],
        )

    def get_all_tables(self) -> pl.DataFrame:
        """Every table's id, report, number and title."""
        return self.db.query("SELECT table_id, report_id, table_number, title FROM hds_tables ORDER BY report_id DESC, table_id")

    def find_tables_by_number(self, number: str, report_id: Optional[str] = None) -> pl.DataFrame:
        """Printings with this table number ("A2-8", "4.1"; case ignored), optionally in one report, newest first."""
        where = "lower(t.table_number) = lower(?)" + (" AND upper(t.report_id) = upper(?)" if report_id else "")
        return self.db.query(
            f"""
            SELECT t.table_id, t.report_id, r.fiscal_year, t.table_number, t.part, t.title, t.title_key, t.page_start
            FROM hds_tables t JOIN hds_reports r USING (report_id)
            WHERE {where}
            ORDER BY r.fiscal_year DESC, t.report_id, t.part
            """,
            [number, *([report_id] if report_id else [])],
        )

    def get_chart_cells(self, *, table_id: Optional[str] = None, title_key: Optional[str] = None,
                        filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """Every numeric cell of one table (`table_id`, as printed) or of every printing of a title (`title_key`, with its
        linked-table rows), for `models.table_shape.from_cells`: newest report first, then printed order."""
        if not (table_id or title_key):
            return pl.DataFrame()
        where, params = filters.where()
        column, key = ("table_id", table_id) if table_id else ("title_key", title_key)  # fixed fragments only
        if title_key and not table_id:
            self._links()  # every printing of a title: linked rows too (one printed table stays as printed)
        source = LINKED if title_key and not table_id else "v_hds_values"
        return self.db.query(
            f"""
            SELECT report_id, fiscal_year, table_id, row_idx, col_idx, row_group, row_label, column_group, column_label,
                   period_year, value, unit
            FROM {source}
            WHERE {column} = ? AND {where} AND value IS NOT NULL AND row_label IS NOT NULL
            ORDER BY fiscal_year DESC, table_id, row_idx, col_idx
            """,
            [key, *params],
        )

    def get_table_cells(self, table_id: str) -> pl.DataFrame:
        """A table's cells in long form, in printed order (none for an id that isn't text)."""
        table_id = _table_id(table_id)
        return self.db.query(
            """
            SELECT row_idx, col_idx, row_group, row_label, column_label, column_group, period_year, raw_text, value
            FROM hds_values WHERE table_id = ? ORDER BY row_idx, col_idx
            """,
            [table_id],
        )

    def get_report_ids(self) -> dict[str, int]:
        """{report_id: fiscal_year}, oldest first."""
        return dict(self.db.query("SELECT report_id, fiscal_year FROM hds_reports ORDER BY fiscal_year").iter_rows())

    # -- data quality ---------------------------------------------------------

    def get_issue_summary(self, filters: HdsFilters = NO_FILTERS) -> pl.DataFrame:
        """Extraction issues counted by kind."""
        where, params = filters.where(years=False)
        return self.db.query(
            f"""
            SELECT kind, COUNT(*) AS count, COUNT(DISTINCT report_id) AS reports
            FROM hds_issues
            WHERE {where}
            GROUP BY ALL
            ORDER BY count DESC
            """,
            params,
        )

    def get_issues(self, filters: HdsFilters = NO_FILTERS, kinds: tuple[str, ...] = ()) -> pl.DataFrame:
        """Extraction issues, optionally of some `kinds` only."""
        where, params = filters.where(years=False)
        if kinds:
            where += " AND list_contains(?::VARCHAR[], kind)"
            params.append(list(kinds))
        return self.db.query(
            f"""
            SELECT report_id AS report, page, table_number AS "table", kind, detail
            FROM hds_issues
            JOIN hds_reports USING (report_id)
            WHERE {where}
            ORDER BY fiscal_year, page
            """,
            params,
        )


def _row_key(group: Optional[str], label: str) -> str:
    return label if group is None else f"{group} › {label}"


def _table_id(value: Any) -> Optional[str]:
    """A table id ("FY2024:1.1") as text, or None for anything else: ids reach the repository from the browser, and a dict or
    list bound into the query would be a database error rather than "no such table"."""
    return value if isinstance(value, str) and 0 < len(value) <= 100 else None


def _int(value: Any) -> Optional[int]:
    """`value` as an int, or None when it's empty or not a number (filter state comes from the browser)."""
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
