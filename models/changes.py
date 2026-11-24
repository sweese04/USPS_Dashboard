"""Change requests' contents: the operations, how they're applied, and the checks before review.

A change request holds a list of operations (plain dicts, stored as JSON):

- add_table         a new table and its cells. `report` names the edition it belongs
                    to (made if new); `source` says where it came from ('manual',
                    'upload:<file>', 'ai:<file>'). Uploads, pasted tables, hand-built
                    tables and "add a year" all produce this.
- set_cell          a corrected value for one existing cell, with the value it had
                    when the change was written (a conflict if it has changed since).
- put_indicator     a Topics graph, new or replacing one with the same id.
- remove_indicator  takes a Topics graph off.
- import_report     a whole report read from its PDF in the Report Library (models/report_import.py): the edition, and
                    a stored extraction (by SHA-256) of every table, value and issue, each table with its PDF pages.

`apply` writes the operations into a copy of the live database (utils/versions.py
handles the copy), tagging every new row with the change id. `check` lists
problems for the author and reviewer to look at; `blocking` ones stop a submit.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

import duckdb

from etl.normalize import NULL_TOKENS, parse_value, title_key
from models import indicators as ind
from models.repository import VALUE_MEASURE, AnalyticsRepository

OP_LABELS = {"add_table": "New table", "set_cell": "Corrected cell", "put_indicator": "Topics graph", "remove_indicator": "Remove graph",
             "import_report": "Imported report"}
OUTLIER_RATIO = 3.0  # a new value this many times above (or below) the last published one is flagged


class ChangeConflict(RuntimeError):
    """The data moved on since the change was written; the reviewer has to send it back."""


@dataclass(frozen=True)
class Problem:
    """Something the author or reviewer should look at; `blocking` ones stop a submit."""
    message: str
    blocking: bool = False


# --- building operations --------------------------------------------------------------


def add_table(*, report_id: str, fiscal_year: int, table_number: str, title: str, cells: list[dict],
              units: str = "", notes: str = "", source: str = "manual", report_title: str = "") -> dict:
    """An add_table operation (see the module docstring)."""
    return {
        "op": "add_table",
        "report": {"report_id": report_id.strip(), "fiscal_year": int(fiscal_year), "title": report_title or f"{report_id.strip()} (added data)"},
        "table": {"table_number": table_number.strip(), "title": title.strip(), "units": units.strip(), "notes": notes.strip()},
        "source": source,
        "cells": cells,
    }


def cell(row_idx: int, col_idx: int, row_label: str, column_label: str, raw: str, *,
         row_group: Optional[str] = None, column_group: Optional[str] = None, period_year: Optional[int] = None) -> dict:
    """One cell of a new table, with its value parsed from the text as printed."""
    value, unit = parse_value(raw)
    return {
        "row_idx": row_idx, "col_idx": col_idx, "row_group": row_group or None, "row_label": row_label,
        "column_label": column_label, "column_group": column_group, "period_year": period_year,
        "raw_text": (raw or "").strip(), "value": value, "unit": unit,
    }


def set_cell(table_id: str, row_idx: int, col_idx: int, old_value: Optional[float], new_raw: str, label: str = "") -> dict:
    """A set_cell operation: a corrected value, with the value the cell had when the correction was written."""
    value, _unit = parse_value(new_raw)
    return {"op": "set_cell", "table_id": table_id, "row_idx": row_idx, "col_idx": col_idx,
            "old_value": old_value, "new_value": value, "new_raw": (new_raw or "").strip(), "label": label}


def put_indicator(indicator: ind.Indicator) -> dict:
    """A put_indicator operation: publish (or replace) a Topics graph."""
    return {"op": "put_indicator", "indicator": indicator.to_dict()}


def remove_indicator(indicator_id: str) -> dict:
    """A remove_indicator operation: take a Topics graph off."""
    return {"op": "remove_indicator", "indicator_id": indicator_id}


def table_id_of(op: dict) -> str:
    """The table id an add_table operation will create ("<report>:<number>")."""
    return f"{op['report']['report_id']}:{op['table']['table_number']}"


# --- describing ------------------------------------------------------------------------


def kind_of(ops: Iterable[dict]) -> str:
    """"data", "graph" or "data + graph", for the request list."""
    kinds = {"graph" if op["op"].endswith("indicator") else "data" for op in ops}  # import_report is data
    return kinds.pop() if len(kinds) == 1 else "data + graph"


def describe(op: dict) -> str:
    """One line describing an operation, for the request page and the version log."""
    if op["op"] == "add_table":
        t, cells = op["table"], op["cells"]
        rows = len({(c["row_group"], c["row_label"]) for c in cells})
        cols = len({c["column_label"] for c in cells})
        return f"New table {table_id_of(op)} “{t['title']}”: {rows} rows × {cols} columns, {sum(c['value'] is not None for c in cells)} values ({op['source']})"
    if op["op"] == "set_cell":
        return f"{op['table_id']} {op['label']}: {_num(op['old_value'])} → {op['new_raw'] or 'blank'}"
    if op["op"] == "put_indicator":
        i = op["indicator"]
        return f"Topics graph “{i['title']}” in {i['topic']} ({len(i['lines'])} lines)"
    if op["op"] == "remove_indicator":
        return f"Remove the Topics graph “{op['indicator_id']}”"
    if op["op"] == "import_report":
        r, n = op["report"], op["counts"]
        return (f"Import the {r['report_id']} report “{r['title']}”: {n['tables']} tables, {n['values']:,} values and {n['issues']} "
                f"issues to review, read from its PDF")
    return op["op"]


def _num(value: Optional[float]) -> str:
    return "blank" if value is None else f"{value:g}"


# --- checking --------------------------------------------------------------------------


def check(repo: AnalyticsRepository, ops: list[dict]) -> list[Problem]:
    """Problems with a request's operations, checked against the published data."""
    if not ops:
        return [Problem("This request doesn't contain any changes yet, so there is nothing to submit.", blocking=True)]
    problems: list[Problem] = []
    existing_tables = set(repo.get_all_tables()["table_id"].to_list())
    published = {i.id for i in ind.catalog(repo)}
    new_ids = Counter(table_id_of(op) for op in ops if op["op"] == "add_table")
    for dup in (t for t, n in new_ids.items() if n > 1):
        problems.append(Problem(f"Two of the new tables both use the number {dup}. Please give one of them a different table number.", blocking=True))
    for op in ops:
        if op["op"] == "add_table":
            problems += _check_table(repo, op, existing_tables)
        elif op["op"] == "set_cell":
            if op["new_raw"] and op["new_value"] is None and op["new_raw"].lower() not in NULL_TOKENS:
                problems.append(Problem(f"{op['table_id']} {op['label']}: “{op['new_raw']}” isn't a number, so it will be stored as text and won't appear on charts."))
        elif op["op"] == "put_indicator":
            problems += _check_indicator(repo, op["indicator"])
        elif op["op"] == "remove_indicator" and op["indicator_id"] not in published:
            problems.append(Problem(f"There is no published graph called “{op['indicator_id']}”, so there is nothing to remove. It may already have been removed.", blocking=True))
        elif op["op"] == "import_report":
            problems += _check_import(repo, op)
    return problems


