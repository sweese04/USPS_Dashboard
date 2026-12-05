"""Reading a table someone uploads or pastes into an editable grid, and the grid back into cells.

The grid is what the Add data page edits: a title, units and notes, the data
column headers, and rows of (group, row label, values). `detect` works out that
shape from raw spreadsheet cells the way the PDF extraction did for printed
tables (etl/normalize.py):

- single-cell lines above the table are its title, or its units when in
  parentheses; single-cell lines below it are notes ("Source: ...");
- leading header rows hold column labels, possibly several deep; year headers
  are headers even though they look like numbers; a blank header cell takes the
  label to its left (a merged cell);
- leading label columns hold row labels (two columns: group, then row);
- a row with a label and no values starts a group.

A column header ending in a year ("Received | 2025", "FY 2024") is that year's
value; anything else describes the edition's own year.
"""
from __future__ import annotations

import csv
import io
import itertools
import re
import zipfile
from dataclasses import dataclass, field
from typing import Optional

from etl.normalize import parse_value, year_of
from models import changes

MAX_ROWS, MAX_COLS = 2000, 60
# An .xlsx is a zip: refuse ones that unpack far bigger than any real sheet (decompression bombs).
MAX_UNZIPPED, MAX_RATIO, MAX_SHEETS = 200 * 1024 * 1024, 200, 50
NOTE_PREFIXES = ("source", "note", "base", "*", "†", "‡")


@dataclass
class Grid:
    """A table being edited on the Add data page: title, units, notes, column headers and rows."""
    columns: list[str]
    rows: list[dict] = field(default_factory=list)  # {"group": str, "row": str, "values": [str, ...]} aligned with columns
    title: str = ""
    units: str = ""
    notes: str = ""

    # The Add data page's DataTable: one record per row, columns "group", "row", "c0", "c1", ...

    def records(self) -> list[dict]:
        """Rows as DataTable records (columns group, row, c0, c1, ...)."""
        return [{"group": r["group"], "row": r["row"], **{f"c{j}": v for j, v in enumerate(r["values"])}} for r in self.rows]

    @classmethod
    def from_records(cls, records: list[dict], columns: list[str], **meta) -> "Grid":
        """A grid from DataTable records and column labels; empty rows are dropped."""
        rows = [
            {"group": str(r.get("group") or "").strip(), "row": str(r.get("row") or "").strip(),
             "values": [str(r.get(f"c{j}") if r.get(f"c{j}") is not None else "").strip() for j in range(len(columns))]}
            for r in (records if isinstance(records, list) else []) if isinstance(r, dict)
        ]
        return cls(columns=list(columns), rows=[r for r in rows if r["row"] or any(r["values"])], **meta)

    @classmethod
    def from_datatable(cls, records: list[dict], columns: list[dict], **meta) -> "Grid":
        """From a DataTable whose columns may have been renamed, deleted or added (ids stay c<n>). Both come from the browser,
        so anything that isn't a list of dicts (or a column without a text id) is left out."""
        columns = [c for c in columns if isinstance(c, dict) and isinstance(c.get("id"), str)] if isinstance(columns, list) else []
        records = [r for r in records if isinstance(r, dict)] if isinstance(records, list) else []
        data_cols = [c for c in columns if c["id"] not in ("group", "row")]
        renamed = [{"group": r.get("group"), "row": r.get("row"), **{f"c{j}": r.get(c["id"]) for j, c in enumerate(data_cols)}} for r in records]
        return cls.from_records(renamed, [str(c["name"]).strip() or f"Column {j + 1}" for j, c in enumerate(data_cols)], **meta)

    def datatable_columns(self) -> list[dict]:
        """DataTable column specs (data columns can be renamed and deleted)."""
        return [{"name": "Group", "id": "group"}, {"name": "Row", "id": "row"}] + [
            {"name": label, "id": f"c{j}", "renamable": True, "deletable": True} for j, label in enumerate(self.columns)
        ]

    def cells(self) -> list[dict]:
        """The grid as add_table cells (models/changes.py), blanks left out; header years become period years."""
        out = []
        for i, r in enumerate(self.rows, start=1):
            for j, label in enumerate(self.columns, start=1):
                raw = r["values"][j - 1] if j - 1 < len(r["values"]) else ""
                if not raw:
                    continue
                group, year = split_column(label)
                out.append(changes.cell(i, j, r["row"] or f"Row {i}", label, raw, row_group=r["group"] or None,
                                        column_group=group, period_year=year))
        return out


def split_column(label: str) -> tuple[Optional[str], Optional[int]]:
    """'Received | 2025' -> ('Received', 2025); '2025' -> (None, 2025); 'Sent' -> ('Sent', None)."""
    parts = [p.strip() for p in (label or "").split("|") if p.strip()]
    year = year_of(parts[-1]) if parts else None
    rest = parts[:-1] if year is not None else parts
    return (" | ".join(rest) or None), year


# --- reading files --------------------------------------------------------------------


def read_csv(data: bytes) -> list[list[str]]:
    """Rows of a CSV / TSV / semicolon file as text (delimiter sniffed), capped at MAX_ROWS x MAX_COLS."""
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        # islice stops parsing at the cap, instead of reading a huge upload in full and then clipping it.
        return _clip(list(itertools.islice(csv.reader(io.StringIO(text), dialect), MAX_ROWS)))
    except csv.Error as exc:  # e.g. a field longer than csv's limit: report it as an unreadable file
        raise ValueError(f"That file couldn't be read as CSV ({exc}).") from None


