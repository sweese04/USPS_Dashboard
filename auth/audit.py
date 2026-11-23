"""The activity log: every sign-in, page visit and action, for administrators to review.

Events live in their own SQLite file (AUDIT_DB_PATH, default data/audit.db) and
are append-only from the app: nothing in the dashboard edits or deletes them,
except pruning entries older than AUDIT_RETENTION_DAYS.

Each entry carries an HMAC over its fields and the previous entry's HMAC, keyed
with the app's secret key. Changing, inserting or deleting a row in the file
breaks the chain from that point, and `verify()` reports where (MITRE ATT&CK
T1070, Indicator Removal). Someone who also holds the secret key could rebuild
the chain, so ship the log to a separate store too: every entry is also written
to the `cx.audit` Python logger, and `attach_text_log` gives that logger its own
file (AUDIT_TEXT_LOG, default logs/audit.log): appended to, never overwritten when
the app restarts, rotated at midnight and kept for AUDIT_RETENTION_DAYS days.

Who, from where, and which session are filled in from the Flask request when
there is one; background work (the AI assistant's tool calls) passes them in.
Values typed into forms are never recorded, only which control was used, so
passwords can't end up in the log.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import sqlite3
import threading
from contextlib import closing
from logging.handlers import TimedRotatingFileHandler
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("cx.audit")
_text_logs: dict[str, logging.Handler] = {}  # resolved path -> its handler, so building the app twice doesn't double every line
_text_logs_lock = threading.Lock()

CATEGORIES = {
    "auth": "Sign-in",
    "page": "Page visit",
    "ui": "Control used",
    "data": "Data change",
    "admin": "Account admin",
    "ai": "AI",
    "report": "Report",
    "files": "My files",
    "security": "Security",
}
OUTCOMES = ("ok", "denied", "failed")
GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT    NOT NULL,
    user_id    INTEGER,
    username   TEXT    NOT NULL,
    role       TEXT    NOT NULL DEFAULT '',
    category   TEXT    NOT NULL,
    action     TEXT    NOT NULL,
    target     TEXT    NOT NULL DEFAULT '',
    outcome    TEXT    NOT NULL,
    detail     TEXT    NOT NULL DEFAULT '{}',
    ip         TEXT    NOT NULL DEFAULT '',
    user_agent TEXT    NOT NULL DEFAULT '',
    session    TEXT    NOT NULL DEFAULT '',
    prev_hash  TEXT    NOT NULL,
    hash       TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_at ON audit (at);
CREATE INDEX IF NOT EXISTS audit_user ON audit (username, at);
"""
FIELDS = ("at", "user_id", "username", "role", "category", "action", "target", "outcome", "detail", "ip", "user_agent", "session")


@dataclass(frozen=True)
class Origin:
    """Where an action came from; captured from the web request, or carried into background work."""

    ip: str = ""
    user_agent: str = ""
    session: str = ""


@dataclass
class Filters:
    """What the Activity log page asks for; empty fields don't filter."""
    since: Optional[str] = None      # ISO timestamps, inclusive
    until: Optional[str] = None
    username: Optional[str] = None
    category: Optional[str] = None
    outcome: Optional[str] = None
    text: Optional[str] = None       # matched against action, target and detail
    limit: int = 1000


def request_origin() -> Origin:
    """The current web request's address, browser and session, or empty outside a request."""
    try:
        from flask import g, has_request_context, request
    except ImportError:  # pragma: no cover
        return Origin()
    if not has_request_context():
        return Origin()
    return Origin(ip=request.remote_addr or "", user_agent=(request.user_agent.string or "")[:200], session=g.get("session_ref", ""))


def request_user():
    """The signed-in user of the current web request, or None."""
    try:
        from flask import g, has_request_context
    except ImportError:  # pragma: no cover
        return None
    return g.get("user") if has_request_context() else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _one_line(value: Any) -> str:
    """`value` as text with control characters (newlines, tabs, ANSI escapes) shown as \\xNN, for the text log."""
    return _CONTROL_CHARS.sub(lambda m: f"\\x{ord(m.group()):02x}", str(value))


def attach_text_log(path: str | Path, retention_days: int = 365) -> Optional[logging.Handler]:
    """Append every activity-log entry to the text file `path` too: the out-of-band copy of the HMAC-chained table.

    Appended (a restart never truncates it), rotated at midnight into `path.YYYY-MM-DD`, with `retention_days` old files
    kept (0 keeps them all), matching AUDIT_RETENTION_DAYS. Attaching the same path again returns the existing handler.
    Several processes can append to one file; only rotation may fail on Windows while another process holds it open,
    in which case logging carries on in the current file. Returns None (no copy) when `path` is empty.
    """
    if not path:
        return None
    target = Path(path).resolve()
    with _text_logs_lock:
        if str(target) in _text_logs:
            return _text_logs[str(target)]
        target.parent.mkdir(parents=True, exist_ok=True)
        handler = TimedRotatingFileHandler(target, when="midnight", backupCount=max(int(retention_days), 0), encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        handler.setLevel(logging.INFO)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)  # entries are INFO; don't let a quieter root logger (tests, scripts) drop them
        _text_logs[str(target)] = handler
        return handler


