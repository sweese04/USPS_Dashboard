"""The Report Library: PDF reports published into the dashboard for everyone to read.

Two categories:

- annual: the Household Diary Study annual reports. Only root adds one (`publish_annual`). Their tables can be
  extracted into a change request (models/report_import.py), which a reviewer approves like any data change.
- user: reports people publish from their own work (built in the dashboard or uploaded). Anyone with `publish` can
  publish a PDF, straight away: it changes no data, so it isn't held for review. Until a reviewer has read it, it
  carries an "Unreviewed" star, and reviewers see an alert (top bar, and the library's Awaiting review tab).

A published report is a separate, unchangeable copy: the bytes are stored once under their SHA-256
(`<files_dir>/<sha256>.pdf`), so deleting the author's own copy in My files, or the author's account, doesn't touch it,
and nothing can edit it in place. Only PDFs are accepted (checked by their header and by opening them). Removing a
report from the library (its author, an administrator or root) hides it but keeps it; permanently deleting it is for
administrators and root (`manage_library`). Every step is written to the activity log.

Metadata lives in the workspace SQLite file next to the change requests.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from auth.users import User

CATEGORIES = {"annual": "Annual reports", "user": "User reports"}
MAX_PDF = 200 * 1024 * 1024
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
REPORT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,31}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    category       TEXT    NOT NULL,             -- 'annual' | 'user'
    status         TEXT    NOT NULL,             -- 'published' | 'removed'
    title          TEXT    NOT NULL,
    summary        TEXT    NOT NULL DEFAULT '',
    topic          TEXT    NOT NULL DEFAULT '',
    filename       TEXT    NOT NULL,             -- the original file name (a label: the bytes are stored under the sha256)
    sha256         TEXT    NOT NULL,
    size           INTEGER NOT NULL,
    pages          INTEGER,
    fiscal_year    INTEGER,
    report_id      TEXT,                         -- annual: the edition it is ("FY2026"); set when its tables are imported
    author_id      INTEGER NOT NULL,
    author         TEXT    NOT NULL,
    published_at   TEXT    NOT NULL,
    reviewed_by    TEXT,
    reviewed_at    TEXT,
    removed_by     TEXT,
    removed_at     TEXT,
    removed_reason TEXT,
    meta           TEXT    NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS documents_list ON documents (category, status, published_at);
"""


class DocumentError(ValueError):
    """A request the library refuses, with a message fit to show the user."""


@dataclass(frozen=True)
class Document:
    """A published report as stored."""
    id: int
    category: str
    status: str
    title: str
    summary: str
    topic: str
    filename: str
    sha256: str
    size: int
    pages: Optional[int]
    fiscal_year: Optional[int]
    report_id: Optional[str]
    author_id: int
    author: str
    published_at: str
    reviewed_by: Optional[str]
    reviewed_at: Optional[str]
    removed_by: Optional[str]
    removed_at: Optional[str]
    removed_reason: Optional[str]
    meta: dict = field(default_factory=dict)

    @property
    def stored_name(self) -> str:
        """The file's name in the store (what an imported report's `hds_reports.source_file` records)."""
        return f"{self.sha256}.pdf"

    @property
    def reviewed(self) -> bool:
        """Whether a reviewer has read it (annual reports count as reviewed: only root adds them)."""
        return self.category == "annual" or self.reviewed_at is not None

    @property
    def published(self) -> bool:
        """Whether it shows in the library (not removed)."""
        return self.status == "published"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pdf_pages(data: bytes) -> int:
    """How many pages the PDF has; DocumentError if it isn't a PDF that opens."""
    if not data.startswith(b"%PDF-"):
        raise DocumentError("Only PDF files can be published. Export the report as a PDF first, then publish that.")
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(data)
        try:
            return len(doc)
        finally:
            doc.close()
    except Exception as exc:  # noqa: BLE001 (any parse failure means "not a usable PDF")
        raise DocumentError("That file couldn't be opened as a PDF. It may be damaged; try exporting it again.") from exc