def _check_import(repo: AnalyticsRepository, op: dict) -> list[Problem]:
    """An imported report needs a new edition id, and at least one table read from its PDF."""
    out, report = [], op["report"]
    if report["report_id"] in set(repo.get_report_documents()["report_id"].to_list()):
        out.append(Problem(f"The edition {report['report_id']} is already published, so this report can't be imported under that id.", blocking=True))
    if not op["counts"]["tables"]:
        out.append(Problem("No tables were found in this PDF, so there is nothing to import. Tables need a caption such as "
                           "\"Table 2.3\" and ruling lines (or clear columns) to be read.", blocking=True))
    if op["counts"]["issues"]:
        out.append(Problem(f"The reader flagged {op['counts']['issues']} issue(s) while reading the PDF (they'll be listed on Data "
                           "Quality). Check the tables they mention against the PDF before approving."))
    return out


def _check_table(repo: AnalyticsRepository, op: dict, existing_tables: set[str]) -> list[Problem]:
    t, r, cells = op["table"], op["report"], op["cells"]
    problems = []
    if not r["report_id"] or not r["fiscal_year"]:
        problems.append(Problem("Please say which report edition and year this data belongs to.", blocking=True))
    if not t["title"] or not t["table_number"]:
        problems.append(Problem("A new table needs both a title and a table number, so it can be found and matched to other reports.", blocking=True))
    if table_id_of(op) in existing_tables:
        problems.append(Problem(f"Table {table_id_of(op)} already exists. Please pick a different table number or report edition.", blocking=True))
    if not any(c["value"] is not None for c in cells):
        problems.append(Problem("The table doesn't contain any numbers, so there would be nothing to chart or compare.", blocking=True))
    percent = "%" in t["units"] or "percent" in t["units"].lower()
    for c in cells:
        where = f"{_series(c)}, {c['column_label']}"
        if c["raw_text"] and c["value"] is None and c["raw_text"].lower() not in NULL_TOKENS:
            problems.append(Problem(f"{where}: “{c['raw_text']}” isn't a number, so it will be kept as text and left off charts."))
        elif c["value"] is not None and (percent or c["unit"] == "%") and not 0 <= c["value"] <= 100:
            problems.append(Problem(f"{where}: {c['value']:g} is outside the range 0 to 100, which is unusual for a percentage. Please check it."))
    problems += _check_against_published(repo, op)
    return problems


