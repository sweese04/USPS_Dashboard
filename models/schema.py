"""DuckDB schema for tables extracted from the USPS Household Diary Study reports.

Every report table is stored in long form so tables with different shapes can
share one schema and be compared across years:

- `hds_reports`  one row per source PDF
- `hds_tables`   one row per extracted table (caption, units, page, notes)
- `hds_values`   one row per data cell: row label x column label -> value
- `hds_issues`   extraction problems to review (uncaptioned grids, unparsed cells, ...)

`period_year` is the year a value describes when the column (or row) header is a
year, e.g. the 2014..2024 columns of an appendix trend table. Many values are
repeated across reports this way, so `report_id` is always part of a value's
identity. `v_hds_values` resolves `data_year` = period_year, else the report year.

There are no PRIMARY KEY constraints: the loader replaces a report by deleting and
re-inserting its rows in one transaction, which DuckDB's index implementation
rejects for keyed tables. `etl.load_hds` keeps report_id / table_id unique.
"""
from __future__ import annotations

import duckdb

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS hds_reports (
    report_id     VARCHAR NOT NULL,      -- 'FY2024', 'FY2012-A'
    fiscal_year   INTEGER NOT NULL,
    title         VARCHAR,
    source_file   VARCHAR NOT NULL,
    page_count    INTEGER,
    sha256        VARCHAR,
    extracted_at  TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hds_tables (
    table_id      VARCHAR NOT NULL,      -- report_id:table_number[#part]
    report_id     VARCHAR NOT NULL,
    table_number  VARCHAR NOT NULL,      -- '2.3', 'E.1', 'A-15', 'A3-6a'
    part          INTEGER NOT NULL,      -- >1 when a table continues with different content
    title         VARCHAR,
    subtitle      VARCHAR,               -- lines between title and table (units, years, sample)
    units         VARCHAR,               -- first parenthesised subtitle line, e.g. 'Pieces per Household per Year'
    title_key     VARCHAR,               -- normalised title for matching tables across reports
    page_start    INTEGER,
    page_end      INTEGER,
    notes         VARCHAR,               -- Source / Note / Base lines under the table
    method        VARCHAR,               -- 'lines' (ruled grid) or 'text' (whitespace fallback)
    n_rows        INTEGER,
    n_cols        INTEGER,
    header_rows   INTEGER
);

CREATE TABLE IF NOT EXISTS hds_values (
    table_id      VARCHAR NOT NULL,
    report_id     VARCHAR NOT NULL,
    fiscal_year   INTEGER NOT NULL,      -- year of the report the value was printed in
    row_idx       INTEGER NOT NULL,
    col_idx       INTEGER NOT NULL,
    row_group     VARCHAR,               -- section / parent row, e.g. 'By Age Group', 'Financial'
    row_label     VARCHAR,
    row_level     INTEGER,               -- indentation depth of the row label
    column_label  VARCHAR,               -- header path, e.g. 'Letter Size Envelope | 2014'
    column_group  VARCHAR,               -- header path without the year part
    period_year   INTEGER,               -- year the value describes, when the header says so
    raw_text      VARCHAR,
    value         DOUBLE,                -- NULL for N/A, --, blanks that carried a marker, ...
    unit          VARCHAR                -- '%' or '$' when printed on the cell
);

CREATE TABLE IF NOT EXISTS hds_issues (
    report_id     VARCHAR NOT NULL,
    page          INTEGER,
    table_number  VARCHAR,
    kind          VARCHAR NOT NULL,
    detail        VARCHAR
);

CREATE OR REPLACE VIEW v_hds_values AS
SELECT
    v.*,
    COALESCE(v.period_year, v.fiscal_year) AS data_year,
    t.table_number,
    t.title,
    t.units,
    t.title_key
FROM hds_values v
JOIN hds_tables t USING (table_id);
"""


def ensure_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create the HDS tables and view if they don't exist yet."""
    conn.execute(SCHEMA_SQL)
