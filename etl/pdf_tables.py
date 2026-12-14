"""Find captioned tables in a PDF report and return their cells.

The HDS reports draw almost every table as a ruled grid, so the primary path is
pdfplumber's line-based table finder. Each grid is matched to the nearest
`Table <id>` caption above it *within the grid's own horizontal span*, which
keeps two-column layouts (2000s reports) from mixing a table with the prose or
table beside it. Captions with no grid under them fall back to pdfplumber's
whitespace ("text") strategy and are marked `method="text"` for review.

Charts ("Figure ...") are skipped: their numbers are drawn, not tabulated.
"""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from typing import Optional

import pdfplumber
import pypdfium2

# Table ids seen across 2000-2025: 2.3, 1.1a, E.6, A-15, A3-6a, A8-9, A8-13A2, M-9
TABLE_ID = r"(?:[A-Z]{1,2}\d{0,2}[-.]?)?\d+(?:[-.]\d+)?(?:[a-zA-Z]\d?)?"
CAPTION_RE = re.compile(rf"^[\s.\u2022]*(?:Table|TABLE)\s+({TABLE_ID})\s*[:.]?(?:\s+(.*))?$")
CAPTION_ANYWHERE = re.compile(rf"(?:Table|TABLE)\s+{TABLE_ID}")
NOTE_RE = re.compile(r"^\s*(Sources?|Notes?|Base|\*)\b", re.I)
DOT_LEADER = re.compile(r"\.{5,}|…{2,}")

LINE_SETTINGS = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
TEXT_SETTINGS = {"vertical_strategy": "text", "horizontal_strategy": "text", "text_x_tolerance": 2}

CAPTION_SEARCH_HEIGHT = 160  # pt above a grid to look for its caption
SEGMENT_GAP = 12             # pt; a wider gap between words splits a line (column gutter)
NOTE_SEARCH_HEIGHT = 70      # pt below a grid to look for Source/Note lines
INDENT_TOLERANCE = 3         # pt; label offsets closer than this are one indent level


@dataclass
class ExtractedTable:
    """One captioned table read from a PDF page: its number, title, subtitle lines, page, position and grid of cells."""
    table_number: str
    title: str
    subtitle: list[str]
    page: int                       # 1-based
    bbox: tuple[float, float, float, float]
    rows: list[list[Optional[str]]]  # None = covered by a merged cell
    indents: list[int]               # indentation level of each row's first cell
    notes: list[str]
    method: str                      # 'lines' | 'text'
    origins: dict[tuple[int, int], tuple[int, int]] = field(default_factory=dict)  # covered -> merged cell
    continued: bool = False          # uncaptioned grid that continues the previous table
    page_end: int = 0

    def __post_init__(self) -> None:
        self.page_end = self.page_end or self.page


@dataclass
class Issue:
    """Something on a page that needs a person to look at it (an uncaptioned grid, a cell that didn't parse), kept in `hds_issues`."""
    page: int
    kind: str
    detail: str
    table_number: Optional[str] = None


@dataclass
class ExtractionResult:
    """Everything read from one PDF: its tables, the issues found, its page count and its title."""
    tables: list[ExtractedTable] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    page_count: int = 0
    title: str = ""


def scan_pages(path: str) -> tuple[list[int], dict[int, int]]:
    """Fast pdfium pre-pass: 0-based pages mentioning a table caption, and pages whose
    text is printed sideways, mapped to the /Rotate (degrees clockwise) that makes it upright."""
    pages, rotations = [], {}
    pdf = pypdfium2.PdfDocument(path)
    try:
        for i in range(len(pdf)):
            textpage = pdf[i].get_textpage()
            if CAPTION_ANYWHERE.search(textpage.get_text_range().replace("\r\n", "")):  # "Tabl\r\ne A2-36"
                pages.append(i)
            # Character angles are in unrotated page space, so this is the total /Rotate
            # the page needs; pages that already carry it display upright as they are.
            rotation = _sideways(textpage)
            if rotation is not None and rotation != pdf[i].get_rotation():
                rotations[i] = rotation
    finally:
        pdf.close()
    return pages, rotations


