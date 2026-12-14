"""Sources: which printed tables a view's numbers came from, and the report PDFs they were printed in.

Every number in the dashboard was printed in a table of a Household Diary Study report (or added later through a
reviewed change request). This module answers, for whatever a page is showing:

- `Source`: one printed table: its report, number, title, the PDF pages it's on, the years of the view it supplied,
  and, for tables added through a change request, which request and version instead of PDF pages.
- `series_sources` / `category_sources` / `stitched_sources` / `drawn_sources` / `table_source`: the sources of a Trends
  series, its Category tracker, a Topics graph, a table graph (dashboard/table_graphs.py), or one table.
- `SourceLibrary`: the report PDFs on this server (SOURCE_PDF_DIR, default pdf/). A report's PDF is found only by
  the file name recorded when it was extracted (`hds_reports.source_file`), never by anything a browser sends, and
  its SHA-256 is compared with the one recorded then, so the dashboard can say whether the file is the one the data
  came from. PDFs in the folder that were never extracted are listed too (they can be downloaded, but have no data).

Page numbers are the PDF's own page positions (1 = the first page of the file), which is what a PDF viewer's
"#page=N" opens. Pure Python over the repository; the web route is dashboard/source_docs.py.
"""
from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import polars as pl

from models.repository import AnalyticsRepository, HdsFilters

KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")  # a report id, or "file-<hash>" for a PDF that was never extracted
EXTRA_PREFIX = "file-"
USER_REPORT_PREFIX = "UR-"  # editions imported from user reports in the Report Library ("UR-12"); everything else is an annual report


@dataclass(frozen=True)
class Source:
    """One printed table that supplied some of a view's numbers."""
    table_id: str
    report_id: str
    fiscal_year: int
    table_number: str
    part: int
    title: str
    page_start: Optional[int]
    page_end: Optional[int]
    source_file: str = ""
    years: Optional[tuple[int, int]] = None   # the years of the view this table supplied
    request_id: Optional[int] = None          # set for a table added through a change request (it has no PDF pages)
    version: Optional[int] = None
    origin: str = ""                          # 'pdf' / None: extracted; 'upload:<file>', 'manual', 'ai:<file>': added later

    @property
    def from_pdf(self) -> bool:
        """Whether the table was read from a report's PDF (originally, or imported later from the Report Library through a
        change request), so it has pages to open; tables typed in, uploaded as spreadsheets or corrected don't."""
        return self.page_start is not None and (not self.origin or self.origin == "pdf") and bool(self.source_file)

    @property
    def pages(self) -> str:
        """"page 45" or "pages 45–46" ("" when the table has no PDF pages)."""
        if self.page_start is None:
            return ""
        end = self.page_end if self.page_end and self.page_end != self.page_start else None
        return f"pages {self.page_start}–{end}" if end else f"page {self.page_start}"

    @property
    def label(self) -> str:
        """"Table 2.3" (with its part when a table continues under the same number)."""
        return f"Table {self.table_number}" + (f" (part {self.part})" if self.part and self.part > 1 else "")

    @property
    def year_span(self) -> str:
        """"2019–2024", "2024", or ""."""
        if not self.years:
            return ""
        y0, y1 = self.years
        return str(y0) if y0 == y1 else f"{y0}–{y1}"


def _sources(repo: AnalyticsRepository, spans: dict[str, Optional[tuple[int, int]]]) -> list[Source]:
    """`Source` for each table id, with the years it supplied, oldest years first."""
    df = repo.get_table_sources(list(spans))
    out = []
    for r in df.iter_rows(named=True):
        out.append(Source(
            table_id=r["table_id"], report_id=r["report_id"], fiscal_year=int(r["fiscal_year"]), table_number=str(r["table_number"]),
            part=int(r.get("part") or 1), title=r.get("title") or "", page_start=r.get("page_start"), page_end=r.get("page_end"),
            source_file=r.get("source_file") or "", years=spans.get(r["table_id"]), request_id=r.get("request_id"),
            version=r.get("version"), origin=r.get("source") or "",
        ))
    return sorted(out, key=lambda s: ((s.years or (s.fiscal_year, s.fiscal_year))[0], s.fiscal_year, s.table_id))


