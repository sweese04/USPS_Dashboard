"""Change requests: drafts, submissions and reviews, kept apart from the published data.

Like a pull request: an analyst saves a draft (or submits straight away), a
reviewer who isn't the author approves or rejects it, and approval publishes it
as a new data version (see models/publishing.py). The requests live in a small
SQLite file (WORKSPACE_DB_PATH, default data/workspace.db), so saving a draft
never touches the database the dashboard serves.

    draft ──submit──► submitted ──approve──► published
      ▲                  │  │
      └────withdraw──────┘  └──reject──► rejected   (the author can delete drafts and rejected requests)

Each step changes a request only from the status it expects (`... WHERE status = 'submitted'`), and every step takes
`RequestStore.lock`, which approving holds for the whole publish (models/publishing.py). So two people acting at once can't
leave a request saying "rejected" while its change is live, or withdrawn while it's being published; whoever is second is
told the request has moved on.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from auth.users import User

STATUSES = ("draft", "submitted", "published", "rejected")
STATUS_LABELS = {"draft": "Draft", "submitted": "Waiting for review", "published": "Published", "rejected": "Rejected"}
MOVED_ON = "This request changed while you were looking at it (someone else acted on it first). Refresh the list to see where it is now."

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    kind           TEXT NOT NULL,
    title          TEXT NOT NULL,
    message        TEXT NOT NULL DEFAULT '',
    ops            TEXT NOT NULL,            -- JSON list, see models/changes.py
    problems       TEXT NOT NULL DEFAULT '[]',
    status         TEXT NOT NULL,
    author_id      INTEGER NOT NULL,
    author         TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    submitted_at   TEXT,
    reviewer_id    INTEGER,
    reviewer       TEXT,
    reviewed_at    TEXT,
    review_comment TEXT,
    version        INTEGER
)
"""


class RequestError(ValueError):
    """A step the request's status or the user's account doesn't allow, with a message to show."""


@dataclass(frozen=True)
class Request:
    """A change request as stored, with its operations and saved check results decoded from JSON."""
    id: int
    kind: str
    title: str
    message: str
    ops: list
    problems: list
    status: str
    author_id: int
    author: str
    created_at: str
    updated_at: str
    submitted_at: Optional[str]
    reviewer_id: Optional[int]
    reviewer: Optional[str]
    reviewed_at: Optional[str]
    review_comment: Optional[str]
    version: Optional[int]

    @property
    def status_label(self) -> str:
        """The status as shown to people ("Waiting for review")."""
        return STATUS_LABELS.get(self.status, self.status)


