"""Deterministic synthetic data for running the dashboard without the report PDFs.

Seeds the `hds_*` schema with a few report editions, each holding the same two
tables an HDS report would: a trend table with year columns (values printed in
several editions, slightly restated by later ones) and a demographic table whose
values describe the report's own year. Values are derived from the row, column
and year, so the dataset is identical on every boot.
"""
from __future__ import annotations

from datetime import datetime

import duckdb

from models.schema import SCHEMA_SQL, migrate

MAIL_CLASSES = ("First-Class Mail", "Marketing Mail", "Periodicals")
INCOME_GROUPS = ("Under $35,000", "$35,000-$64,999", "$65,000-$99,999", "$100,000 or More")


def seed_mock_database(conn: duckdb.DuckDBPyConnection, reports: int = 4, last_year: int = 2024) -> None:
    """Fill `conn` with the synthetic reports (replacing any HDS tables already there)."""
    conn.execute("DROP VIEW IF EXISTS v_hds_values")
    for table in ("hds_values", "hds_tables", "hds_reports", "hds_issues", "hds_changes", "hds_value_history", "hds_indicators"):
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute(SCHEMA_SQL)  # the base tables; the version-history columns are added after the rows go in

    report_rows, table_rows, value_rows, issue_rows = [], [], [], []
    for year in range(last_year - reports + 1, last_year + 1):
        report_id = f"FY{year}"
        report_rows.append((report_id, year, f"{year} Household Diary Study (mock)", f"mock_{year}.pdf", 90, None, datetime(2025, 1, 1)))

        # Trend table: three year columns, later editions restate earlier years a little.
        table_id = f"{report_id}:1.1"
        table_rows.append((table_id, report_id, "1.1", 1, f"Total Mail Volume: FY {year - 2} to {year}", None,
                           "Billions of Pieces", "total mail volume to", 12, 12, "Source: RPW Reports.", "lines", 4, 4, 1))
        for r, mail_class in enumerate(MAIL_CLASSES, start=1):
            for c, data_year in enumerate(range(year - 2, year + 1), start=1):
                value = round(_volume(mail_class, data_year) * (1 + 0.004 * (year - data_year)), 1)
                value_rows.append((table_id, report_id, year, r, c, None, mail_class, 0, str(data_year), None,
                                   data_year, f"{value:.1f}", value, None))

        # Demographic table: values describe the report's own year.
        table_id = f"{report_id}:2.3"
        table_rows.append((table_id, report_id, "2.3", 1, "Household Income and Mail Volume", None,
                           "Pieces per Household per Year", "household income and mail volume", 18, 18,
                           f"Source: HDS Diary Sample, FY {year}.", "lines", 5, 3, 1))
        for r, group in enumerate(INCOME_GROUPS, start=1):
            received = round(400 + 120 * r - 9 * (year - 2014), 1)
            sent = round(20 + 4 * r - 0.6 * (year - 2014), 1)
            for c, (label, value) in enumerate((("Received", received), ("Sent", sent)), start=1):
                value_rows.append((table_id, report_id, year, r, c, "Household Income", group, 0, label, label,
                                   None, f"{value:.1f}", value, None))

        issue_rows.append((report_id, 40, None, "uncaptioned_grid", "chart data labels"))

    conn.executemany("INSERT INTO hds_reports VALUES (?, ?, ?, ?, ?, ?, ?)", report_rows)
    conn.executemany("INSERT INTO hds_tables VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", table_rows)
    conn.executemany("INSERT INTO hds_values VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", value_rows)
    conn.executemany("INSERT INTO hds_issues VALUES (?, ?, ?, ?, ?)", issue_rows)
    migrate(conn)


def _volume(mail_class: str, year: int) -> float:
    base = {"First-Class Mail": 64.0, "Marketing Mail": 80.0, "Periodicals": 6.0}[mail_class]
    return base * (1 - 0.03 * (year - 2014))