def _spans(df: pl.DataFrame) -> dict[str, Optional[tuple[int, int]]]:
    return {r["table_id"]: (int(r["y0"]), int(r["y1"])) for r in df.iter_rows(named=True)}


def series_sources(repo: AnalyticsRepository, title_key: Optional[str], rows: Iterable[str], measure: Optional[str],
                   filters: HdsFilters = HdsFilters(), all_editions: bool = False) -> list[Source]:
    """The tables behind a Trends series (the same values the chart uses)."""
    rows = [str(r) for r in (rows or [])]
    if not (title_key and rows and measure):
        return []
    return _sources(repo, _spans(repo.get_series_tables(title_key, rows, measure, filters, all_editions=all_editions)))


def category_sources(repo: AnalyticsRepository, title_key: Optional[str], measure: Optional[str], filters: HdsFilters = HdsFilters()) -> list[Source]:
    """Every printing of a table in one measure (what the Category tracker forecasts from)."""
    if not (title_key and measure):
        return []
    return _sources(repo, _spans(repo.get_category_tables(title_key, measure, filters)))


def stitched_sources(repo: AnalyticsRepository, df: pl.DataFrame) -> list[Source]:
    """The tables behind a Topics graph: `df` is `indicators.load` output (report_id, table_number, data_year per value), plus
    the tables whose household counts converted older values (`link_hh_table`, models/table_links.py)."""
    if df is None or df.is_empty() or "report_id" not in df.columns or "table_number" not in df.columns:
        return []
    by_table = df.group_by("report_id", "table_number").agg(pl.col("data_year").min().alias("y0"), pl.col("data_year").max().alias("y1"))
    spans_by_pair = {f"{r['report_id']}|{r['table_number']}": (int(r["y0"]), int(r["y1"])) for r in by_table.iter_rows(named=True)}
    tables = repo.get_tables_by_number(list(spans_by_pair))
    spans = {r["table_id"]: spans_by_pair.get(f"{r['report_id']}|{r['table_number']}") for r in tables.iter_rows(named=True)}
    if "link_hh_table" in df.columns:
        used = df.filter(pl.col("link_hh_table").is_not_null())
        if not used.is_empty():
            for r in used.group_by("link_hh_table").agg(pl.col("data_year").min().alias("y0"), pl.col("data_year").max().alias("y1")).iter_rows(named=True):
                spans.setdefault(r["link_hh_table"], (int(r["y0"]), int(r["y1"])))
    return _sources(repo, spans)


def drawn_sources(repo: AnalyticsRepository, df: pl.DataFrame) -> list[Source]:
    """The tables behind a table graph: `df` has a table_id and the year of each value drawn (models.table_shape cells)."""
    if df is None or df.is_empty() or "table_id" not in df.columns:
        return []
    spans = df.group_by("table_id").agg(pl.col("year").min().alias("y0"), pl.col("year").max().alias("y1"))
    return _sources(repo, _spans(spans))


def table_source(repo: AnalyticsRepository, table_id: Optional[str]) -> Optional[Source]:
    """The source of one table (Trends' As printed tab)."""
    found = _sources(repo, {table_id: None}) if table_id else []
    return found[0] if found else None


# --- the report PDFs ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Document:
    """A report PDF the dashboard knows about: an extracted report (by its report id) or a file that was never extracted."""
    key: str                    # the report id, or "file-<hash>" for a PDF that has no data
    report_id: Optional[str]
    fiscal_year: Optional[int]
    title: str
    filename: str
    page_count: Optional[int]
    tables: int
    path: Optional[Path]        # None when the file isn't on this server
    size: int
    status: str                 # "verified" | "changed" | "unverified" (none recorded) | "unchecked" | "missing" | "not extracted"

    @property
    def category(self) -> str:
        """"user" for an edition imported from a user report in the Report Library, else "annual"."""
        return "user" if (self.report_id or "").startswith(USER_REPORT_PREFIX) else "annual"

    @property
    def available(self) -> bool:
        """Whether the PDF can be opened or downloaded from this server."""
        return self.path is not None

    @property
    def status_label(self) -> str:
        """The status in words (shown by the retired Overview page; kept for callers that list PDFs)."""
        return {
            "verified": "Available: the same file the data was extracted from",
            "changed": "Available, but the file differs from the one the data was extracted from",
            "unverified": "Available (no fingerprint was recorded to check it against)",
            "unchecked": "Available",
            "missing": "Not on this server",
            "not extracted": "Available, but its tables were never extracted, so it has no data in the dashboard",
        }[self.status]