def can_review(user: Optional[User], request: Request) -> Optional[str]:
    """Why `user` may not approve or reject `request`, or None if they may."""
    if user is None or not user.can("review"):
        return "Only reviewers (Reviewer and Root accounts) can approve or reject requests."
    if request.status != "submitted":
        return f"This request is {request.status_label.lower()}, so there is nothing to review."
    if request.author_id == user.id and not user.can("manage_admins"):
        return "You can't review your own request. Another reviewer has to approve or reject it, so every change is checked by a second person."
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RequestStore:
    """The SQLite store of change requests. Every method checks the user may do what it asks, and logs it."""
    def __init__(self, path: str | Path, audit=None):
        self.path = Path(path)
        self.audit = audit  # auth.audit.AuditLog, or None: every change of state is logged
        self.lock = threading.RLock()  # one change of state at a time; DataService.approve holds it while it publishes
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("PRAGMA journal_mode=WAL")  # readers (the Requests page) don't wait on a draft being saved
            con.execute(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _write(self, sql: str, *params) -> int:
        with closing(self._connect()) as con, con:
            return con.execute(sql, params).lastrowid

    def _move(self, sql: str, *params) -> None:
        """Run one status change (its WHERE names the status it expects); RequestError(MOVED_ON) if the request had moved on."""
        with closing(self._connect()) as con, con:
            if con.execute(sql, params).rowcount == 0:
                raise RequestError(MOVED_ON)

    # --- reading -----------------------------------------------------------------

    def get(self, request_id: Optional[int]) -> Optional[Request]:
        """The request with this id, or None (also for an id that isn't a whole number: ids reach here from the browser)."""
        if type(request_id) is not int:
            request_id = int(request_id) if isinstance(request_id, str) and request_id.isdigit() and len(request_id) < 16 else None
        if not request_id or abs(request_id) >= 2**63:
            return None
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
        return _request(row) if row else None

    def list(self, *, status: Optional[str] = None, author_id: Optional[int] = None) -> list[Request]:
        """Requests, most recently updated first, optionally by status and/or author."""
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if author_id is not None:
            where.append("author_id = ?")
            params.append(author_id)
        sql = "SELECT * FROM requests" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY updated_at DESC, id DESC"
        with closing(self._connect()) as con:
            return [_request(r) for r in con.execute(sql, params).fetchall()]

    # --- writing -----------------------------------------------------------------

    def create(self, author: User, *, kind: str, title: str, message: str, ops: list, problems: list, submit: bool) -> Request:
        """Save a new request as a draft, or submit it straight away (refused with blocking problems)."""
        if not author.can("contribute"):
            self._log("save draft", author, "new", outcome="denied", detail={"kind": kind})
            raise RequestError("Your account can't propose changes to the data. Ask an administrator if you need Analyst access.")
        title, message = (title if isinstance(title, str) else ""), (message if isinstance(message, str) else "")  # typed in a page
        if not title.strip():
            raise RequestError("Please give the request a short title that says what it changes.")
        if submit and any(p.get("blocking") for p in problems):
            raise RequestError("Please fix the problems marked \"Must fix\" before submitting. You can save the request as a draft in the meantime.")
        now = _now()
        new_id = self._write(
            "INSERT INTO requests (kind, title, message, ops, problems, status, author_id, author, created_at, updated_at, submitted_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            kind, title.strip(), (message or "").strip(), json.dumps(ops), json.dumps(problems),
            "submitted" if submit else "draft", author.id, author.username, now, now, now if submit else None,
        )
        self._log("submit request" if submit else "save draft", author, new_id, detail={"kind": kind, "title": title.strip(), "changes": len(ops)})
        return self.get(new_id)

    def submit(self, request_id: int, user: User) -> Request:
        """Author: send a draft for review (only while the account may still propose changes)."""
        with self.lock:
            request = self._own(request_id, user, "draft")
            if not user.can("contribute"):  # e.g. an analyst since made an administrator: their old drafts stay drafts
                self._log("submit request", user, request.id, outcome="denied", detail={"reason": "account can't propose changes"})
                raise RequestError("Your account can't propose changes to the data, so this draft can't be submitted. Ask an administrator "
                                   "if you need Analyst access.")
            if any(p.get("blocking") for p in request.problems):
                raise RequestError("This draft has problems marked \"Must fix\", so it can't be submitted. Make the corrections in a new request instead.")
            now = _now()
            self._move("UPDATE requests SET status = 'submitted', submitted_at = ?, updated_at = ? WHERE id = ? AND status = 'draft'",
                       now, now, request.id)
        self._log("submit request", user, request.id, detail={"title": request.title})
        return self.get(request.id)

    def withdraw(self, request_id: int, user: User) -> Request:
        """Author: pull a submitted request back to draft."""
        with self.lock:
            request = self._own(request_id, user, "submitted")
            self._move("UPDATE requests SET status = 'draft', updated_at = ? WHERE id = ? AND status = 'submitted'", _now(), request.id)
        self._log("withdraw request", user, request.id, detail={"title": request.title})
        return self.get(request.id)

    def delete(self, request_id: int, user: User) -> None:
        """Author: delete a draft or rejected request."""
        with self.lock:
            request = self.get(request_id)
            if request is None:
                raise RequestError("That request no longer exists.")
            if request.author_id != user.id:
                self._log("delete request", user, request.id, outcome="denied")
                raise RequestError("Only the person who wrote a request can delete it.")
            if request.status not in ("draft", "rejected"):
                raise RequestError("Only drafts and rejected requests can be deleted. Published changes stay in the history permanently.")
            self._move("DELETE FROM requests WHERE id = ? AND status IN ('draft', 'rejected')", request.id)
        self._log("delete request", user, request.id, detail={"title": request.title})

    def reject(self, request_id: int, reviewer: User, comment: str) -> Request:
        """Reviewer: reject with a comment (required, so the author knows what to fix)."""
        with self.lock:  # never while the same request is being published
            request = self._reviewable(request_id, reviewer)
            if not (comment or "").strip():
                raise RequestError("Please say why you are rejecting it, so the author knows what to fix.")
            now = _now()
            self._move(
                "UPDATE requests SET status = 'rejected', reviewer_id = ?, reviewer = ?, reviewed_at = ?, review_comment = ?, updated_at = ?"
                " WHERE id = ? AND status = 'submitted'",
                reviewer.id, reviewer.username, now, comment.strip(), now, request.id,
            )
        self._log("reject request", reviewer, request.id, detail={"title": request.title, "author": request.author, "comment": comment.strip()[:500]})
        return self.get(request.id)

    def mark_published(self, request_id: int, reviewer: User, comment: str, version: int) -> Request:
        """Record that a request was approved and published as `version` (called by DataService.approve, holding `lock`).
        Unconditional on purpose: the version is live by now, so the request must say so whatever happened meanwhile."""
        now = _now()
        self._write(
            "UPDATE requests SET status = 'published', reviewer_id = ?, reviewer = ?, reviewed_at = ?, review_comment = ?, version = ?, updated_at = ? WHERE id = ?",
            reviewer.id, reviewer.username, now, (comment or "").strip(), version, now, request_id,
        )
        published = self.get(request_id)
        self._log("approve and publish", reviewer, request_id,
                  detail={"title": published.title if published else "", "author": published.author if published else "", "version": version})
        return published

    def reviewable(self, request_id: int, reviewer: User) -> Request:
        """The request, if `reviewer` may approve or reject it now; else RequestError."""
        return self._reviewable(request_id, reviewer)

    def _reviewable(self, request_id: int, reviewer: User) -> Request:
        request = self.get(request_id)
        if request is None:
            raise RequestError("That request no longer exists.")
        reason = can_review(reviewer, request)
        if reason:
            self._log("review request", reviewer, request.id, outcome="denied", detail={"reason": reason})
            raise RequestError(reason)
        return request

    def _own(self, request_id: int, user: User, status: str) -> Request:
        request = self.get(request_id)
        if request is None:
            raise RequestError("That request no longer exists.")
        if request.author_id != user.id:
            self._log("change request", user, request.id, outcome="denied", detail={"reason": "not the author"})
            raise RequestError("Only the person who wrote this request can do that.")
        if request.status != status:
            raise RequestError(f"This request is {request.status_label.lower()}.")
        return request

    def _log(self, action: str, user: User, request_id, outcome: str = "ok", detail: dict | None = None) -> None:
        if self.audit is not None:
            self.audit.record(action, category="data", user=user, target=f"request {request_id}", outcome=outcome, detail=detail)


def _request(row: sqlite3.Row) -> Request:
    data = dict(row)
    data["ops"] = json.loads(data["ops"])
    data["problems"] = json.loads(data["problems"])
    return Request(**data)