class AuditLog:
    """Thread- and process-safe: each write takes SQLite's write lock before reading the last hash."""

    def __init__(self, path: str | Path, key: str | bytes):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._key = key.encode() if isinstance(key, str) else key
        self._lock = threading.Lock()
        with closing(self._connect()) as con, con:
            # Every page visit and control writes an entry; WAL keeps the admin page's reads from blocking them.
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        # isolation_level=None: autocommit, so record() can take the write lock itself with BEGIN IMMEDIATE.
        con = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con

    def _sign(self, prev: str, row: dict) -> str:
        payload = json.dumps([prev] + [row[f] for f in FIELDS], ensure_ascii=False, separators=(",", ":"))
        return hmac.new(self._key, payload.encode(), hashlib.sha256).hexdigest()

    # --- writing ------------------------------------------------------------------

    def record(self, action: str, *, category: str, user=None, username: Optional[str] = None, target: Any = "",
               detail: Optional[dict] = None, outcome: str = "ok", origin: Optional[Origin] = None) -> None:
        """Append one event. Never raises: a logging fault mustn't break what the user is doing."""
        try:
            user = user if user is not None else request_user()
            origin = origin or request_origin()
            row = {
                "at": _now(),
                "user_id": getattr(user, "id", None),
                "username": (username or getattr(user, "username", None) or "anonymous")[:64],
                "role": getattr(user, "role", "") or "",
                "category": category if category in CATEGORIES else "ui",
                "action": str(action)[:120],
                "target": str(target or "")[:300],
                "outcome": outcome if outcome in OUTCOMES else "failed",
                "detail": json.dumps(detail or {}, default=str, ensure_ascii=False)[:4000],
                "ip": origin.ip[:64],
                "user_agent": origin.user_agent[:200],
                "session": origin.session[:16],
            }
            with self._lock, closing(self._connect()) as con:
                con.execute("BEGIN IMMEDIATE")
                try:
                    last = con.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
                    prev = last["hash"] if last else GENESIS
                    con.execute(
                        f"INSERT INTO audit ({', '.join(FIELDS)}, prev_hash, hash) VALUES ({', '.join('?' * (len(FIELDS) + 2))})",
                        [row[f] for f in FIELDS] + [prev, self._sign(prev, row)],
                    )
                    con.execute("COMMIT")
                except BaseException:
                    con.execute("ROLLBACK")
                    raise
            # The text log is the out-of-band copy of this table, so a value holding a newline (a username typed at the
            # login form, a file name) must not be able to forge extra lines in it: control characters are escaped.
            logger.info("%s %s %s/%s %s %s ip=%s", row["outcome"].upper(), _one_line(row["username"]), row["category"],
                        _one_line(row["action"]), _one_line(row["target"]), _one_line(row["detail"]) if row["detail"] != "{}" else "",
                        _one_line(row["ip"]))
        except Exception:
            logging.getLogger(__name__).exception("Couldn't write the activity log")

    def prune(self, days: int) -> int:
        """Remove entries older than `days` (0 keeps everything). The chain is checked from the oldest kept entry."""
        if days <= 0:
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="milliseconds")
        with self._lock, closing(self._connect()) as con:
            removed = con.execute("DELETE FROM audit WHERE at < ?", (cutoff,)).rowcount
        if removed:
            self.record("log pruned", category="security", username="system", detail={"removed": removed, "older_than_days": days})
        return removed

    # --- reading ------------------------------------------------------------------

    def query(self, filters: Optional[Filters] = None) -> list[dict]:
        """Entries matching `filters`, newest first. `text` is matched literally (LIKE wildcards escaped)."""
        f = filters or Filters()
        where, params = ["1 = 1"], []
        if f.since:
            where.append("at >= ?")
            params.append(f.since)
        if f.until:
            where.append("at <= ?")
            params.append(f.until)
        if f.username:
            where.append("username = ? COLLATE NOCASE")
            params.append(f.username)
        if f.category:
            where.append("category = ?")
            params.append(f.category)
        if f.outcome:
            where.append("outcome = ?")
            params.append(f.outcome)
        if f.text:
            where.append("(action LIKE ? ESCAPE '\\' OR target LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\' OR ip LIKE ? ESCAPE '\\')")
            like = "%" + f.text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            params += [like] * 4
        sql = f"SELECT * FROM audit WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?"
        with closing(self._connect()) as con:
            rows = con.execute(sql, params + [max(1, min(int(f.limit), 50_000))]).fetchall()
        return [dict(r) for r in rows]

    def usernames(self) -> list[str]:
        """Every name that appears in the log, for the person filter."""
        with closing(self._connect()) as con:
            return [r[0] for r in con.execute("SELECT DISTINCT username FROM audit ORDER BY username COLLATE NOCASE")]

    def stats(self, since: str) -> dict:
        """Headline counts for the Activity log's KPI tiles, for entries at or after `since` (ISO timestamp)."""
        # One pass over the period (it was five separate scans; the page polls this every 30 s).
        sign_in = "category = 'auth' AND action = 'sign in'"
        with closing(self._connect()) as con:
            row = con.execute(
                f"""SELECT COUNT(*) FILTER (WHERE {sign_in} AND outcome = 'ok'),
                           COUNT(*) FILTER (WHERE {sign_in} AND outcome != 'ok'),
                           COUNT(*) FILTER (WHERE outcome = 'denied'),
                           COUNT(DISTINCT user_id),
                           COUNT(*)
                    FROM audit WHERE at >= ?""",
                (since,),
            ).fetchone()
        return dict(zip(("sign_ins", "failed_sign_ins", "denied", "active_users", "events"), row))

    def verify(self) -> tuple[bool, int, Optional[int]]:
        """(intact, entries checked, id of the first entry that doesn't match)."""
        checked, prev = 0, None
        with closing(self._connect()) as con:
            for row in con.execute("SELECT * FROM audit ORDER BY id"):
                row = dict(row)
                if prev is not None and row["prev_hash"] != prev:
                    return False, checked, row["id"]
                if not hmac.compare_digest(self._sign(row["prev_hash"], row), row["hash"]):
                    return False, checked, row["id"]
                prev, checked = row["hash"], checked + 1
        return True, checked, None
