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


def write_mock_pdfs(conn, folder) -> int:
    """A small stand-in PDF for each mock report (named as `hds_reports.source_file` records), so mock mode can show source
    links working. Each page says which report and page it is; the mock tables sit on pages 12 and 18. Returns how many."""
    from pathlib import Path

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rows = conn.execute("SELECT report_id, source_file FROM hds_reports").fetchall()
    for report_id, source_file in rows:
        (folder / Path(source_file).name).write_bytes(_mock_pdf(report_id, pages=24))
    return len(rows)


def _mock_pdf(report_id: str, pages: int) -> bytes:
    """A minimal valid PDF (no libraries): `pages` letter-size pages, each with one line of text."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for n in range(1, pages + 1):
        note = " (mock Table 1.1)" if n == 12 else " (mock Table 2.3)" if n == 18 else ""
        text = f"Mock {report_id} Household Diary Study report - page {n}{note}".replace("(", "[").replace(")", "]")
        stream = f"BT /F1 18 Tf 72 700 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {pages} >>"
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)



def mock_report_pdf(title: str, tables: list[tuple[str, str, str, list[str], list[tuple[str, list[str]]]]], borders: bool = True) -> bytes:
    """A small report PDF with real, ruled tables the extraction can read (no libraries): a title page, then one table per page.

    Each table is (number, title, units, column headings, [(row label, [values])]); table k is on page k + 1. Used by the
    Report Library's import tests and to seed a sample report in scripts/serve_check.py. `borders=False` leaves the rules
    out (the commonest mistake the template check catches).
    """
    def esc(text: str) -> str:
        """Text made safe inside a PDF string literal."""
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    pages = [f"BT /F1 22 Tf 72 700 Td ({esc(title)}) Tj ET\nBT /F1 12 Tf 72 670 Td (A mock Household Diary Study report) Tj ET"]
    for number, caption, units, columns, rows in tables:
        ops = [f"BT /F1 13 Tf 72 730 Td (Table {esc(number)} {esc(caption)}) Tj ET", f"BT /F1 10 Tf 72 714 Td (({esc(units)})) Tj ET"]
        left, right, top, height = 72.0, 540.0, 690.0, 22.0
        widths = [right - left - 100 * (len(columns) - 1)] + [100.0] * (len(columns) - 1)
        xs = [left]
        for w in widths:
            xs.append(xs[-1] + w)
        n = len(rows) + 1
        bottom = top - n * height
        ops.append("0.6 w")
        for i in range(n + 1 if borders else 0):  # horizontal rules
            y = top - i * height
            ops.append(f"{left:.1f} {y:.1f} m {right:.1f} {y:.1f} l S")
        for x in xs if borders else []:  # vertical rules
            ops.append(f"{x:.1f} {top:.1f} m {x:.1f} {bottom:.1f} l S")
        for r, texts in enumerate([columns] + [[label] + values for label, values in rows]):  # the heading row, then each row
            y = top - r * height - 15
            for c, text in enumerate(texts):
                ops.append(f"BT /F1 10 Tf {xs[c] + 6:.1f} {y:.1f} Td ({esc(str(text))}) Tj ET")
        ops.append(f"BT /F1 9 Tf 72 {bottom - 16:.1f} Td (Source: Mock HDS diary sample.) Tj ET")
        pages.append("\n".join(ops))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for stream in pages:
        objects.append(f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream")
        content = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


SAMPLE_TABLES = [
    ("1.1", "Mail Received by Households", "Billions of Pieces", ["Mail class", "2024", "2025"],
     [("First-Class Mail", ["44.8", "43.1"]), ("Marketing Mail", ["56.0", "54.2"]), ("Periodicals", ["4.2", "4.0"])]),
    ("2.1", "Packages Received per Household", "Pieces per Week", ["Service", "2024", "2025"],
     [("Ground Advantage", ["1.10", "1.16"]), ("Priority Mail", ["0.42", "0.44"])]),
]