def _check_against_published(repo: AnalyticsRepository, op: dict) -> list[Problem]:
    """Years that already have a value, and values far from the last published one, for the same title."""
    key = title_key(op["table"]["title"])
    if key and key not in set(repo.get_title_catalog()["title_key"].to_list()):
        return [Problem("No published table has this exact title, so its rows will start new series of their own. If this data "
                        "continues an existing table, use that table's title instead (see Matches), so its rows join up with the "
                        "earlier years on Topics and Compare.")]
    points = repo.get_points(key) if key else None
    if points is None or points.is_empty():
        return []
    known: dict[tuple, list[tuple[int, float, str]]] = {}
    for series, measure, year, value, report_id in points.iter_rows():
        known.setdefault((series, measure), []).append((year, value, report_id))
    problems, overlaps = [], []
    for c in op["cells"]:
        if c["value"] is None:
            continue
        history = known.get((_series(c), c["column_group"] or VALUE_MEASURE))
        if not history:
            continue
        year = c["period_year"] or op["report"]["fiscal_year"]
        same = next((h for h in history if h[0] == year), None)
        if same:
            overlaps.append(f"{_series(c)} {year} ({same[2]}: {same[1]:g})")
        earlier = [h for h in history if h[0] < year]
        if earlier:
            last_year, last, _ = earlier[-1]
            if last and (abs(c["value"]) > OUTLIER_RATIO * abs(last) or abs(c["value"]) * OUTLIER_RATIO < abs(last)):
                problems.append(Problem(f"{_series(c)}, {c['column_label']}: {c['value']:g} is far from {last:g}, the value published for {last_year}. Please check it isn't a typing or unit mistake."))
    if overlaps:
        shown = "; ".join(overlaps[:5]) + (f"; and {len(overlaps) - 5} more" if len(overlaps) > 5 else "")
        problems.append(Problem(f"Already published for some of these years. Because this edition is newer, its values will replace the published ones on Topics and Compare: {shown}."))
    return problems


def _check_indicator(repo: AnalyticsRepository, data: dict) -> list[Problem]:
    problems = []
    if not data.get("title"):
        problems.append(Problem("The graph needs a title before it can be saved.", blocking=True))
    if data.get("topic") not in ind.TOPICS:
        problems.append(Problem("Please pick the Topics section the graph belongs in.", blocking=True))
    if not data.get("lines"):
        problems.append(Problem("The graph needs at least one line before it can be saved.", blocking=True))
        return problems
    try:
        indicator = ind.Indicator.from_dict(data)
    except TypeError as exc:
        return problems + [Problem(f"The graph's definition couldn't be read, so it can't be saved: {exc}", blocking=True)]
    df = ind.load(repo, indicator)
    empty = [line.name for line in indicator.shown_lines if df.filter(df["line"] == line.name).is_empty()]
    if len(empty) == len(indicator.shown_lines):
        problems.append(Problem("None of the lines has any data, so the graph would be empty. Check the table, measure and row of each line.", blocking=True))
    elif empty:
        problems.append(Problem(f"These lines have no data and won't be drawn: {', '.join(empty)}. Check the table, measure and row they read from."))
    return problems


