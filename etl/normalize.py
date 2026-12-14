"""Turn an extracted table grid into long-form `hds_tables` / `hds_values` records.

Grid layout conventions in the HDS reports:
- leading header rows hold column labels, possibly several levels deep
  ('Letter Size Envelope' over '1987 | 2014 | 2015'), where year headers are
  still headers even though they look numeric;
- leading label columns hold row labels; the rest hold values;
- a body row with a label and no values is a section ('Financial.', 'By Age Group');
- indented rows belong to the nearest less-indented row above them.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Optional

from etl.pdf_tables import ExtractedTable

NULL_TOKENS = {"n/a", "#n/a", "na", "--", "-", "*", "**", "nm", "x", "dk", "nr", "(x)"}
NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")
YEAR_RE = re.compile(r"(?:P?FY\s*)?((?:19[89]|20[0-3])\d)")
FOOTNOTE_RE = re.compile(r"(?<=\d)[*†‡]+$|^[*†‡]+(?=\d)")


def parse_value(text: Optional[str]) -> tuple[Optional[float], Optional[str]]:
    """'1,277' -> 1277.0; '11%' -> (11.0, '%'); '$1.2' -> (1.2, '$'); '.4' -> 0.4; 'N/A' -> None.

    The reports print negatives with a minus sign; parenthesised text such as '(0)'
    or '(1 - 5)' is a category label, not an accounting negative.
    """
    if not text:
        return None, None
    s = text.strip()
    if s.lower() in NULL_TOKENS:
        return None, None
    unit = "%" if "%" in s else "$" if "$" in s else None
    s = FOOTNOTE_RE.sub("", s.replace("%", "").replace("$", "").replace(",", "").strip())
    if not NUMBER_RE.fullmatch(s):
        return None, unit
    return float(s), unit


def is_number(text: Optional[str]) -> bool:
    """Whether the text parses as a value."""
    return parse_value(text)[0] is not None


def year_of(text: Optional[str]) -> Optional[int]:
    """1987 / 'FY 2014' / 'PFY 2003' -> year; anything else (incl. '2014-2024') -> None."""
    m = YEAR_RE.fullmatch((text or "").strip())
    return int(m.group(1)) if m else None


def title_key(title: str) -> str:
    """Normalise a caption for matching the same table across reports."""
    t = title.lower()
    t = re.sub(r"\b(postal )?(fiscal )?(years?|p?fy)\b(?:[\s\d,\-–]|\band\b)*", " ", t)
    t = re.sub(r"\b(19|20)\d\d\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


class _Grid:
    """Rectangular view over a table's rows that resolves merged cells."""

    def __init__(self, table: ExtractedTable):
        self.rows = table.rows
        self.origins = table.origins
        self.ncols = max((len(r) for r in self.rows), default=0)

    def raw(self, r: int, c: int) -> Optional[str]:
        """The cell's text at row `r`, column `c`: None when a merged cell covers it, "" past the end of a short row."""
        row = self.rows[r]
        return row[c] if c < len(row) else ""

    def text(self, r: int, c: int) -> str:
        """Cell text, following a merged cell back to where its text sits."""
        cell = self.raw(r, c)
        if cell is None and (r, c) in self.origins:
            r0, c0 = self.origins[(r, c)]
            cell = self.raw(r0, c0)
        return cell or ""

    def covered(self, r: int, c: int) -> bool:
        """Whether the cell at (`r`, `c`) is covered by a merged cell (no text of its own)."""
        return self.raw(r, c) is None


def _is_header_row(g: _Grid, r: int) -> bool:
    """Column labels: some text beyond the first column, and no numbers other than years."""
    filled = [t for t in (g.text(r, c) for c in range(1, g.ncols)) if t]
    labels = [t for t in filled if t.lower() not in NULL_TOKENS]
    return bool(labels) and all(not is_number(t) or year_of(t) for t in filled)


def _has_values(g: _Grid) -> bool:
    return any(
        is_number(g.text(r, c)) and not year_of(g.text(r, c)) for r in range(len(g.rows)) for c in range(1, g.ncols)
    )


def _header_count(g: _Grid) -> int:
    if not _has_values(g):
        return min(1, len(g.rows) - 1)  # text-only table: first row is the header
    h = 0
    while h < len(g.rows) - 1 and _is_header_row(g, h):
        h += 1
    return h


