"""AI reading of messy spreadsheets: find the tables on a sheet and lay each one out as a grid.

For sheets the plain reader (models/tabular.py) can't untangle: several tables
on one sheet, headers spread over merged cells, notes mixed in. The model gets
the sheet as CSV text and returns each table's title, units, column headers and
rows, copying values exactly as written. Nothing is loaded from this directly:
the tables open in the Add data grid for the person to check and correct, and
`ungrounded` lists every value the model returned that doesn't appear on the
sheet, so a made-up number can't slip through quietly.
"""
from __future__ import annotations

import csv
import io

from ai.providers import AIError, Provider
from etl.normalize import parse_value
from models.tabular import Grid

MAX_ROWS, MAX_COLS = 150, 30

SYSTEM = (
    "You extract statistical tables from spreadsheet text for a data team. Copy every label and number exactly as "
    "written on the sheet: never calculate, round, reformat, translate or invent values. If a cell is blank, return an "
    "empty string. Each table's rows must have one value per column header, in order."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "tables": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "units": {"type": "string"},
                    "notes": {"type": "string"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                    "rows": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "group": {"type": "string"},
                                "label": {"type": "string"},
                                "values": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["group", "label", "values"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["title", "units", "notes", "columns", "rows"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["tables"],
    "additionalProperties": False,
}


def prompt(rows: list[list[str]], name: str) -> str:
    """The user message for one sheet: its first rows as CSV, and what to return for each table."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    for row in rows[:MAX_ROWS]:
        writer.writerow(row[:MAX_COLS])
    clipped = " (only the first part is shown)" if len(rows) > MAX_ROWS else ""
    return (
        f"Sheet “{name}”{clipped}, as CSV:\n\n{buf.getvalue()}\n"
        "Find each table on the sheet. For each give: its title (the caption above it, or a short description if none), "
        "its units (e.g. 'Pieces per Household per Week', or empty), notes printed with it (Source/Note lines), "
        "the data column headers (join stacked headers with ' | ', e.g. 'Received | 2025'; put the year last), and its rows. "
        "For each row give the section it sits under as 'group' (empty if none) and its label, then its values."
    )


def scan(provider: Provider, rows: list[list[str]], name: str = "Sheet") -> list[dict]:
    """Tables found on the sheet, as Grid fields plus `ungrounded` (values not on the sheet)."""
    status = provider.status()  # one check: for Ollama each call is an HTTP request
    if not status.ready:
        raise AIError(status.message)
    data = provider.complete_json(SYSTEM, prompt(rows, name), SCHEMA)
    on_sheet = {_norm(c) for row in rows for c in row if c}
    tables = []
    for t in data.get("tables", []):
        columns = [str(c).strip() for c in t.get("columns", [])]
        grid_rows = []
        for r in t.get("rows", []):
            values = [str(v).strip() for v in r.get("values", [])][: len(columns)]
            values += [""] * (len(columns) - len(values))
            grid_rows.append({"group": str(r.get("group", "")).strip(), "row": str(r.get("label", "")).strip(), "values": values})
        grid = Grid(columns=columns, rows=grid_rows, title=str(t.get("title", "")).strip(), units=str(t.get("units", "")).strip(),
                    notes=str(t.get("notes", "")).strip())
        ungrounded = sorted({v for r in grid_rows for v in r["values"] if v and _norm(v) not in on_sheet})
        tables.append({"grid": grid, "ungrounded": ungrounded})
    if not tables:
        raise AIError("The model didn't find a table on the sheet.")
    return tables


def _norm(text: str) -> str:
    """Compare numbers by value ('1,277' and '1277' match), other text by its trimmed lower case."""
    value, unit = parse_value(text)
    return f"{value:g}{unit or ''}" if value is not None else text.strip().lower()