def _series(c: dict) -> str:
    return f"{c['row_group']} › {c['row_label']}" if c.get("row_group") else c["row_label"]


# --- applying ---------------------------------------------------------------------------


def apply(con: duckdb.DuckDBPyConnection, ops: list[dict], change_id: str, load_extraction=None) -> str:
    """Write `ops` into `con` (a fresh copy of the live data). Returns a one-line summary.

    `load_extraction(sha)` returns a stored report extraction (models/report_import.py), for import_report operations.
    """
    for op in ops:
        if op["op"] == "import_report":
            if load_extraction is None:
                raise ChangeConflict("This request imports a report, but the extracted tables can't be read here.")
            _apply_import(con, op, change_id, load_extraction)
            continue
        {"add_table": _apply_table, "set_cell": _apply_cell, "put_indicator": _apply_indicator,
         "remove_indicator": _apply_removal}[op["op"]](con, op, change_id)
    return "; ".join(describe(op) for op in ops)


def _apply_import(con: duckdb.DuckDBPyConnection, op: dict, change_id: str, load_extraction) -> None:
    """A whole report: its edition, tables (with their PDF pages), values and issues, written as the original load wrote them."""
    import polars as pl

    try:
        data = load_extraction(op["extraction"])
    except ValueError as exc:
        raise ChangeConflict(str(exc)) from exc
    report = data["report"]
    if report["report_id"] != op["report"]["report_id"]:
        raise ChangeConflict("The stored extraction belongs to a different edition than this request.")
    if con.execute("SELECT 1 FROM hds_reports WHERE report_id = ?", [report["report_id"]]).fetchone():
        raise ChangeConflict(f"The edition {report['report_id']} was published since this request was made.")
    con.execute("INSERT INTO hds_reports (report_id, fiscal_year, title, source_file, page_count, sha256, extracted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [report["report_id"], report["fiscal_year"], report.get("title"), report.get("source_file") or "",
                 report.get("page_count"), report.get("sha256") or None, datetime.now()])
    for table, rows, extra in (("hds_tables", data["tables"], {"source": "pdf", "change_id": change_id}),
                               ("hds_values", data["values"], {"change_id": change_id}),
                               ("hds_issues", data["issues"], {})):
        if not rows:
            continue
        frame = pl.DataFrame(rows, infer_schema_length=None).with_columns(*[pl.lit(v).alias(k) for k, v in extra.items()])
        con.register("cx_import_rows", frame.to_arrow())
        try:
            con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM cx_import_rows")  # fixed table names, not input
        finally:
            con.unregister("cx_import_rows")


