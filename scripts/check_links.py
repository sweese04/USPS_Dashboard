"""Check the linked tables (models/table_links.py) against the data: what each link found, and how well it agrees.

For every link: the years it carried over, and, in the years the newer table also printed itself, the printed value beside
the linked one and the gap between them. A large gap means the link joins two things that aren't the same (or a conversion
is off); a small one is rounding. Links that found nothing are listed too (a renamed row the registry misspells, or a
table this database doesn't have). Nothing is written.

    .venv/Scripts/python.exe scripts/check_links.py             # every link
    .venv/Scripts/python.exe scripts/check_links.py --worst 20  # only the 20 links with the largest gaps
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import polars as pl  # noqa: E402

from dashboard.config import DATA_DIR, DB_PATH  # noqa: E402
from models.repository import MEASURE_SQL, AnalyticsRepository  # noqa: E402
from models.table_links import LINKS, build  # noqa: E402
from utils.db import DuckDBManager  # noqa: E402
from utils.versions import DataVersions  # noqa: E402


def main() -> None:
    """Print each link's years and its agreement with the newer table's own printing."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--worst", type=int, default=0, help="show only the N links with the largest gaps")
    args = ap.parse_args()
    versions = DataVersions(DB_PATH, DATA_DIR / "versions")
    repo = AnalyticsRepository(DuckDBManager(versions.current().path, read_only=True))
    result = build(repo)
    rows = result.rows
    printed = repo.db.query(f"""
        SELECT title_key, CASE WHEN row_group IS NULL THEN row_label ELSE row_group || ' › ' || row_label END AS series,
               {MEASURE_SQL} AS measure, data_year, value, report_id
        FROM v_hds_values WHERE value IS NOT NULL AND fiscal_year >= 2024
        QUALIFY row_number() OVER (PARTITION BY title_key, series, measure, data_year ORDER BY fiscal_year DESC) = 1""")
    if not rows.is_empty():  # year-repaired cells count as printed
        fixed = rows.filter(pl.col("link_kind") == "year").select(
            "title_key", pl.when(pl.col("row_group").is_null()).then(pl.col("row_label")).otherwise(pl.col("row_group") + " › " + pl.col("row_label")).alias("series"),
            pl.col("column_group").fill_null("Value").alias("measure"), "data_year", "value", "report_id")
        printed = pl.concat([printed, fixed], how="vertical_relaxed")
    report = []
    for n, link in enumerate(LINKS):
        years = result.found.get(n)
        mine = rows.filter((pl.col("row_idx") == 100_000 + n)) if not rows.is_empty() else rows
        own = printed.filter((pl.col("title_key") == link.title_key) & (pl.col("series") == link.row) & (pl.col("measure") == link.measure))
        both = mine.join(own.select("data_year", pl.col("value").alias("printed"), pl.col("report_id").alias("by")), on="data_year")
        gaps = [(r["data_year"], r["value"], r["printed"], (r["value"] - r["printed"]) / r["printed"] * 100 if r["printed"] else 0.0)
                for r in both.iter_rows(named=True)]
        worst = max((abs(g[3]) for g in gaps), default=0.0)
        report.append((worst, n, link, years, gaps, own["data_year"].to_list()))
    if args.worst:
        report = sorted(report, key=lambda r: -r[0])[: args.worst]
    missing = 0
    for worst, n, link, years, gaps, own_years in report:
        if not years:
            missing += 1
        span = f"{years[0]}-{years[-1]} ({len(years)} yrs)" if years else "NOTHING FOUND"
        print(f"[{n:3d}] {link.title_key} :: {link.row} | {link.measure}\n      linked {span}; printed {sorted(own_years)}")
        for y, v, p, g in gaps:
            print(f"      {y}: linked {v:g} vs printed {p:g} ({g:+.1f}%)")
    print(f"\n{len(LINKS)} links, {missing} found nothing; {result.repaired} cells had their year read from the heading; "
          f"{result.rows.height} linked rows in all.")


if __name__ == "__main__":
    main()