def _sideways(textpage) -> Optional[int]:
    """Most common character angle on the page, as the page rotation that undoes it."""
    count = textpage.count_chars()
    if count < 20:
        return None
    angles: dict[int, int] = {}
    for i in range(0, count, max(1, count // 50)):
        angle = round(math.degrees(pypdfium2.raw.FPDFText_GetCharAngle(textpage.raw, i))) % 360
        angles[angle] = angles.get(angle, 0) + 1
    angle, n = max(angles.items(), key=lambda kv: kv[1])
    if n < 0.6 * sum(angles.values()):
        return None
    return (360 - angle) % 360


def _upright_copy(path: str, rotations: dict[int, int]) -> io.BytesIO:
    """In-memory copy of the PDF with sideways pages rotated so their text reads left to right."""
    pdf = pypdfium2.PdfDocument(path)
    try:
        for i, rotation in rotations.items():
            pdf[i].set_rotation(rotation)
        buf = io.BytesIO()
        pdf.save(buf)
    finally:
        pdf.close()
    buf.seek(0)
    return buf


def extract_tables(path: str, pages: Optional[list[int]] = None) -> ExtractionResult:
    """Extract every captioned table from `path` (optionally only the given 0-based pages)."""
    result = ExtractionResult()
    candidates, rotations = scan_pages(path)
    source = _upright_copy(path, rotations) if rotations else path
    with pdfplumber.open(source) as pdf:
        result.page_count = len(pdf.pages)
        result.title = (pdf.metadata or {}).get("Title", "") or ""
        if pages is None:
            # The page after a caption page too: tables run over without repeating the caption.
            pages = sorted({p for c in candidates for p in (c, c + 1) if p < len(pdf.pages)})
        for i in pages:
            page = pdf.pages[i]
            try:
                _extract_page(page, i + 1, result)
            except Exception as exc:  # one bad page shouldn't sink the report
                result.issues.append(Issue(i + 1, "page_error", f"{type(exc).__name__}: {exc}"))
            finally:
                page.flush_cache()
    return result


# -- per page ------------------------------------------------------------------


def _extract_page(page, page_no: int, result: ExtractionResult) -> None:
    words = page.extract_words()
    lines = _segments(words)
    if sum(bool(DOT_LEADER.search(l["text"])) for l in lines) >= 3:
        return  # table of contents / list of tables

    grids = _outer_grids(page.find_tables(_line_settings(page)))
    captions = [c for c in (_caption(l) for l in lines) if c]
    if len(captions) >= 6 and not grids:
        return  # list-of-tables page without dot leaders

    used = set()
    for grid in sorted(grids, key=lambda g: g.bbox[1]):
        cap = _caption_for_grid(grid, grids, lines)
        rows = [[_clean(c) for c in row] for row in grid.extract()]
        if cap:
            number, title, subtitle, cap_top = cap
            used.add((number, round(cap_top)))
            rows, title, subtitle = _strip_caption_rows(rows, number, title, subtitle)
        else:
            number, title, subtitle = "", "", []
        if not rows:
            continue
        table = ExtractedTable(
            table_number=number,
            title=title,
            subtitle=subtitle,
            page=page_no,
            bbox=tuple(grid.bbox),
            rows=rows,
            indents=_row_indents(grid, words)[len(grid.rows) - len(rows):],
            notes=_notes_below(grid.bbox, lines),
            method="lines",
            origins=_span_origins(grid, dropped=len(grid.rows) - len(rows)),
        )
        _compact(grid, table, words)
        if not cap:
            # A wide table split into stacked grids, or one running onto the next page.
            prev = result.tables[-1] if result.tables else None
            if prev and prev.page >= page_no - 1 and _continues(prev, table):
                table.table_number, table.title, table.subtitle = prev.table_number, prev.title, prev.subtitle
                table.continued = True
                result.issues.append(Issue(page_no, "continuation", f"continues page {prev.page}", prev.table_number))
            else:
                text = " ".join(" ".join(c or "" for c in r) for r in rows[:2])[:80]
                result.issues.append(Issue(page_no, "uncaptioned_grid", text))
                continue
        result.tables.append(table)

    for cap in captions:
        number, title, line = cap
        if any(n == number and abs(t - line["top"]) < 3 for n, t in used):
            continue
        if not title or title[:1].islower():
            continue  # prose reference ("Table 4.4 below reports ...")
        if re.search(r"\s\d{1,3}$", title):
            continue  # list-of-tables entry ending in a page number
        if any(n == number and abs(t - line["top"]) < CAPTION_SEARCH_HEIGHT for n, t in used):
            continue
        table = _text_table(page, page_no, number, title, line, lines)
        if table:
            result.tables.append(table)
            result.issues.append(Issue(page_no, "text_fallback", title[:80], number))
        else:
            result.issues.append(Issue(page_no, "caption_without_table", title[:80], number))


def _line_settings(page) -> dict:
    """Line strategy, plus ruling lines pdfplumber would misread.

    pdfplumber calls a line horizontal only when its top and bottom are exactly
    equal; float noise of 1e-5 pt (FY2018 appendix) makes it a zero-length
    vertical edge that gets dropped. Such lines are passed back squared up.
    """
    h, v = [], []
    for line in page.lines:
        if line["top"] != line["bottom"] and abs(line["top"] - line["bottom"]) < 0.5 and line["width"] > 1:
            h.append({**line, "bottom": line["top"], "height": 0})
        elif line["x0"] != line["x1"] and abs(line["x0"] - line["x1"]) < 0.5 and line["height"] > 1:
            v.append({**line, "x1": line["x0"], "width": 0})
    if not h and not v:
        return LINE_SETTINGS
    return {**LINE_SETTINGS, "explicit_horizontal_lines": h, "explicit_vertical_lines": v}


def _width(table: ExtractedTable) -> int:
    return max((len(r) for r in table.rows), default=0)


def _continues(prev: ExtractedTable, table: ExtractedTable) -> bool:
    """Same column layout, same row-label header ('Contents'), or mostly the same row labels."""
    if _width(prev) == _width(table):
        return True
    first = lambda t: (t.rows[0][0] or "").strip().lower() if t.rows and t.rows[0] else ""
    if first(prev) and first(prev) == first(table):
        return True
    labels = lambda t: {(r[0] or "").strip().lower() for r in t.rows if r and r[0]}
    a, b = labels(prev), labels(table)
    return bool(b) and len(a & b) / len(b) > 0.5


def _outer_grids(tables):
    """Drop grids nested inside another grid (merged header cells get detected twice)."""
    def inside(a, b):
        """Whether box `a` lies within box `b` (x0, top, x1, bottom), allowing a point of slack for ruling-line widths."""
        return a[0] >= b[0] - 1 and a[1] >= b[1] - 1 and a[2] <= b[2] + 1 and a[3] <= b[3] + 1
    tables = [t for t in tables if len(t.rows) >= 2 and len(t.rows[0].cells) >= 2]
    return [t for t in tables if not any(o is not t and inside(t.bbox, o.bbox) for o in tables)]


def _caption(line) -> Optional[tuple[str, str, dict]]:
    m = CAPTION_RE.match(line["text"])
    if not m or DOT_LEADER.search(line["text"]):
        return None
    return m.group(1).rstrip(".:"), (m.group(2) or "").strip(), line


def _caption_for_grid(grid, grids, lines):
    """Caption, title and subtitle lines between the nearest `Table X` line and the grid."""
    x0, top, x1, _ = grid.bbox
    region_top = max(0, top - CAPTION_SEARCH_HEIGHT)
    # Don't look past a grid that sits directly above this one.
    for other in grids:
        if other is not grid and other.bbox[3] <= top + 1 and other.bbox[2] > x0 and other.bbox[0] < x1:
            region_top = max(region_top, other.bbox[3])

    above = _lines_over(lines, x0, x1, region_top, top + 1)
    for idx in range(len(above) - 1, -1, -1):
        cap = _caption(above[idx])
        if cap and not cap[1][:1].islower():
            number, rest, line = cap
            follow = [l["text"] for l in above[idx + 1:]]
            title, subtitle = _split_title(([rest] if rest else []) + follow)
            return number, title, subtitle, line["top"]

    # Some tables carry the caption block in their first grid row.
    first_row_bottom = grid.rows[0].bbox[3] if grid.rows else top + 30
    inside = _lines_over(lines, x0, x1, top - 1, first_row_bottom + 1)
    if inside:
        cap = _caption(inside[0])
        if cap:
            follow = [l["text"] for l in inside[1:]]
            title, subtitle = _split_title(([cap[1]] if cap[1] else []) + follow)
            return cap[0], title, subtitle, cap[2]["top"]
    return None


def _segments(words) -> list[dict]:
    """Text lines split at column-gutter-sized gaps, so two-column pages stay apart.

    Each segment is {text, x0, x1, top, bottom}. A caption wider than its grid stays
    one segment (normal word spacing), while prose in the neighbouring column
    becomes a separate segment.
    """
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= 3:
            rows[-1].append(w)
        else:
            rows.append([w])
    segments = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        run = [row[0]]
        for w in row[1:]:
            if w["x0"] - run[-1]["x1"] > SEGMENT_GAP:
                segments.append(_segment(run))
                run = [w]
            else:
                run.append(w)
        segments.append(_segment(run))
    return sorted(segments, key=lambda s: (s["top"], s["x0"]))


def _segment(words) -> dict:
    return {
        "text": " ".join(w["text"] for w in words),
        "x0": words[0]["x0"],
        "x1": max(w["x1"] for w in words),
        "top": min(w["top"] for w in words),
        "bottom": max(w["bottom"] for w in words),
    }


def _lines_over(lines, x0, x1, top, bottom) -> list[dict]:
    """Segments within [top, bottom] that overlap the x-span, joined per text line."""
    picked = [l for l in lines if l["top"] >= top and l["bottom"] <= bottom and l["x1"] > x0 - 25 and l["x0"] < x1 + 25]
    groups: list[list[dict]] = []
    for l in picked:
        if groups and abs(groups[-1][0]["top"] - l["top"]) <= 3:
            groups[-1].append(l)
        else:
            groups.append([l])
    merged = []
    for group in groups:
        group.sort(key=lambda l: l["x0"])  # baselines can differ by a point or two
        merged.append({
            "text": " ".join(l["text"] for l in group),
            "x0": group[0]["x0"],
            "x1": max(l["x1"] for l in group),
            "top": min(l["top"] for l in group),
            "bottom": max(l["bottom"] for l in group),
        })
    return merged


def _split_title(lines: list[str]) -> tuple[str, list[str]]:
    """Title is everything up to the first '(units)' / fiscal-year / sample line."""
    lines = [l.strip() for l in lines if l.strip()]
    for i, line in enumerate(lines):
        if i and (line.startswith("(") or re.match(r"Years? \d{4}", line) or re.search(r"\b(Fiscal Years?|FY \d{4}|PFY)\b", line)):
            return " ".join(lines[:i]), lines[i:]
    return " ".join(lines), []


def _strip_caption_rows(rows, number, title, subtitle):
    """Remove leading grid rows that only repeat the caption/title."""
    while rows:
        text = " ".join(c for c in rows[0] if c).strip()
        if not text:
            rows = rows[1:]
            continue
        m = CAPTION_RE.match(text)
        if m and m.group(1).rstrip(".:") == number:
            if not title:
                title, subtitle = _split_title([m.group(2) or ""])
            rows = rows[1:]
            continue
        if title and text == title:
            rows = rows[1:]
            continue
        break
    return rows, title, subtitle


def _span_origins(grid, dropped: int = 0) -> dict[tuple[int, int], tuple[int, int]]:
    """Map each position covered by a merged cell to the (row, col) where that cell's text sits.

    pdfplumber keys rows by each cell's top edge and columns by its left edge, so a
    merged cell appears once at its top-left position and as None elsewhere.
    `dropped` leading rows were removed as caption rows; indices are shifted to match.
    """
    xs = sorted({c[0] for c in grid.cells})
    ys = sorted({c[1] for c in grid.cells})
    origins = {}
    for r, row in enumerate(grid.rows):
        for c, cell in enumerate(row.cells):
            if cell is not None:
                continue
            px, py = xs[c] + 0.5, ys[r] + 0.5
            for x0, top, x1, bottom in grid.cells:
                if x0 <= px < x1 and top <= py < bottom:
                    r0, c0 = ys.index(top) - dropped, xs.index(x0)
                    if r - dropped >= 0 and r0 >= 0:
                        origins[(r - dropped, c)] = (r0, c0)
                    break
    return origins


def _compact(grid, table: "ExtractedTable", words) -> None:
    """Collapse the empty sliver columns and blank rows that cell shading adds to a grid.

    Shaded cells are often drawn as several rectangles, so pdfplumber sees extra
    column edges and a year header can land one column away from its values.
    Neighbouring columns are merged when they never both hold text in the same row
    *and* their text overlaps horizontally on the page (a centred '2014' header
    overlaps the '124.7' under it, but not the row-label column to its left).
    """
    rows, origins = table.rows, table.origins
    ncols = max((len(r) for r in rows), default=0)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    dropped = len(grid.rows) - len(rows)

    extent: list[Optional[list[float]]] = [None] * ncols
    for r, row in enumerate(grid.rows[dropped:]):
        for c, cell in enumerate(row.cells[:ncols]):
            if cell is None:
                continue
            x0, top, x1, bottom = cell
            for w in words:
                if x0 - 1 <= (w["x0"] + w["x1"]) / 2 <= x1 + 1 and top - 1 <= (w["top"] + w["bottom"]) / 2 <= bottom + 1:
                    e = extent[c]
                    extent[c] = [min(e[0], w["x0"]), max(e[1], w["x1"])] if e else [w["x0"], w["x1"]]

    filled = [{r for r in range(len(rows)) if rows[r][c]} for c in range(ncols)]
    groups: list[list[int]] = []
    g_filled: set[int] = set()
    g_extent: Optional[list[float]] = None
    for c in range(ncols):
        if not filled[c]:
            continue  # empty sliver column
        e = extent[c]
        if (
            groups
            and not (g_filled & filled[c])
            and e and g_extent
            and e[0] <= g_extent[1] + 2 and g_extent[0] <= e[1] + 2
        ):
            groups[-1].append(c)
            g_filled |= filled[c]
            g_extent = [min(g_extent[0], e[0]), max(g_extent[1], e[1])]
        else:
            groups.append([c])
            g_filled, g_extent = set(filled[c]), list(e) if e else None
    new_col = {c: g for g, cols in enumerate(groups) for c in cols}
    # A covered cell in a dropped column belongs to whichever kept column is left of it.
    for c in range(ncols):
        if c not in new_col:
            left = [k for k in range(c) if k in new_col]
            new_col[c] = new_col[left[-1]] if left else 0

    keep = [r for r, row in enumerate(rows) if any(row)]
    new_row = {r: i for i, r in enumerate(keep)}
    out_rows, out_origins = [], {}
    for r in keep:
        out = []
        for g, cols in enumerate(groups):
            texts = [rows[r][c] for c in cols if rows[r][c]]
            if texts:
                out.append(" ".join(texts))
            elif all(rows[r][c] is None for c in cols):
                out.append(None)
            else:
                out.append("")
        out_rows.append(out)
    for (r, c), (r0, c0) in origins.items():
        if r in new_row and r0 in new_row:
            pos, src = (new_row[r], new_col[c]), (new_row[r0], new_col[c0])
            if pos != src and pos[1] < len(groups) and out_rows[pos[0]][pos[1]] is None:
                out_origins[pos] = src
    table.rows, table.origins = out_rows, out_origins
    table.indents = [table.indents[r] for r in keep if r < len(table.indents)]


def _row_indents(grid, words) -> list[int]:
    """Indentation level of each row's first cell, from the first word's offset in the cell."""
    offsets = []
    for row in grid.rows:
        cell = row.cells[0] if row.cells else None
        if cell is None:
            offsets.append(None)
            continue
        x0, top, x1, bottom = cell
        inside = [w["x0"] for w in words if x0 - 1 <= w["x0"] < x1 and top - 1 <= (w["top"] + w["bottom"]) / 2 <= bottom + 1]
        offsets.append(min(inside) - x0 if inside else None)
    # Level = rank of the offset among the distinct indent positions used in this table.
    stops: list[float] = []
    for o in sorted(o for o in offsets if o is not None):
        if not stops or o - stops[-1] > INDENT_TOLERANCE:
            stops.append(o)
    def level(o):
        """The indentation level of a row whose first text starts at x-offset `o`: the deepest indent stop it reaches."""
        return max(i for i, s in enumerate(stops) if o >= s - INDENT_TOLERANCE)
    return [level(o) if o is not None else 0 for o in offsets]


def _notes_below(bbox, lines) -> list[str]:
    x0, _, x1, bottom = bbox
    notes, last_bottom, left = [], bottom, 0.0
    for line in _lines_over(lines, x0, x1, bottom - 1, bottom + NOTE_SEARCH_HEIGHT):
        if not notes:
            if line["top"] - bottom > 20 or not NOTE_RE.match(line["text"]):
                break
            left = line["x0"]
        elif line["top"] - last_bottom > 6 or abs(line["x0"] - left) > 15 or CAPTION_RE.match(line["text"]):
            break  # gap, a line from the neighbouring column, or the next caption
        notes.append(line["text"])
        last_bottom = line["bottom"]
    return notes


# -- whitespace fallback --------------------------------------------------------


def _text_table(page, page_no, number, title, cap_line, lines) -> Optional[ExtractedTable]:
    """Read an unruled table from caption to the next Source/Note line or caption."""
    below = [l for l in lines if l["top"] > cap_line["bottom"] - 1]
    subtitle, start = [], cap_line["bottom"]
    for l in below:
        if l["text"].startswith("(") or re.search(r"\b(Fiscal Years?|PFY)\b", l["text"]):
            subtitle.append(l["text"])
            start = l["bottom"]
        else:
            break
    end, notes = page.height - 50, []
    for l in below:
        if l["top"] <= start:
            continue
        if NOTE_RE.match(l["text"]) or CAPTION_RE.match(l["text"]):
            end = l["top"]
            if NOTE_RE.match(l["text"]):
                notes.append(l["text"])
            break
    if end - start < 20:
        return None
    region = page.crop((0, start, page.width, end))
    rows = region.extract_table(TEXT_SETTINGS) or []
    rows = [[_clean(c) for c in r] for r in rows if any((c or "").strip() for c in r)]
    numeric_rows = sum(any(re.fullmatch(r"[-$(]?[\d.,]+%?\)?", c or "") for c in r[1:]) for r in rows)
    if len(rows) < 2 or numeric_rows < 2:
        return None
    return ExtractedTable(number, title, subtitle, page_no, (0, start, page.width, end), rows, [0] * len(rows), notes, "text")


def _clean(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    text = re.sub(r"\(cid:\d+\)", "", text)  # glyphs with no Unicode mapping (bullets, arrows)
    text = text.replace("\ufffd", "").replace("\u00ad", "").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"-\n(?=\w)", "-", text)  # 'Nonhousehold-to-\nNonhousehold', '2014-\n2024'
    return re.sub(r"\s+", " ", text).strip()