class SourceLibrary:
    """The report PDFs in one folder, matched to the reports in the data. Thread-safe; fingerprints are cached per file."""

    def __init__(self, pdf_dir: str | Path, repo: AnalyticsRepository, documents=None):
        self.dir = Path(pdf_dir)
        self.repo = repo
        self.documents_store = documents  # models.documents.DocumentStore: PDFs published (and imported) through the Report Library
        self._hashes: dict[tuple[str, int, int], str] = {}  # (path, size, mtime) -> sha256
        self._lock = threading.Lock()

    def _file(self, name: Optional[str]) -> Optional[Path]:
        """The file `name` (a recorded file name, not browser input) directly inside the folder, if it's a PDF that exists."""
        if not name:
            return None
        path = (self.dir / Path(name).name).resolve()
        try:
            inside = path.parent == self.dir.resolve()
        except OSError:
            return None
        if inside and path.suffix.lower() == ".pdf" and path.is_file():
            return path
        # An edition imported from the Report Library records its PDF's store name ("<sha256>.pdf").
        return self.documents_store.file_named(name) if self.documents_store is not None else None

    def _sha256(self, path: Path) -> str:
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        with self._lock:
            if key in self._hashes:
                return self._hashes[key]
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        with self._lock:
            self._hashes[key] = digest.hexdigest()
        return self._hashes[key]

    @staticmethod
    def _extra_key(name: str) -> str:
        return EXTRA_PREFIX + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]

    def documents(self, verify: bool = True) -> list[Document]:
        """Every extracted report (newest first), then PDFs in the folder that were never extracted. `verify` checks fingerprints."""
        docs, known = [], set()
        for r in self.repo.get_report_documents().iter_rows(named=True):
            path = self._file(r["source_file"])
            known.add((r["source_file"] or "").lower())
            if path is None:
                status = "missing"
            elif not r.get("sha256"):
                status = "unverified"
            elif not verify:
                status = "unchecked"  # fingerprint not computed (cheap listing); documents(verify=True) checks it
            else:
                status = "verified" if self._sha256(path) == r["sha256"] else "changed"
            docs.append(Document(r["report_id"], r["report_id"], r["fiscal_year"], r.get("title") or r["report_id"], r["source_file"] or "",
                                 r.get("page_count"), int(r.get("tables") or 0), path, path.stat().st_size if path else 0, status))
        docs.sort(key=lambda d: (-(d.fiscal_year or 0), d.report_id or ""))
        if self.dir.is_dir():
            for path in sorted(self.dir.glob("*.pdf"), key=lambda p: p.name.lower()):
                if path.name.lower() not in known and path.is_file():
                    docs.append(Document(self._extra_key(path.name), None, None, path.stem.replace("+", " "), path.name, None, 0,
                                         path.resolve(), path.stat().st_size, "not extracted"))
        return docs

    def document(self, key: Optional[str]) -> Optional[Document]:
        """The document with this key (a report id or an extra file's key), or None. `key` may come from a URL: it's
        only ever compared with the keys the library itself made."""
        if not key or not KEY_RE.fullmatch(key):
            return None
        return next((d for d in self.documents(verify=False) if d.key == key), None)

    def available(self) -> set[str]:
        """Keys of the reports whose PDF is on this server (cheap: no fingerprints)."""
        return {d.key for d in self.documents(verify=False) if d.available}
