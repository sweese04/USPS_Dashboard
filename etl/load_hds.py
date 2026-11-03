"""Extract tables from HDS report PDFs and load them into DuckDB.

    python -m etl.load_hds pdf/HDS2003.pdf "pdf/2024+HOUSEHOLD+DIARY+STUDY+-+Final+6-10-25.pdf"
    python -m etl.load_hds --all                 # every PDF in pdf/
    python -m etl.load_hds --all --workers 4     # reports in parallel

Each report is replaced atomically: its previous rows are deleted and the new
ones inserted in one transaction, so re-running is safe. A wide CSV of every
extracted table is written under data/staging/<report_id>/ for spot checks
against the PDF. Stop the dashboard first: it holds the database file open.

Retired once the dashboard keeps version history (data/versions/): the data
then lives in published versions, and new data comes in through the Add data
page as reviewed change requests. Re-extracting would only rewrite the original
base file, which nothing serves any more, so the loader refuses unless given
--force (the published versions are never touched either way).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import logging
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import duckdb
import pandas as pd

from etl.normalize import header_of, normalize_table, with_header
from etl.pdf_tables import ExtractedTable, extract_tables
from models.schema import ensure_schema

logger = logging.getLogger("etl.load_hds")

ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT / "pdf"
DEFAULT_DB = ROOT / "data" / "analytics.duckdb"
STAGING_DIR = ROOT / "data" / "staging"
VERSIONS_DIR = ROOT / "data" / "versions"

# Files whose name alone doesn't identify the report.
REPORT_OVERRIDES = {
    "USPS_HDS_FY12_Appendix_A.pdf": ("FY2012-A", 2012),
}


def identify(path: Path) -> tuple[str, int]:
    """report_id and fiscal year from the file name: '...2024...' or '..._FY07_...'."""
    if path.name in REPORT_OVERRIDES:
        return REPORT_OVERRIDES[path.name]
    m = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", path.name)
    if m:
        year = int(m.group(1))
    else:
        m = re.search(r"FY[-_ +]?(\d\d)(?!\d)", path.name, re.I)
        if not m:
            raise ValueError(f"Can't tell the fiscal year of {path.name}; add it to REPORT_OVERRIDES")
        year = 2000 + int(m.group(1))
    return f"FY{year}", year


def process_report(path: Path) -> dict[str, Any]:
    """Extract + normalise one PDF. Runs in a worker process with --workers."""
    started = time.perf_counter()
    report_id, year = identify(path)
    extraction = extract_tables(str(path))

    tables, values, issues = [], [], []
    for issue in extraction.issues:
        issues.append(_issue(report_id, issue.page, issue.table_number, issue.kind, issue.detail))

    parts: dict[str, list[ExtractedTable]] = {}
    headers: dict[str, ExtractedTable] = {}  # table_number -> its header rows, for continuations
    for table in extraction.tables:
        seen = parts.setdefault(table.table_number, [])
        if any(_cells(prev) == _cells(table) for prev in seen):
            issues.append(_issue(report_id, table.page, table.table_number, "duplicate_table", "identical to an earlier copy"))
            continue
        seen.append(table)
        part = len(seen)
        table_id = f"{report_id}:{table.table_number}" + (f"#{part}" if part > 1 else "")
        trow, vrows, problems = normalize_table(table, table_id=table_id, report_id=report_id, fiscal_year=year, part=part)
        if table.continued and trow["header_rows"] == 0 and table.table_number in headers:
            table = with_header(table, headers[table.table_number])
            trow, vrows, problems = normalize_table(table, table_id=table_id, report_id=report_id, fiscal_year=year, part=part)
        if trow["header_rows"]:
            headers[table.table_number] = header_of(table, trow["header_rows"])
        tables.append(trow)
        values.extend(vrows)
        issues.extend(_issue(report_id, table.page, table.table_number, "cell", p) for p in problems)
        if not vrows:
            issues.append(_issue(report_id, table.page, table.table_number, "no_values", table.title[:80]))
        _write_staging(report_id, table_id, table)

    return {
        "report": {
            "report_id": report_id,
            "fiscal_year": year,
            "title": extraction.title or None,
            "source_file": path.name,
            "page_count": extraction.page_count,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "extracted_at": datetime.now(),
        },
        "tables": tables,
        "values": values,
        "issues": issues,
        "seconds": time.perf_counter() - started,
    }


def _cells(table: ExtractedTable) -> list[list[str]]:
    """Cell text only: a reprinted page can differ in merged-cell (None) vs blank cells."""
    return [[c or "" for c in row] for row in table.rows]


def _issue(report_id: str, page: Optional[int], number: Optional[str], kind: str, detail: str) -> dict[str, Any]:
    return {"report_id": report_id, "page": page, "table_number": number, "kind": kind, "detail": detail}


def _write_staging(report_id: str, table_id: str, table: ExtractedTable) -> None:
    out = STAGING_DIR / report_id / (re.sub(r"[^\w.#-]", "_", table_id.split(":", 1)[1]) + ".csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([f"Table {table.table_number}: {table.title}", f"page {table.page}", table.method])
        for line in table.subtitle:
            writer.writerow([line])
        writer.writerows([c if c is not None else "" for c in row] for row in table.rows)
        for note in table.notes:
            writer.writerow([note])


COLUMNS = {
    "hds_reports": ["report_id", "fiscal_year", "title", "source_file", "page_count", "sha256", "extracted_at"],
    "hds_tables": [
        "table_id", "report_id", "table_number", "part", "title", "subtitle", "units", "title_key",
        "page_start", "page_end", "notes", "method", "n_rows", "n_cols", "header_rows",
    ],
    "hds_values": [
        "table_id", "report_id", "fiscal_year", "row_idx", "col_idx", "row_group", "row_label", "row_level",
        "column_label", "column_group", "period_year", "raw_text", "value", "unit",
    ],
    "hds_issues": ["report_id", "page", "table_number", "kind", "detail"],
}


def load(conn: duckdb.DuckDBPyConnection, result: dict[str, Any]) -> None:
    """Replace one report's rows in a single transaction."""
    report_id = result["report"]["report_id"]
    frames = {
        "hds_reports": [result["report"]],
        "hds_tables": result["tables"],
        "hds_values": result["values"],
        "hds_issues": result["issues"],
    }
    conn.execute("BEGIN")
    try:
        for table in COLUMNS:
            conn.execute(f"DELETE FROM {table} WHERE report_id = ?", [report_id])
        for table, rows in frames.items():
            if not rows:
                continue
            cols = COLUMNS[table]
            df = pd.DataFrame(rows, columns=cols, dtype=object)  # pandas 3 "str" dtype is unknown to DuckDB 1.1
            conn.register("_incoming", df)
            conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) SELECT {', '.join(cols)} FROM _incoming")
            conn.unregister("_incoming")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def main(argv: Optional[list[str]] = None) -> int:
    """The loader's command line (see the module docstring). Returns the exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pdfs", nargs="*", type=Path, help="report PDFs to load")
    parser.add_argument("--all", action="store_true", help=f"load every PDF in {PDF_DIR.relative_to(ROOT)}/")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="DuckDB file (default: %(default)s)")
    parser.add_argument("--workers", type=int, default=1, help="reports to extract in parallel")
    parser.add_argument("--force", action="store_true", help="extract even though version history has started (rewrites the base file only)")
    args = parser.parse_args(argv)
    if (VERSIONS_DIR / "CURRENT").exists() and not args.force:
        print(
            "PDF extraction is retired: the dashboard keeps version history in "
            f"{VERSIONS_DIR.relative_to(ROOT)}/, and new data goes through the Add data page as reviewed change requests.\n"
            "Re-extracting would only rewrite the original base file, which the dashboard no longer serves. "
            "Pass --force if you really mean to.",
            file=sys.stderr,
        )
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    pdfs = sorted(PDF_DIR.glob("*.pdf")) if args.all else args.pdfs
    if not pdfs:
        parser.error("give PDF paths or --all")
    missing = [p for p in pdfs if not p.exists()]
    if missing:
        parser.error(f"not found: {', '.join(map(str, missing))}")
    ids = [identify(p)[0] for p in pdfs]  # fail fast on unrecognised names
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        parser.error(f"several PDFs map to {', '.join(sorted(dupes))}; add REPORT_OVERRIDES entries")

    args.db.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(args.db)) as conn:
        ensure_schema(conn)
        if args.workers > 1:
            with ProcessPoolExecutor(args.workers) as pool:
                results = pool.map(process_report, pdfs)
                for result in results:
                    _finish(conn, result)
        else:
            for pdf in pdfs:
                logger.info("Extracting %s", pdf.name)
                _finish(conn, process_report(pdf))
    return 0


def _finish(conn: duckdb.DuckDBPyConnection, result: dict[str, Any]) -> None:
    load(conn, result)
    kinds: dict[str, int] = {}
    for issue in result["issues"]:
        kinds[issue["kind"]] = kinds.get(issue["kind"], 0) + 1
    logger.info(
        "%s: %d tables, %d values, issues %s (%.0fs)",
        result["report"]["report_id"], len(result["tables"]), len(result["values"]), kinds or "none", result["seconds"],
    )


if __name__ == "__main__":
    sys.exit(main())
