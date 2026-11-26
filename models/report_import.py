"""Importing a published report's tables: the extraction pipeline, run on demand for a PDF in the Report Library.

The original reports were read by etl/ (now retired as a batch job). This runs the same reader on one published PDF:

1. `extract(path, ...)`: every captioned table, with the PDF pages it's on, normalised exactly as the original load did
   (etl.pdf_tables.extract_tables + etl.normalize.normalize_table, continuation headers and duplicate copies handled
   the same way), plus the issues the reader noticed. Nothing is written anywhere: it's a background job (minutes for
   a long report).
2. `save_extraction`: the result is stored once, gzipped JSON under its SHA-256 (`<imports_dir>/<sha256>.json.gz`), so a
   change request can refer to it without carrying megabytes of values, and nobody can alter it after review starts.
3. `import_op`: an `import_report` operation for a change request: the edition (id, year, title), the PDF it came from
   (its store name and SHA-256, so every imported table's sources point at it), and the extraction's SHA-256.
4. A reviewer approves the request like any data change; `models/changes.py` then writes the report, tables, values and
   issues into a copy of the data, tagged with the change id. Sources show each table's PDF pages from then on.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def extract(path: str | Path, *, report_id: str, fiscal_year: int, title: str = "", source_file: str = "",
            sha256: str = "") -> dict[str, Any]:
    """The report's tables, values and issues, read from its PDF the way the original load read every report."""
    from etl.normalize import header_of, normalize_table, with_header
    from etl.pdf_tables import extract_tables

    extraction = extract_tables(str(path))
    tables, values, issues = [], [], []

    def issue(page, number, kind, detail):
        """Record one thing the reader wasn't sure about (shown on Data Quality once imported)."""
        issues.append({"report_id": report_id, "page": page, "table_number": number, "kind": kind, "detail": str(detail)[:500]})

    for found in extraction.issues:
        issue(found.page, found.table_number, found.kind, found.detail)
    parts: dict[str, list] = {}
    headers: dict = {}
    for table in extraction.tables:
        seen = parts.setdefault(table.table_number, [])
        cells = [[c or "" for c in row] for row in table.rows]
        if any([[c or "" for c in row] for row in prev.rows] == cells for prev in seen):
            issue(table.page, table.table_number, "duplicate_table", "identical to an earlier copy")
            continue
        seen.append(table)
        part = len(seen)
        table_id = f"{report_id}:{table.table_number}" + (f"#{part}" if part > 1 else "")
        trow, vrows, problems = normalize_table(table, table_id=table_id, report_id=report_id, fiscal_year=fiscal_year, part=part)
        if table.continued and trow["header_rows"] == 0 and table.table_number in headers:
            table = with_header(table, headers[table.table_number])
            trow, vrows, problems = normalize_table(table, table_id=table_id, report_id=report_id, fiscal_year=fiscal_year, part=part)
        if trow["header_rows"]:
            headers[table.table_number] = header_of(table, trow["header_rows"])
        tables.append(trow)
        values.extend(vrows)
        for p in problems:
            issue(table.page, table.table_number, "cell", p)
        if not vrows:
            issue(table.page, table.table_number, "no_values", table.title[:80])
    return {
        "report": {"report_id": report_id, "fiscal_year": int(fiscal_year), "title": title or extraction.title or report_id,
                   "source_file": source_file, "page_count": extraction.page_count, "sha256": sha256,
                   "extracted_at": datetime.now().isoformat(timespec="seconds")},
        "tables": tables,
        "values": values,
        "issues": issues,
    }


def save_extraction(result: dict, imports_dir: str | Path) -> str:
    """Store an extraction (once, under its SHA-256); returns the SHA-256 a change request refers to it by."""
    raw = json.dumps(result, default=str, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    folder = Path(imports_dir)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{sha}.json.gz"
    if not target.exists():
        target.write_bytes(gzip.compress(raw))
    return sha


def load_extraction(imports_dir: str | Path, sha: str) -> dict:
    """A stored extraction, checked against its SHA-256 (ValueError if it's missing or has been altered)."""
    if not SHA_RE.fullmatch(sha or ""):
        raise ValueError("That isn't a stored extraction.")
    path = Path(imports_dir) / f"{sha}.json.gz"
    if not path.is_file():
        raise ValueError("The extracted tables for this request are missing from storage, so it can't be published. "
                         "Extract the report again to make a new request.")
    raw = gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("The extracted tables for this request don't match their fingerprint (the file was changed), so they "
                         "can't be published. Extract the report again.")
    return json.loads(raw)


def import_op(result: dict, extraction_sha: str, document_id: Optional[int], category: str) -> dict:
    """An `import_report` change-request operation: the edition, its PDF, the stored extraction and a summary to review."""
    tables = result["tables"]
    by_table: dict[str, int] = {}
    for v in result["values"]:
        if v.get("value") is not None:
            by_table[v["table_id"]] = by_table.get(v["table_id"], 0) + 1
    return {
        "op": "import_report",
        "report": result["report"],
        "extraction": extraction_sha,
        "document_id": document_id,
        "category": category,
        "counts": {"tables": len(tables), "values": sum(by_table.values()), "issues": len(result["issues"])},
        "tables": [{"table_id": t["table_id"], "table_number": t["table_number"], "title": t.get("title") or "",
                    "page_start": t.get("page_start"), "page_end": t.get("page_end"), "values": by_table.get(t["table_id"], 0)}
                   for t in tables],
    }


def run_import(*, doc, path, report_id: str, fiscal_year: int, user, imports_dir, repo, requests, documents) -> dict:
    """The whole pipeline for one Report Library PDF, as a background job: read it, store the extraction, check it, and save
    a draft change request (the person who started it then submits it, and a reviewer approves it like any data change).
    The checks include `table_links.import_checks`: years whose number it changes (newest wins, so they're flagged for the
    reviewer and later listed on Data Quality → Revisions) and tables that look like an older table renamed.

    `doc` is a models.documents.Document, `path` its stored PDF; `requests` a RequestStore (it checks `contribute`).
    Returns {"request_id", "tables", "values", "issues", "revisions", "renamed"} for the page's progress message.
    """
    from models import changes, table_links

    result = extract(path, report_id=report_id, fiscal_year=fiscal_year, title=doc.title, source_file=doc.stored_name, sha256=doc.sha256)
    sha = save_extraction(result, imports_dir)
    op = import_op(result, sha, doc.id, doc.category)
    flags, op["checks"] = table_links.import_checks(repo, result)  # numbers it changes, and tables that look renamed
    problems = [{"message": p.message, "blocking": p.blocking} for p in changes.check(repo, [op])] + flags
    counts = op["counts"]
    request = requests.create(
        user, kind="data", title=f"Import the {report_id} report: {doc.title}"[:200],
        message=(f"Read from “{doc.filename}” in the Report Library ({doc.pages or '?'} pages): {counts['tables']} tables, "
                 f"{counts['values']:,} values. Every table keeps its PDF pages, so its sources link straight to them. "
                 f"The reader flagged {counts['issues']} issue(s); check those tables against the PDF."
                 + (f" It prints a different number for {op['checks']['revisions']:,} year(s) earlier reports also printed; its "
                    "numbers would replace those." if op["checks"]["revisions"] else "")
                 + (f" {len(op['checks']['renamed'])} table(s) look like older tables renamed." if op["checks"]["renamed"] else "")),
        ops=[op], problems=problems, submit=False,
    )
    documents.note_import(doc.id, request.id, report_id)
    return {"request_id": request.id, **counts, "revisions": op["checks"]["revisions"], "renamed": len(op["checks"]["renamed"])}