def _label_columns(g: _Grid, h: int) -> int:
    """Number of leading columns that hold row labels rather than values."""
    n = 1
    for c in range(1, g.ncols - 1):
        filled = [g.text(r, c) for r in range(h, len(g.rows)) if g.text(r, c)]
        if filled and sum(is_number(t) for t in filled) / len(filled) < 0.5:
            n += 1
        else:
            break
    return n


def _column_labels(g: _Grid, header: range, label_cols: int) -> dict[int, tuple[str, str, Optional[int]]]:
    """col -> (full label, label without the year part, year).

    A header cell merged across several columns is a group level ('Letter Size
    Envelope' over its year columns) and is joined with ' | '. A header that only
    wraps onto the next grid row ('Pieces per' / 'Household') is joined with a space.
    """
    labels = {}
    for c in range(label_cols, g.ncols):
        levels: list[str] = []
        new_level = True
        for r in header:
            t = g.text(r, c)
            if not t:
                continue
            origin = g.origins.get((r, c), (r, c))
            if levels and origin != (r, c) and levels[-1].endswith(t):
                continue  # same merged cell seen from a row it also covers
            if new_level or not levels:
                levels.append(t)
            else:
                levels[-1] += ("" if levels[-1].endswith("-") else " ") + t
            new_level = _spans_columns(g, origin)
        years = [y for y in map(year_of, levels) if y]
        group = [p for p in levels if not year_of(p)]
        labels[c] = (" | ".join(levels) or f"column {c}", " | ".join(group), years[-1] if len(years) == 1 else None)
    return labels


def _spans_columns(g: _Grid, origin: tuple[int, int]) -> bool:
    return any(o == origin and pos[1] != origin[1] for pos, o in g.origins.items())


def header_of(table: ExtractedTable, header_rows: int) -> ExtractedTable:
    """A copy of `table` holding only its first `header_rows` rows."""
    return replace(
        table,
        rows=table.rows[:header_rows],
        indents=table.indents[:header_rows],
        origins={k: v for k, v in table.origins.items() if k[0] < header_rows},
    )


def with_header(table: ExtractedTable, header: ExtractedTable) -> ExtractedTable:
    """Prepend `header`'s rows to a continuation part that has none of its own."""
    n = len(header.rows)
    return replace(
        table,
        rows=header.rows + table.rows,
        indents=[0] * n + table.indents,
        origins={**header.origins, **{(r + n, c): (r0 + n, c0) for (r, c), (r0, c0) in table.origins.items()}},
    )


def _panels(g: _Grid, h: int, label_cols: int) -> list[tuple[int, int]]:
    """Column ranges of side-by-side sub-tables sharing one grid.

    Some appendix pages put two stacked tables next to each other (Income / Age /
    Education on the left, Employment / Dwelling / Adults on the right). A column
    after the value columns that is mostly text is the next panel's label column.
    """
    if not _has_values(g):
        return [(0, g.ncols)]
    body = [r for r in range(h, len(g.rows)) if not _is_header_row(g, r)]
    starts = [0]
    for c in range(label_cols + 1, g.ncols):
        if c - starts[-1] <= label_cols:
            continue
        filled = [t for t in (g.raw(r, c) for r in body) if t and t.lower() not in NULL_TOKENS]  # not merged-cell echoes
        text = [t for t in filled if not is_number(t)]
        if len(text) >= 2 and len(text) / len(filled) >= 0.6:
            starts.append(c)
    return list(zip(starts, starts[1:] + [g.ncols]))


def _slice(table: ExtractedTable, start: int, end: int) -> ExtractedTable:
    """Columns [start, end) of a table as a table of its own."""
    return replace(
        table,
        rows=[row[start:end] for row in table.rows],
        origins={
            (r, c - start): (r0, c0 - start)
            for (r, c), (r0, c0) in table.origins.items()
            if start <= c < end and start <= c0 < end
        },
    )