def _apply_table(con: duckdb.DuckDBPyConnection, op: dict, change_id: str) -> None:
    r, t, cells = op["report"], op["table"], op["cells"]
    table_id = table_id_of(op)
    if con.execute("SELECT 1 FROM hds_tables WHERE table_id = ?", [table_id]).fetchone():
        raise ChangeConflict(f"Table {table_id} was added by someone else while this request was waiting, so it can't be added again.")
    if not con.execute("SELECT 1 FROM hds_reports WHERE report_id = ?", [r["report_id"]]).fetchone():
        con.execute(
            "INSERT INTO hds_reports (report_id, fiscal_year, title, source_file, extracted_at) VALUES (?, ?, ?, ?, ?)",
            [r["report_id"], r["fiscal_year"], r["title"], op["source"], datetime.now()],
        )
    fiscal_year = con.execute("SELECT fiscal_year FROM hds_reports WHERE report_id = ?", [r["report_id"]]).fetchone()[0]
    n_rows = len({c["row_idx"] for c in cells})
    n_cols = len({c["col_idx"] for c in cells})
    con.execute(
        """INSERT INTO hds_tables (table_id, report_id, table_number, part, title, subtitle, units, title_key, notes,
                                   method, n_rows, n_cols, header_rows, source, change_id)
           VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
        [table_id, r["report_id"], t["table_number"], t["title"], f"({t['units']})" if t["units"] else None, t["units"] or None,
         title_key(t["title"]) or None, t["notes"] or None, op["source"].split(":", 1)[0], n_rows, n_cols, op["source"], change_id],
    )
    con.executemany(
        """INSERT INTO hds_values (table_id, report_id, fiscal_year, row_idx, col_idx, row_group, row_label, row_level,
                                   column_label, column_group, period_year, raw_text, value, unit, change_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)""",
        [[table_id, r["report_id"], fiscal_year, c["row_idx"], c["col_idx"], c["row_group"], c["row_label"], c["column_label"],
          c["column_group"], c["period_year"], c["raw_text"], c["value"], c["unit"], change_id] for c in cells],
    )


def _apply_cell(con: duckdb.DuckDBPyConnection, op: dict, change_id: str) -> None:
    key = [op["table_id"], op["row_idx"], op["col_idx"]]
    row = con.execute("SELECT value, raw_text FROM hds_values WHERE table_id = ? AND row_idx = ? AND col_idx = ?", key).fetchone()
    if row is None:
        raise ChangeConflict(f"{op['table_id']} {op['label']} no longer exists in the published data.")
    if not _same(row[0], op["old_value"]):
        raise ChangeConflict(f"{op['table_id']} {op['label']} has been changed to {_num(row[0])} since this correction was written. Please check the new value and write a fresh correction if it is still needed.")
    con.execute("INSERT INTO hds_value_history VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [*key, row[0], row[1], op["new_value"], op["new_raw"], change_id])
    _value, unit = parse_value(op["new_raw"])
    con.execute(
        "UPDATE hds_values SET value = ?, raw_text = ?, unit = COALESCE(?, unit), change_id = ? WHERE table_id = ? AND row_idx = ? AND col_idx = ?",
        [op["new_value"], op["new_raw"], unit, change_id, *key],
    )


def _apply_indicator(con: duckdb.DuckDBPyConnection, op: dict, change_id: str) -> None:
    data = op["indicator"]
    ind.Indicator.from_dict(data)  # refuse a definition the app can't read
    position = con.execute("SELECT position FROM hds_indicators WHERE indicator_id = ? AND position >= 0", [data["id"]]).fetchone()  # not a tombstone's
    if position is None:
        position = con.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM hds_indicators").fetchone()
    con.execute("DELETE FROM hds_indicators WHERE indicator_id = ?", [data["id"]])
    con.execute("INSERT INTO hds_indicators VALUES (?, ?, ?, ?, ?)", [data["id"], position[0], json.dumps(data), change_id, datetime.now()])


def _apply_removal(con: duckdb.DuckDBPyConnection, op: dict, change_id: str) -> None:
    """Take a graph off. A built-in graph leaves a tombstone row, so `indicators.catalog` doesn't add it back from the code."""
    graph_id = op["indicator_id"]
    row = con.execute("SELECT definition FROM hds_indicators WHERE indicator_id = ?", [graph_id]).fetchone()
    gone = json.loads(row[0]).get(ind.REMOVED) if row else graph_id not in ind.BY_ID
    if gone:
        raise ChangeConflict(f"The graph “{graph_id}” has already been removed.")
    con.execute("DELETE FROM hds_indicators WHERE indicator_id = ?", [graph_id])
    if graph_id in ind.BY_ID:
        con.execute("INSERT INTO hds_indicators VALUES (?, ?, ?, ?, ?)", [graph_id, -1, json.dumps(ind.tombstone(graph_id)), change_id, datetime.now()])


def _same(a: Optional[float], b: Optional[float]) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) < 1e-9)


def seed_indicators(con: duckdb.DuckDBPyConnection, change_id: str) -> None:
    """Store the built-in Topics graphs (version 1 of the history)."""
    con.execute("DELETE FROM hds_indicators")
    con.executemany(
        "INSERT INTO hds_indicators VALUES (?, ?, ?, ?, ?)",
        [[i.id, n, json.dumps(i.to_dict()), change_id, datetime.now()] for n, i in enumerate(ind.INDICATORS)],
    )


def record(con: duckdb.DuckDBPyConnection, *, change_id: str, version: int, request_id: Optional[int], title: str,
           message: str, author: str, reviewer: str, submitted_at: Optional[str], summary: str) -> None:
    """Note a published change in hds_changes (one row per published request)."""
    con.execute(
        "INSERT INTO hds_changes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [change_id, version, request_id, title, message, author, reviewer, submitted_at, datetime.now(), summary],
    )