class DocumentStore:
    """The Report Library's documents. Thread-safe by construction: each call opens its own short-lived connection."""

    def __init__(self, db_path: str | Path, files_dir: str | Path, audit=None):
        self.path = Path(db_path)
        self.files_dir = Path(files_dir)
        self.audit = audit
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    # --- reading ---------------------------------------------------------------------------

    def get(self, doc_id: Any) -> Optional[Document]:
        """The document with this id (published or removed), or None. `doc_id` may come from a URL."""
        try:
            doc_id = int(doc_id)
        except (TypeError, ValueError):
            return None
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return _doc(row) if row else None

    def list(self, category: Optional[str] = None, *, include_removed: bool = False, unreviewed_only: bool = False) -> list[Document]:
        """Documents, newest first: one category or all; removed ones only when asked (for administrators)."""
        sql, params = "SELECT * FROM documents WHERE 1 = 1", []
        if category:
            sql += " AND category = ?"
            params.append(category)
        if not include_removed:
            sql += " AND status = 'published'"
        if unreviewed_only:
            sql += " AND category = 'user' AND reviewed_at IS NULL AND status = 'published'"
        with closing(self._connect()) as con:
            rows = con.execute(sql + " ORDER BY COALESCE(fiscal_year, 0) DESC, published_at DESC, id DESC", params).fetchall()
        return [_doc(r) for r in rows]

    def unreviewed_count(self) -> int:
        """How many published user reports no reviewer has read yet (the reviewers' alert)."""
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM documents WHERE category = 'user' AND status = 'published' AND reviewed_at IS NULL").fetchone()[0]

    def file(self, doc: Document) -> Optional[Path]:
        """The stored PDF of `doc`, if it's there (names are sha256 hex only, so nothing from outside becomes a path)."""
        if not SHA_RE.fullmatch(doc.sha256 or ""):
            return None
        path = self.files_dir / f"{doc.sha256}.pdf"
        return path if path.is_file() else None

    def file_named(self, name: str) -> Optional[Path]:
        """A stored PDF by its store name ("<sha256>.pdf"), for imported reports' `source_file`; None for anything else."""
        stem = Path(name or "").name
        if not stem.endswith(".pdf") or not SHA_RE.fullmatch(stem[:-4]):
            return None
        path = self.files_dir / stem
        return path if path.is_file() else None

    # --- writing ---------------------------------------------------------------------------

    def publish(self, user: User, data: bytes, *, filename: str, title: str, summary: str = "", topic: str = "",
                category: str = "user", fiscal_year: Optional[int] = None, report_id: Optional[str] = None,
                meta: Optional[dict] = None) -> Document:
        """Publish a PDF. User reports need `publish`; annual reports need `publish_annual`, a year and an edition id."""
        if category not in CATEGORIES:
            raise DocumentError("That isn't a library category.")
        needs = "publish_annual" if category == "annual" else "publish"
        if not user.can(needs):
            self._log("publish report", user, None, outcome="denied", detail={"category": category, "needs": needs})
            raise DocumentError("Only the root account can add annual reports." if category == "annual"
                                else "Your account can't publish reports. Ask an administrator if you need to.")
        title = (title or "").strip()[:200]
        if not title:
            raise DocumentError("Please give the report a title, so readers can find it.")
        if len(data) > MAX_PDF:
            raise DocumentError(f"That PDF is larger than {MAX_PDF // 2**20} MB.")
        pages = pdf_pages(data)
        if category == "annual":
            report_id = (report_id or "").strip()
            if not REPORT_ID_RE.fullmatch(report_id):
                raise DocumentError("Give the edition a short id such as FY2026 (letters, digits, dashes).")
            if not fiscal_year or not 1900 < int(fiscal_year) < 2200:
                raise DocumentError("Give the report's fiscal year, for example 2026.")
            if any(d.report_id == report_id for d in self.list("annual")):
                raise DocumentError(f"An annual report {report_id} is already in the library.")
        sha = hashlib.sha256(data).hexdigest()
        target = self.files_dir / f"{sha}.pdf"
        if not target.exists():  # stored once, whoever publishes the same file
            target.write_bytes(data)
        with closing(self._connect()) as con, con:
            doc_id = con.execute(
                "INSERT INTO documents (category, status, title, summary, topic, filename, sha256, size, pages, fiscal_year, report_id,"
                " author_id, author, published_at, meta) VALUES (?, 'published', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (category, title, (summary or "").strip()[:2000], (topic or "").strip()[:80], Path(filename or "report.pdf").name[:200],
                 sha, len(data), pages, int(fiscal_year) if fiscal_year else None, report_id if category == "annual" else None,
                 user.id, user.username, _now(), json.dumps(meta or {}, default=str)),
            ).lastrowid
        doc = self.get(doc_id)
        self._log("publish report", user, doc, detail={"category": category, "sha256": sha, "pages": pages})
        return doc

    def mark_reviewed(self, user: User, doc_id: Any) -> Document:
        """A reviewer has read the report: the Unreviewed star goes (needs `review`; any reviewer, the author included)."""
        doc = self._require(doc_id)
        if not user.can("review"):
            self._log("mark report reviewed", user, doc, outcome="denied")
            raise DocumentError("Only reviewers can mark a report as reviewed.")
        with closing(self._connect()) as con, con:
            con.execute("UPDATE documents SET reviewed_by = ?, reviewed_at = ? WHERE id = ?", (user.username, _now(), doc.id))
        self._log("mark report reviewed", user, doc)
        return self.get(doc.id)

    def remove(self, user: User, doc_id: Any, reason: str) -> Document:
        """Take a report out of the library (kept, not deleted): its author, or an administrator or root, with a reason."""
        doc = self._require(doc_id)
        if not (doc.author_id == user.id or user.can("manage_library")) or (doc.category == "annual" and not user.can("publish_annual")):
            self._log("remove report", user, doc, outcome="denied")
            raise DocumentError("Only the report's author, an administrator or root can remove it from the library."
                                if doc.category == "user" else "Only the root account can remove an annual report.")
        reason = (reason or "").strip()[:500]
        if not reason:
            raise DocumentError("Please say why it's being removed, so the record explains it.")
        with closing(self._connect()) as con, con:
            con.execute("UPDATE documents SET status = 'removed', removed_by = ?, removed_at = ?, removed_reason = ? WHERE id = ?",
                        (user.username, _now(), reason, doc.id))
        self._log("remove report", user, doc, detail={"reason": reason})
        return self.get(doc.id)

    def restore(self, user: User, doc_id: Any) -> Document:
        """Put a removed report back (administrators and root)."""
        doc = self._require(doc_id)
        if not user.can("manage_library"):
            raise DocumentError("Only an administrator or root can put a removed report back.")
        with closing(self._connect()) as con, con:
            con.execute("UPDATE documents SET status = 'published', removed_by = NULL, removed_at = NULL, removed_reason = NULL WHERE id = ?", (doc.id,))
        self._log("restore report", user, doc)
        return self.get(doc.id)

    def delete(self, user: User, doc_id: Any) -> None:
        """Delete a report for good (administrators and root). Its bytes go too unless another document shares them, or its
        tables were imported into the data (then the file stays, because the data's sources point at it)."""
        doc = self._require(doc_id)
        if not user.can("manage_library") or (doc.category == "annual" and not user.can("publish_annual")):
            self._log("delete report", user, doc, outcome="denied")
            raise DocumentError("Only an administrator or root can delete a report (and only root an annual report).")
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM documents WHERE id = ?", (doc.id,))
            shared = con.execute("SELECT COUNT(*) FROM documents WHERE sha256 = ?", (doc.sha256,)).fetchone()[0]
        kept = bool(shared) or bool(doc.meta.get("imported_request"))
        if not kept and (path := self.file(doc)):
            path.unlink(missing_ok=True)
        self._log("delete report", user, doc, detail={"file_kept": kept})

    def note_import(self, doc_id: int, request_id: int, report_id: str) -> None:
        """Remember that this document's tables were sent for review as a change request (and as which edition)."""
        doc = self._require(doc_id)
        meta = {**doc.meta, "imported_request": request_id, "import_report_id": report_id}
        with closing(self._connect()) as con, con:
            con.execute("UPDATE documents SET meta = ? WHERE id = ?", (json.dumps(meta, default=str), doc.id))

    # --- helpers ---------------------------------------------------------------------------

    def _require(self, doc_id: Any) -> Document:
        doc = self.get(doc_id)
        if doc is None:
            raise DocumentError("That report isn't in the library any more.")
        return doc

    def _log(self, action: str, user: User, doc: Optional[Document], outcome: str = "ok", detail: Optional[dict] = None) -> None:
        if self.audit is not None:
            target = f"{doc.category} {doc.id}: {doc.title}" if doc else ""
            self.audit.record(action, category="report", user=user, target=target, outcome=outcome, detail=detail)


def _doc(row: sqlite3.Row) -> Document:
    data = dict(row)
    data["meta"] = json.loads(data.get("meta") or "{}")
    return Document(**data)
