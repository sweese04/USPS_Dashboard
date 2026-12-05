"""Approving a change request publishes it: a new data version that every user then sees.

`DataService` ties the pieces together for the app:

- the request store (drafts and reviews, models/requests.py),
- the version store (published database files, utils/versions.py),
- the database the app serves, which it switches to each new version.

`sync()` runs before each web request (at most every couple of seconds), so a
version published by another server process, or a rollback, is picked up too.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Optional

from auth.users import User
from models import changes
from models.repository import AnalyticsRepository
from models.requests import Request, RequestError, RequestStore
from utils.db import DuckDBManager
from utils.versions import DataVersions, Version, VersionError

logger = logging.getLogger(__name__)
SYNC_EVERY = 2.0  # seconds between checks of the version pointer


class PublishError(RuntimeError):
    """Approving didn't publish; the request is still waiting for review and the data is unchanged."""


class DataService:
    """The app's view of the data: the live version, the request store, publishing and rolling back."""
    def __init__(self, db: DuckDBManager, versions: DataVersions, requests: RequestStore, repo: AnalyticsRepository, audit=None,
                 imports_dir: Optional[Path] = None):
        self.db, self.versions, self.requests, self.repo = db, versions, requests, repo
        self.audit = audit  # auth.audit.AuditLog, or None
        self.imports_dir = imports_dir  # stored report extractions (models/report_import.py), for import_report requests
        self._checked = 0.0
        self._lock = threading.Lock()

    @property
    def version(self) -> int:
        """The live version number (read from the version pointer, so it sees other processes' changes)."""
        return self.versions.current().number

    def sync(self, force: bool = False) -> None:
        """Switch the database to the live version if another process changed it (checked at most every SYNC_EVERY s)."""
        now = time.monotonic()
        if not force and now - self._checked < SYNC_EVERY:
            return
        self._checked = now
        current = self.versions.current()
        if str(current.path) != self.db.database_path:
            self.db.switch(current.path)

    def approve(self, request_id: int, reviewer: User, comment: str = "") -> Request:
        """Approve and publish a request as a new data version. Raises RequestError or PublishError; the data is untouched on failure.

        Holds the request store's lock throughout, so nobody can reject, withdraw or delete the request while it's published."""
        with self._lock, self.requests.lock:
            request = self.requests.reviewable(request_id, reviewer)
            change_id = f"r{request.id}"

            def write(con, number: int) -> str:
                """Applied to the copy of the live data: the request's operations, then its record in hds_changes."""
                summary = changes.apply(con, request.ops, change_id, load_extraction=self._load_extraction)
                changes.record(
                    con, change_id=change_id, version=number, request_id=request.id, title=request.title, message=request.message,
                    author=request.author, reviewer=reviewer.username, submitted_at=request.submitted_at, summary=summary,
                )
                return summary

            try:
                version = self.versions.publish(write, title=request.title, author=request.author, reviewer=reviewer.username, request_id=request.id)
            except (changes.ChangeConflict, VersionError) as exc:
                self._log("publish request", reviewer, f"request {request.id}", outcome="failed", detail={"error": str(exc)})
                raise PublishError(str(exc)) from exc
            except Exception as exc:  # anything else from applying: report it, keep the live data
                logger.exception("Publishing request %s failed", request.id)
                self._log("publish request", reviewer, f"request {request.id}", outcome="failed", detail={"error": str(exc)})
                raise PublishError(f"Publishing failed: {exc}") from exc
            self.db.switch(version.path)
            self.versions.prune()
            return self.requests.mark_published(request.id, reviewer, comment, version.number)

    def _load_extraction(self, sha: str) -> dict:
        """A stored report extraction for an import_report request (checked against its SHA-256)."""
        from models.report_import import load_extraction

        if self.imports_dir is None:
            raise ValueError("Report imports aren't set up on this server.")
        return load_extraction(self.imports_dir, sha)

    def reject(self, request_id: int, reviewer: User, comment: str) -> Request:
        """Reject a request with the reviewer's comment."""
        return self.requests.reject(request_id, reviewer, comment)

    def rollback(self, number: int, user: User) -> Version:
        """Make an earlier saved version live (root only). Nothing is deleted."""
        before = self.version
        if not user.can("rollback"):
            self._log("roll back data", user, f"version {number}", outcome="denied")
            raise RequestError("Only the root account can roll the data back to a different version.")
        version = self.versions.rollback(number, by=user.username)
        self.db.switch(version.path)
        self._log("roll back data", user, f"version {number}", detail={"from_version": before})
        return version

    def _log(self, action: str, user: User, target: str, outcome: str = "ok", detail: dict | None = None) -> None:
        if self.audit is not None:
            self.audit.record(action, category="data", user=user, target=target, outcome=outcome, detail=detail)

    def history(self) -> list[dict]:
        """Saved versions, newest first, each with what published it."""
        published = {e["version"]: e for e in reversed(self.versions.log()) if e.get("action") == "publish"}
        live = self.version
        rows = []
        for number in sorted(self.versions.numbers(), reverse=True):
            entry = published.get(number, {})
            rows.append({
                "version": number, "live": number == live, "at": entry.get("at", ""), "title": entry.get("title", ""),
                "author": entry.get("author", ""), "reviewer": entry.get("reviewer", ""), "request_id": entry.get("request_id"),
                "summary": entry.get("summary") or "",
            })
        return rows


def start_history(versions: DataVersions) -> Version:
    """Version 1: the extracted data plus the version-history tables and the built-in Topics graphs."""

    def first(con, number: int) -> str:
        """Applied to the copy that becomes version 1: the built-in Topics graphs and the history's first record."""
        changes.seed_indicators(con, changes.ind.SEED_CHANGE)
        summary = f"Start of version history: the PDF extraction, plus {len(changes.ind.INDICATORS)} built-in Topics graphs"
        changes.record(con, change_id=changes.ind.SEED_CHANGE, version=number, request_id=None, title="Start of version history", message="",
                       author="system", reviewer="system", submitted_at=None, summary=summary)
        return summary

    return versions.ensure_started(first, title="Start of version history", author="system", reviewer="system")