def read_excel(data: bytes) -> dict[str, list[list[str]]]:
    """Every sheet's cells as text, numbers written as they'd print (percent formats as '45%')."""
    import openpyxl

    _check_zip(data)
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets = {}
        for sheet in book.worksheets[:MAX_SHEETS]:
            rows = []
            for row in sheet.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS):
                rows.append([_excel_text(c.value, getattr(c, "number_format", "") or "") for c in row])
            sheets[sheet.title] = _clip(rows)
        return sheets
    finally:
        book.close()


def _check_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile:
        raise ValueError("That isn't a valid Excel file.") from None
    if unpacked > MAX_UNZIPPED or unpacked > MAX_RATIO * max(len(data), 1):
        raise ValueError("That Excel file unpacks to far more data than a spreadsheet holds, so it wasn't opened.")


def read_paste(text: str) -> list[list[str]]:
    """Text copied from a spreadsheet (tabs), a CSV, or a printed table (columns two or more spaces apart)."""
    text = (text or "").strip("\n")
    if "\t" in text:
        return _clip([line.split("\t") for line in text.splitlines()])
    if text.count(",") >= text.count("\n"):
        return read_csv(text.encode())
    return _clip([re.split(r"\s{2,}", line.strip()) for line in text.splitlines()])


def read_upload(filename: str, data: bytes) -> dict[str, list[list[str]]]:
    """{sheet name: rows} for an uploaded .csv / .txt / .xlsx file."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        return read_excel(data)
    if name.endswith((".csv", ".txt", ".tsv")):
        return {"Sheet": read_csv(data)}
    raise ValueError("Upload a .csv or .xlsx file (older .xls files: save as .xlsx first).")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _excel_text(value, number_format: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        if "%" in number_format:
            return f"{value * 100:g}%"
        return str(int(value)) if float(value).is_integer() else f"{value:g}"
    return str(value).strip()


def _clip(rows: list[list]) -> list[list[str]]:
    return [[str(c if c is not None else "").strip() for c in row[:MAX_COLS]] for row in rows[:MAX_ROWS]]


# --- finding the table's shape ------------------------------------------------------------


def _valuey(text: str) -> bool:
    """A data value: a number that isn't a year."""
    return bool(text) and parse_value(text)[0] is not None and year_of(text) is None


def detect(raw: list[list[str]]) -> Grid:
    """Work out a table's shape from raw cells (see the module docstring for the rules)."""
    rows = [list(r) for r in raw if any(c.strip() for c in r)]
    if not rows:
        return Grid(columns=[])
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [j for j in range(width) if any(r[j] for r in rows)]
    rows = [[r[j] for j in keep] for r in rows]
    width = len(keep)

    title, units, notes = "", "", []
    while len(rows) > 1 and width > 1 and sum(bool(c) for c in rows[0]) == 1:
        text = next(c for c in rows.pop(0) if c)
        if text.startswith("(") and text.endswith(")"):
            units = text[1:-1].strip()
        elif not title:
            title = text
        else:
            notes.append(text)
    while len(rows) > 1 and sum(bool(c) for c in rows[-1]) == 1 and not any(_valuey(c) for c in rows[-1]):
        text = next(c for c in rows[-1] if c)
        if not text.lower().startswith(NOTE_PREFIXES) and len(text) < 40:
            break
        notes.insert(0, text)
        rows.pop()

    header_count = 0
    while header_count < min(3, len(rows) - 1):
        cells = [c for c in rows[header_count][1:] if c]
        if not cells or sum(_valuey(c) for c in cells) / len(cells) >= 0.5:  # a group row, or data
            break
        header_count += 1

    body = rows[header_count:]
    label_cols = 0
    for j in range(min(2, width - 1)):
        column = [r[j] for r in body if r[j]]
        if column and sum(_valuey(c) for c in column) / len(column) < 0.3:
            label_cols += 1
        else:
            break
    label_cols = max(label_cols, 1) if width > 1 else 0

    columns = _column_labels(rows[:header_count], label_cols, width)
    grid_rows, group = [], ""
    for r in body:
        labels, values = r[:label_cols], r[label_cols:]
        if label_cols == 2:
            group = labels[0] or group
            label = labels[1]
            if not label and not any(values):
                continue
        else:
            label = labels[0] if labels else ""
            if label and not any(values):
                group = label.rstrip(":.")
                continue
            if not label and not any(values):
                continue
        grid_rows.append({"group": group, "row": label, "values": values})
    return Grid(columns=columns, rows=grid_rows, title=title, units=units, notes="\n".join(notes))


def _column_labels(header: list[list[str]], label_cols: int, width: int) -> list[str]:
    n = width - label_cols
    if not header:
        return [f"Column {j + 1}" for j in range(n)]
    filled = []
    for depth, r in enumerate(header):
        row, last = [], ""
        for c in r[label_cols:]:
            if depth < len(header) - 1:
                last = c or last  # a blank upper header cell continues the one to its left (merged cells)
                row.append(last)
            else:
                row.append(c)
        filled.append(row)
    labels = []
    for j in range(n):
        parts = []
        for row in filled:
            if row[j] and row[j] not in parts:
                parts.append(row[j])
        labels.append(" | ".join(parts) or f"Column {j + 1}")
    return labels
