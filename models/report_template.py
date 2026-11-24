"""The report template: the format that makes a report's tables extract cleanly, and a check of any PDF against it.

The extraction pipeline (models/report_import.py, built on etl/pdf_tables.py) finds a table by its caption line
("Table 1.1 Title") directly above a grid with drawn borders, takes the units from a bracketed line under the caption,
the column headings from the first row, row names from the first column, a group from a row with only a name, and notes
from the lines under the table that start "Source:" or "Note:". `RULES` says this in plain words; the Word and Excel
templates (dashboard/static/templates/, made by scripts/build_report_template.py) are laid out that way, with the rules
on their first page.

`check_pdf` runs the same extraction on any PDF without saving anything and explains, table by table, what was found
and what to fix, so people can check a report before publishing it or importing its tables.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

# (rule, why it matters to the reader of the template). Shown on the Template tab and on the templates' first page.
RULES = [
    ("Put a caption on the line directly above every table: the word “Table”, a number, then the title, e.g. "
     "“Table 1.1 Mail Received by Households”.", "The caption is how a table is found and numbered."),
    ("Number every table differently (1.1, 1.2, 2.1, …; A-1 for appendices).", "Two tables with one number are treated as one table continuing."),
    ("On the line under the caption, give the units in brackets, e.g. “(Billions of Pieces)” or “(Percent of Households)”.",
     "The units label every number in the table."),
    ("Give the table borders on every cell. The template's tables already have them; don't paste a table as a picture.",
     "The borders are how the cells are read."),
    ("Use the first row for column headings. When a column's values belong to a year, the heading is just the year: “2024”.",
     "Year headings put each value under the right year."),
    ("Use the first column for row names. For a group, add a row with only its name (every other cell empty); the rows "
     "below belong to it until the next group row.", "Groups keep related rows together, such as every way of paying a bill."),
    ("Write one plain number per cell: 44.8, 1,250 or 45%. Leave a cell empty when there's no value; put footnotes in the note, not in the cell.",
     "A cell with words or two numbers can't be read as a value."),
    ("Put notes directly under the table, starting with “Source:” or “Note:”.", "Notes are kept with the table."),
    ("Keep each table on one page (one table per page is easiest).", "A table split across pages may be read as two."),
    ("Save or export the finished report as a PDF from Word, Excel, Google Docs or LibreOffice. Don't scan or print it to an image.",
     "A scanned page is a picture: there's no text to read."),
]

# What each kind of issue the reader reports means for the author, and whether it stops the table being read properly.
ISSUE_HELP = {
    "caption_without_table": ("{table} has a caption, but no table with borders was found under it. Give the table borders on every "
                              "cell and keep it directly below its caption.", True),
    "text_fallback": ("{table} has no borders, so it was read from the spacing of the text, which can shift columns. Add borders "
                      "to every cell.", True),
    "uncaptioned_grid": ("Page {page} has a table without a caption, so it was skipped. Add “Table <number> <title>” on the line "
                         "directly above it (or remove the borders if it isn't a data table).", False),
    "no_values": ("{table} has no numbers that could be read. Check that its cells hold plain numbers.", True),
    "cell": ("{table}: {detail}. Put one plain number in each cell.", False),
    "duplicate_table": ("{table} appears twice with the same contents; only the first copy is used.", False),
    "continuation": ("{table} continues on page {page}. That works, but one table per page is easier to check.", False),
    "page_error": ("Page {page} couldn't be read at all.", True),
}


def check_pdf(path: str | Path) -> dict:
    """Read a PDF the way the import pipeline will and say what it found: every table (number, title, pages, rows, values,
    units) and plain-language problems. Nothing is saved. Returns {"pages", "tables", "problems", "ready"}."""
    from models.report_import import extract

    result = extract(path, report_id="CHECK", fiscal_year=2000)
    values = Counter(v["table_id"] for v in result["values"] if v.get("value") is not None)
    tables = [{
        "table": f"Table {t['table_number']}" + (f" (part {t['part']})" if t.get("part", 1) > 1 else ""),
        "title": t.get("title") or "",
        "pages": f"{t['page_start']}" + (f"–{t['page_end']}" if t.get("page_end") and t["page_end"] != t["page_start"] else ""),
        "rows": max(0, (t.get("n_rows") or 0) - (t.get("header_rows") or 0)),
        "values": values.get(t["table_id"], 0),
        "units": t.get("units") or "",
        "read_from": "borders" if t.get("method") == "lines" else "text spacing",
    } for t in result["tables"]]
    problems = []
    for issue in result["issues"]:
        text, serious = ISSUE_HELP.get(issue["kind"], ("{detail}", False))
        table = f"Table {issue['table_number']}" if issue.get("table_number") else "A table"
        problems.append({"page": issue.get("page"), "message": text.format(table=table, page=issue.get("page") or "?",
                                                                           detail=issue.get("detail") or ""), "serious": serious})
    for t in tables:
        if not t["units"]:
            problems.append({"page": t["pages"], "message": f"{t['table']} has no units line. Add the units in brackets under its "
                                                            "caption, e.g. “(Billions of Pieces)”.", "serious": False})
    serious = any(p["serious"] for p in problems)
    return {"pages": result["report"].get("page_count"), "tables": tables, "problems": problems, "ready": bool(tables) and not serious}


def check_bytes(data: bytes) -> dict:
    """`check_pdf` for a PDF held in memory (an upload, or a file from My files): written to a temporary file that is
    removed afterwards, so nothing is kept. Raises ValueError for something that isn't a PDF that opens."""
    import tempfile

    from models.documents import DocumentError, pdf_pages

    try:
        pdf_pages(data)
    except DocumentError as exc:
        raise ValueError(str(exc)) from exc
    with tempfile.TemporaryDirectory(prefix="cx-check-") as folder:
        path = Path(folder) / "report.pdf"
        path.write_bytes(data)
        return check_pdf(path)


# The downloadable templates (dashboard/static/templates/, made by scripts/build_report_template.py), by the name in their URL.
TEMPLATES = {
    "report": ("HDS-report-template.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "tables": ("HDS-tables-template.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "example": ("HDS-report-example.pdf", "application/pdf"),
}
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "templates"