def normalize_table(
    table: ExtractedTable, *, table_id: str, report_id: str, fiscal_year: int, part: int
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Return (hds_tables row, hds_values rows, issue messages)."""
    g = _Grid(table)
    h = _header_count(g)
    panels = _panels(g, h, _label_columns(g, h))

    values: list[dict[str, Any]] = []
    issues: list[str] = []
    for start, end in panels:
        panel = _slice(table, start, end) if len(panels) > 1 else table
        for v in _panel_values(panel, table_id=table_id, report_id=report_id, fiscal_year=fiscal_year, issues=issues):
            v["col_idx"] += start
            values.append(v)

    units = next((s.strip("() ") for s in table.subtitle if s.startswith("(")), None)
    if units is None:
        m = re.search(r"\(([^)]*)\)\s*$", table.title)
        units = m.group(1) if m else None
    table_row = {
        "table_id": table_id,
        "report_id": report_id,
        "table_number": table.table_number,
        "part": part,
        "title": table.title or None,
        "subtitle": " | ".join(table.subtitle) or None,
        "units": units,
        "title_key": title_key(table.title) or None,
        "page_start": table.page,
        "page_end": table.page_end,
        "notes": " ".join(table.notes) or None,
        "method": table.method,
        "n_rows": len(g.rows),
        "n_cols": g.ncols,
        "header_rows": h,
    }
    return table_row, values, issues


def _panel_values(table: ExtractedTable, *, table_id: str, report_id: str, fiscal_year: int, issues: list[str]) -> list[dict[str, Any]]:
    g = _Grid(table)
    h = _header_count(g)
    label_cols = _label_columns(g, h)
    columns = _column_labels(g, range(h), label_cols)
    reheaders = _has_values(g)
    # Stacked tables ('Income' rows, then an 'Age of Head of Household | 1987 | 2014'
    # header and age rows, ...): each header's label names the dimension of its rows.
    stacked = reheaders and any(_is_header_row(g, r) for r in range(h, len(g.rows)))

    values: list[dict[str, Any]] = []
    section: Optional[str] = next((g.text(r, 0) for r in range(h) if g.text(r, 0)), None) if stacked else None
    parents: list[tuple[int, str]] = []  # (indent level, label)

    r = h - 1
    while r + 1 < len(g.rows):
        r += 1
        if reheaders and _is_header_row(g, r):
            # A new header block part-way down ('$20K - $24.9K | $25K - $29.9K ...' over
            # the next set of columns): relabel the columns for the rows below it.
            end = r
            while end + 1 < len(g.rows) and _is_header_row(g, end + 1):
                end += 1
            columns = _column_labels(g, range(r, end + 1), label_cols)
            section = next((g.text(k, 0) for k in range(r, end + 1) if g.text(k, 0)), None)
            parents, r = [], end
            continue
        label = " ".join(t for t in (g.text(r, c) for c in range(label_cols)) if t)
        cells = {c: g.raw(r, c) for c in columns}
        filled = {c: t for c, t in cells.items() if t}
        if not filled:
            if label:
                section = label.rstrip(":. ")
                parents = []
            continue

        level = table.indents[r] if r < len(table.indents) else 0
        while parents and parents[-1][0] >= level:
            parents.pop()
        group = parents[-1][1] if parents else section
        if label and not label.lower().startswith("total"):
            parents.append((level, label))

        for c, text in filled.items():
            # A value merged across several columns gets all of their labels.
            spanned = [c] + [k for k in columns if k > c and g.covered(r, k) and g.origins.get((r, k)) == (r, c)]
            full = " / ".join(dict.fromkeys(columns[k][0] for k in spanned))
            col_group = " / ".join(dict.fromkeys(columns[k][1] for k in spanned if columns[k][1]))
            years = {columns[k][2] for k in spanned}
            value, unit = parse_value(text)
            if value is None and len(NUMBER_RE.findall(text.replace(",", ""))) > 1:
                issues.append(f"multiple numbers in one cell r{r}c{c}: {text[:40]!r}")
            values.append(
                {
                    "table_id": table_id,
                    "report_id": report_id,
                    "fiscal_year": fiscal_year,
                    "row_idx": r,
                    "col_idx": c,
                    "row_group": group,
                    "row_label": label or None,
                    "row_level": level,
                    "column_label": full,
                    "column_group": col_group or None,
                    "period_year": years.pop() if len(years) == 1 else None,
                    "raw_text": text,
                    "value": value,
                    "unit": unit,
                }
            )

    # Years as row labels (e.g. 'Periodical Type by Year') when no column carries one.
    if values and all(v["period_year"] is None for v in values):
        row_years = {v["row_idx"]: year_of(v["row_label"]) for v in values}
        if sum(y is not None for y in row_years.values()) >= 2:
            for v in values:
                v["period_year"] = row_years[v["row_idx"]]
    return values
