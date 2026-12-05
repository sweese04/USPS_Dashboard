"""User accounts, stored in SQLite next to the analytics database.

Each account has one role. Roles grant permissions; most build on the one
before, but administrators are IT staff rather than data staff:

- viewer: views the Explore pages (Welcome, Topics, Reports without AI write-ups).
- analyst: also the Analyst workspace and AI write-ups; builds graphs and
  proposes data changes, which a reviewer must approve.
- reviewer: everything an analyst can, plus approving other people's changes
  (never their own).
- admin: IT. Manages viewer, analyst and reviewer accounts and can view every
  page, but doesn't propose or approve data changes.
- root: everything, including making administrator accounts, approving any
  change and rolling the data back to an earlier version.

DuckDB stays read-only while the app runs, so accounts live in their own small
SQLite file (USERS_DB_PATH, default data/users.db). Passwords are stored as
Werkzeug hashes, never in plain text.

Command line (works while the app is running):

    python -m auth.users list
    python -m auth.users create <username> --role root
    python -m auth.users passwd <username>
    python -m auth.users role <username> analyst
    python -m auth.users disable <username>      # or enable
    python -m auth.users delete <username>
    python -m auth.users unlock <username>       # lift an AI-safeguard lock (e.g. when the only root account is locked)
    python -m auth.users link <username> <google-email>     # sign in with that Google account
    python -m auth.users create <username> --role root --email <google-email> --google-only

Google sign-in (auth/google.py, dashboard/google_auth.py) links an account to a Google
account by `email` (set by an administrator) and then by Google's stable account id
(`google_sub`, recorded on the first Google sign-in). "Google-only" accounts get an
unusable random password, so they can only sign in through Google.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from werkzeug.security import check_password_hash, generate_password_hash

ROLES = ("viewer", "analyst", "reviewer", "admin", "root")
ROLE_LABELS = {"viewer": "Viewer", "analyst": "Analyst", "reviewer": "Reviewer", "admin": "Administrator", "root": "Root"}
ROLE_HINTS = {
    "viewer": "Can read the Explore pages, such as Topics and Reports, and keep their own files. Viewers can't use AI write-ups or change data.",
    "analyst": "Everything a viewer can, plus the Analyst workspace pages and AI write-ups. Analysts can build graphs and propose data "
               "changes, which a reviewer must approve.",
    "reviewer": "Everything an analyst can, plus approving or rejecting other people's change requests.",
    "admin": "For IT staff: manages viewer, analyst and reviewer accounts, reads the activity log and can view every page, but doesn't "
             "change the data.",
    "root": "Everything, including managing administrator accounts, approving any change and rolling the data back to an earlier version.",
}
_STAFF = frozenset({"analyst", "reviewer", "admin", "root"})
# What each role may do. Pages and callbacks ask for a permission, never a role.
PERMISSIONS = {
    "explore": frozenset(ROLES),
    "workspace": _STAFF,                                   # the Analyst workspace pages
    "ai": _STAFF,                                          # AI write-ups and the full assistant (page and pop-up)
    "explain": frozenset(ROLES),                           # the guarded "explain this graph" pop-up (no tools, a Topics graph only)
    "contribute": frozenset({"analyst", "reviewer", "root"}),  # build graphs, propose data changes
    "review": frozenset({"reviewer", "root"}),             # approve or reject other people's requests
    "manage_users": frozenset({"admin", "root"}),
    "manage_admins": frozenset({"root"}),                  # make, change or remove admin and root accounts
    "rollback": frozenset({"root"}),                       # switch the published data to an earlier version
    "audit": frozenset({"admin", "root"}),                 # read the activity log and end other people's sessions
    "publish": frozenset(ROLES),                           # publish a PDF to the Report Library's user reports (no review needed)
    "publish_annual": frozenset({"root"}),                 # add a report to the Report Library's annual reports
    "manage_library": frozenset({"admin", "root"}),        # remove or delete any published report; review and delete GraveYard files
}
PERMISSION_LABELS = {
    "explore": "any signed-in account", "workspace": "an Analyst, Reviewer, Administrator or Root account",
    "ai": "an Analyst, Reviewer, Administrator or Root account", "explain": "any signed-in account",
    "contribute": "an Analyst, Reviewer or Root account",
    "review": "a Reviewer or Root account", "manage_users": "an Administrator or Root account",
    "manage_admins": "the Root account", "rollback": "the Root account",
    "audit": "an Administrator or Root account",
    "publish": "any signed-in account", "publish_annual": "the Root account", "manage_library": "an Administrator or Root account",
}
# The system account that holds the files of deleted accounts (models/library.py:transfer_to_graveyard). It can never sign in,
# doesn't count as a person, and only administrators reach its files (Users page, GraveYard tab).
GRAVEYARD_USERNAME = "graveyard"
MIN_PASSWORD = 10
SESSION_KEEP_DAYS = 30  # ended sessions (address, browser) are deleted after this many days
# Passwords attackers try first (MITRE ATT&CK T1110, Brute Force); compared ignoring case and digits/symbols at the ends.
COMMON_PASSWORDS = frozenset("""
password passw0rd letmein welcome qwerty qwertyuiop asdfghjkl iloveyou admin administrator root changeme default
secret dragon monkey football baseball sunshine princess trustno1 starwars whatever master shadow superman batman
abc123 abcdef abcdefgh abcdefghij 123456 1234567 12345678 123456789 1234567890 0987654321 111111 000000 654321
challengex dashboard analytics usps postoffice postal
""".split())
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT    PRIMARY KEY,        -- SHA-256 of the token in the cookie; the token itself is never stored
    user_id     INTEGER NOT NULL,
    created_at  TEXT    NOT NULL,
    last_seen   TEXT    NOT NULL,
    expires_at  TEXT    NOT NULL,
    ip          TEXT    NOT NULL DEFAULT '',
    user_agent  TEXT    NOT NULL DEFAULT '',
    ended_at    TEXT,
    end_reason  TEXT
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id, ended_at);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT    NOT NULL DEFAULT '',
    role          TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    session_key   TEXT    NOT NULL,
    created_at    TEXT    NOT NULL,
    last_login    TEXT
)
"""


class UserError(ValueError):
    """A request the store refuses, with a message fit to show the user."""


@dataclass(frozen=True)
class User:
    """An account as stored (never with its password hash). `can()` is how code asks about permissions."""
    id: int
    username: str
    display_name: str
    role: str
    active: bool
    session_key: str  # changes on password reset or disable, which signs out every session
    created_at: str
    last_login: Optional[str]
    email: Optional[str] = None       # the Google account (verified email) allowed to sign in as this account
    google_linked: bool = False       # whether a Google sign-in has happened and pinned Google's account id
    locked_at: Optional[str] = None   # set when the AI safeguard locked the account (see `lock`); an administrator unlocks it
    lock_evidence: Optional[dict] = None  # why: the exact text that tried to instruct the AI, where it came from, the user's request

    @property
    def locked(self) -> bool:
        """Whether the account is locked pending an administrator's review (it can't sign in or do anything)."""
        return self.locked_at is not None

    @property
    def name(self) -> str:
        """Display name, or the username when there's none."""
        return self.display_name or self.username

    @property
    def role_label(self) -> str:
        """The role as shown to people ("Administrator")."""
        return ROLE_LABELS.get(self.role, self.role)

    def can(self, permission: str) -> bool:
        """Whether this account may do `permission` (disabled and locked accounts may do nothing)."""
        return self.active and not self.locked and role_can(self.role, permission)


def is_system(user: Optional[User]) -> bool:
    """Whether `user` is the GraveYard system account (not a person: never shown as an account, never changed)."""
    return bool(user) and user.username.lower() == GRAVEYARD_USERNAME


def role_can(role: str, permission: str) -> bool:
    """Whether `role` grants `permission` (see PERMISSIONS)."""
    return role in PERMISSIONS.get(permission, ())


def assignable_roles(manager: Optional[User]) -> tuple[str, ...]:
    """The roles `manager` may give (or take away): root any, administrators the data roles."""
    if manager is None or not manager.can("manage_users"):
        return ()
    if manager.can("manage_admins"):
        return ROLES
    return ("viewer", "analyst", "reviewer")


def check_password_rules(password: Optional[str], username: str = "") -> None:
    """Raise UserError unless `password` is long enough, not common or repetitive, and doesn't contain the username."""
    if not password or len(password) < MIN_PASSWORD:
        raise UserError(f"Passwords need to be at least {MIN_PASSWORD} characters long. A short phrase you can remember works well.")
    if len(password) > 256:
        raise UserError("Passwords can be at most 256 characters long.")
    core = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", password.lower())
    if password.lower() in COMMON_PASSWORDS or core in COMMON_PASSWORDS or len(set(password)) < 4:
        raise UserError("That password is too easy to guess. Please pick a longer phrase that isn't a commonly used password.")
    if username and len(username) >= 3 and username.lower() in password.lower():
        raise UserError("The password can't contain the username, because that makes it much easier to guess.")


@dataclass(frozen=True)
class Session:
    """A sign-in as stored: who, when, from where. `ref` is the short form shown in the activity log."""
    id: str          # SHA-256 of the cookie token
    user_id: int
    username: str
    role: str
    created_at: str
    last_seen: str
    expires_at: str
    ip: str
    user_agent: str

    @property
    def ref(self) -> str:
        """A short reference for the activity log; can't be used to sign in."""
        return self.id[:12]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserStore:
    """Thread-safe by construction: every call opens its own short-lived connection."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            # WAL lets the per-request session reads run alongside writes (sign-ins, last_seen
            # touches) instead of queueing behind them. The setting is stored in the file.
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
            _migrate(con)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _one(self, sql: str, *params) -> Optional[User]:
        with closing(self._connect()) as con:
            row = con.execute(sql, params).fetchone()
        return _user(row) if row else None

    def _write(self, sql: str, *params) -> int:
        with closing(self._connect()) as con, con:
            return con.execute(sql, params).rowcount

    # --- reads ---------------------------------------------------------------

    def count(self) -> int:
        """How many people's accounts exist (0 means first run: /login sends people to /setup). GraveYard isn't counted."""
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM users WHERE username != ? COLLATE NOCASE", (GRAVEYARD_USERNAME,)).fetchone()[0]

    def get(self, user_id: int) -> Optional[User]:
        """The account with this id, or None."""
        if type(user_id) is not int:  # ids come from sessions and pages; anything else (a hand-made request's junk) is no account
            user_id = int(user_id) if isinstance(user_id, str) and user_id.isdigit() and len(user_id) < 16 else None
        return self._one("SELECT * FROM users WHERE id = ?", user_id) if user_id is not None and abs(user_id) < 2**63 else None

    def find(self, username: str) -> Optional[User]:
        """The account with this username (case-insensitive), or None."""
        return self._one("SELECT * FROM users WHERE username = ?", username.strip()) if isinstance(username, str) else None

    def all(self, include_system: bool = False) -> list[User]:
        """Every person's account, by username (`include_system` adds the GraveYard system account)."""
        with closing(self._connect()) as con:
            rows = con.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE").fetchall()
        return [u for u in map(_user, rows) if include_system or not is_system(u)]

    def find_by_email(self, email: str) -> Optional[User]:
        """The account linked to this Google email (case-insensitive), or None."""
        return self._one("SELECT * FROM users WHERE email = ? COLLATE NOCASE", email.strip().lower()) if isinstance(email, str) else None

    def find_by_google_sub(self, sub: str) -> Optional[User]:
        """The account a Google account (by its stable id) signed in as before, or None."""
        return self._one("SELECT * FROM users WHERE google_sub = ?", sub) if sub else None

    def authenticate(self, username: str, password: str) -> Optional[User]:
        """The user, if the password matches and the account is enabled; records the login."""
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM users WHERE username = ?", ((username or "").strip(),)).fetchone()
        if row is None:
            check_password_hash(_DUMMY_HASH, password or "")  # same work either way, so timing doesn't reveal names
            return None
        if not check_password_hash(row["password_hash"], password or "") or not row["active"] or row["locked_at"]:
            return None
        self._write("UPDATE users SET last_login = ? WHERE id = ?", _now(), row["id"])
        return self.get(row["id"])

    def verify(self, user_id: int, password: str) -> bool:
        """Whether `password` is this account's, without recording a login."""
        if type(user_id) is not int or not isinstance(password, str):
            return False
        with closing(self._connect()) as con:
            row = con.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        return bool(row) and check_password_hash(row["password_hash"], password)

    # --- writes --------------------------------------------------------------

    def create(self, username: str, password: Optional[str], role: str = "viewer", display_name: str = "",
               email: Optional[str] = None) -> User:
        """A new account. Raises UserError for a bad username, role, password or email, or a taken name or email.

        `password=None` makes a Google-only account (needs `email`): its password is random and never shown.
        """
        username = (username or "").strip()
        if not USERNAME_RE.match(username):
            raise UserError("Usernames must be 3 to 32 characters long and can use only letters, digits, dots, dashes and underscores.")
        if username.lower() == GRAVEYARD_USERNAME:
            raise UserError(f"“{username}” is reserved for the system account that holds deleted accounts' files. Please choose another.")
        _check_role(role)
        email = _clean_email(email)
        if password is None:
            if not email:
                raise UserError("An account without a password needs a Google email address, because that is the only way it will be able to sign in.")
            password = secrets.token_urlsafe(32)  # unusable: nobody ever sees it
        else:
            check_password_rules(password, username)
        if email and self.find_by_email(email):
            raise UserError(f"Another account already uses {email}. Each Google email can belong to only one account.")
        try:
            self._write(
                "INSERT INTO users (username, display_name, role, password_hash, session_key, created_at, email) VALUES (?, ?, ?, ?, ?, ?, ?)",
                username, _clean_display_name(display_name), role, generate_password_hash(password), secrets.token_hex(16), _now(), email,
            )
        except sqlite3.IntegrityError:
            raise UserError(f"The username “{username}” is already taken. Please choose another.") from None
        return self.find(username)

    def set_email(self, user_id: int, email: Optional[str]) -> User:
        """Set (or, with an empty value, clear) the Google email an account signs in with.

        Changing it unpins the old Google account and ends the account's sessions, so a
        reassigned address can't keep using sessions or links made under the old one.
        """
        user = self._require(user_id)
        email = _clean_email(email)
        if email == (user.email or None):
            return user
        other = self.find_by_email(email) if email else None
        if other and other.id != user_id:
            raise UserError(f"Another account already uses {email}. Each Google email can belong to only one account.")
        self._write("UPDATE users SET email = ?, google_sub = NULL, session_key = ? WHERE id = ?", email, secrets.token_hex(16), user_id)
        self.end_sessions(user_id, "Google email changed")
        return self._require(user_id)

    def link_google(self, user_id: int, sub: str) -> User:
        """Pin Google's account id to the account (first Google sign-in), and record the login."""
        self._write("UPDATE users SET google_sub = ?, last_login = ? WHERE id = ?", sub, _now(), user_id)
        return self._require(user_id)

    def set_password(self, user_id: int, password: str) -> User:
        """Set a new password; rotates the session key and ends every session of the account. Never for GraveYard."""
        if is_system(self._require(user_id)):
            raise UserError("The GraveYard is a system account that can't sign in, so it has no password to set.")
        check_password_rules(password, self._require(user_id).username)
        self._write(
            "UPDATE users SET password_hash = ?, session_key = ? WHERE id = ?",
            generate_password_hash(password), secrets.token_hex(16), user_id,
        )
        self.end_sessions(user_id, "password changed")
        return self._require(user_id)

    def update(self, user_id: int, *, role: Optional[str] = None, active: Optional[bool] = None, display_name: Optional[str] = None) -> User:
        """Change role, status or display name. Refuses to demote or disable the last active root, and any change to GraveYard."""
        user = self._require(user_id)
        if is_system(user):
            raise UserError("The GraveYard is a system account that holds deleted accounts' files, so it can't be changed or enabled.")
        if role is not None:
            _check_role(role)
        losing_root = user.role == "root" and user.active and ((role is not None and role != "root") or active is False)
        if losing_root and self._active_roots() <= 1:
            raise UserError("This is the last active root account, and the dashboard always needs one. Make another root account first.")
        self._write(
            "UPDATE users SET role = ?, active = ?, display_name = ?, session_key = ? WHERE id = ?",
            role or user.role,
            int(user.active if active is None else active),
            user.display_name if display_name is None else _clean_display_name(display_name),
            secrets.token_hex(16) if active is False else user.session_key,
            user_id,
        )
        if active is False:
            self.end_sessions(user_id, "account disabled")
        elif role is not None and role != user.role:
            self.end_sessions(user_id, "role changed")  # sign in again with the new permissions
        return self._require(user_id)

    def lock(self, user_id: int, evidence: dict) -> User:
        """Lock the account pending review, keep `evidence` for the administrator, and sign it out everywhere.

        Used by the AI safeguard when the assistant read data that tried to instruct it (a prompt injection). Unlike
        disabling, a lock records why, so an administrator can review it and decide (`unlock`). Locking an already
        locked account keeps the first evidence and adds the new one to it.
        """
        user = self._require(user_id)
        record = dict(user.lock_evidence or {})
        if record:
            record.setdefault("later", []).append(evidence)
        else:
            record = evidence
        self._write("UPDATE users SET locked_at = COALESCE(locked_at, ?), lock_evidence = ?, session_key = ? WHERE id = ?",
                    _now(), json.dumps(record, default=str)[:200_000], secrets.token_hex(16), user_id)
        self.end_sessions(user_id, "locked by the AI safeguard")
        return self._require(user_id)

    def unlock(self, user_id: int) -> User:
        """Lift a lock after review; the account signs in again as before (its evidence stays in the activity log)."""
        self._require(user_id)
        self._write("UPDATE users SET locked_at = NULL, lock_evidence = NULL WHERE id = ?", user_id)
        return self._require(user_id)

    def graveyard(self) -> User:
        """The GraveYard system account, made on first use: disabled (it can never sign in) and with an unusable password."""
        found = self.find(GRAVEYARD_USERNAME)
        if found is not None:
            return found
        try:
            self._write(
                "INSERT INTO users (username, display_name, role, password_hash, active, session_key, created_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
                GRAVEYARD_USERNAME, "GraveYard", "viewer", generate_password_hash(secrets.token_urlsafe(32)), secrets.token_hex(16), _now(),
            )
        except sqlite3.IntegrityError:  # made by another process at the same moment
            pass
        return self.find(GRAVEYARD_USERNAME)

    def delete(self, user_id: int) -> None:
        """Delete the account and end its sessions. Refuses the last active root and the GraveYard system account."""
        user = self._require(user_id)
        if is_system(user):
            raise UserError("The GraveYard is a system account that holds deleted accounts' files, so it can't be deleted.")
        if user.role == "root" and user.active and self._active_roots() <= 1:
            raise UserError("This is the last active root account, and the dashboard always needs one. Make another root account first.")
        self._write("DELETE FROM users WHERE id = ?", user_id)
        self.end_sessions(user_id, "account deleted")

    # --- sessions (server side, so signing out or an administrator can end one) --------

    def start_session(self, user: User, hours: float, ip: str = "", user_agent: str = "") -> tuple[str, Session]:
        """A new sign-in: the token for the cookie, and the stored session."""
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        self._write(
            "INSERT INTO sessions (id, user_id, created_at, last_seen, expires_at, ip, user_agent) VALUES (?, ?, ?, ?, ?, ?, ?)",
            _digest(token), user.id, now.isoformat(timespec="seconds"), now.isoformat(timespec="seconds"),
            (now + timedelta(hours=hours)).isoformat(timespec="seconds"), ip[:64], user_agent[:200],
        )
        return token, self._session(_digest(token))

    def check_session(self, token: str, idle_minutes: float, touch: bool = True) -> Optional[Session]:
        """The live session for a cookie token: not ended, not expired and used within `idle_minutes`."""
        if not token:
            return None
        found = self._session(_digest(token))
        if found is None:
            return None
        now = datetime.now(timezone.utc)
        if now >= datetime.fromisoformat(found.expires_at):
            self.end_session(found.id, "expired")
            return None
        if idle_minutes and now - datetime.fromisoformat(found.last_seen) > timedelta(minutes=idle_minutes):
            self.end_session(found.id, "idle timeout")
            return None
        if touch and now - datetime.fromisoformat(found.last_seen) > timedelta(seconds=60):  # one write a minute at most
            self._write("UPDATE sessions SET last_seen = ? WHERE id = ?", now.isoformat(timespec="seconds"), found.id)
        return found

    def end_session(self, session_id: str, reason: str) -> int:
        """End one session, by its id or a prefix of at least 12 characters (the reference in the activity log)."""
        # Ids are SHA-256 hex digests. Insisting on hex keeps LIKE-style wildcards ('%', '_') out, and an
        # exact prefix comparison (rather than LIKE) means a crafted reference can never match many sessions.
        if not session_id or len(session_id) < 12 or not _HEX_RE.fullmatch(session_id):
            return 0
        return self._write("UPDATE sessions SET ended_at = ?, end_reason = ? WHERE substr(id, 1, ?) = ? AND ended_at IS NULL",
                           _now(), reason, len(session_id), session_id)

    def end_sessions(self, user_id: int, reason: str) -> int:
        """End every open session of one account; returns how many."""
        return self._write("UPDATE sessions SET ended_at = ?, end_reason = ? WHERE user_id = ? AND ended_at IS NULL", _now(), reason, user_id)

    def prune_sessions(self, keep_days: int = SESSION_KEEP_DAYS) -> int:
        """Mark expired sessions ended, and delete sessions (their address and browser) ended over `keep_days` ago.

        Run at start-up and whenever the open sessions are listed, so the privacy notice's "30 days after the session ends" holds.
        """
        now = _now()
        self._write("UPDATE sessions SET ended_at = ?, end_reason = 'expired' WHERE ended_at IS NULL AND expires_at <= ?", now, now)
        return self._write("DELETE FROM sessions WHERE ended_at IS NOT NULL AND ended_at < ?",
                           (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat(timespec="seconds"))

    def sessions(self) -> list[Session]:
        """Every session that's still open, newest first (expired ones are tidied away)."""
        self.prune_sessions()
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT s.*, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.ended_at IS NULL ORDER BY s.last_seen DESC"
            ).fetchall()
        return [_session_row(r) for r in rows]

    def _session(self, session_id: str) -> Optional[Session]:
        with closing(self._connect()) as con:
            row = con.execute(
                "SELECT s.*, u.username, u.role FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.id = ? AND s.ended_at IS NULL",
                (session_id,),
            ).fetchone()
        return _session_row(row) if row else None

    def _require(self, user_id: int) -> User:
        user = self.get(user_id)
        if user is None:
            raise UserError("That account no longer exists. It may have been removed by another administrator.")
        return user

    def _active_roots(self) -> int:
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM users WHERE role = 'root' AND active = 1").fetchone()[0]


# Hashed once at import: authenticate() checks unknown usernames against it so a miss costs as much as a hit.
_DUMMY_HASH = generate_password_hash("not-a-real-password")
_HEX_RE = re.compile(r"[0-9a-f]+")
MAX_DISPLAY_NAME = 64


def _digest(token: str) -> str:
    """SHA-256 of a cookie token: what the sessions table stores, so a leaked database can't sign anyone in."""
    return hashlib.sha256(token.encode()).hexdigest()


def _clean_display_name(name: Optional[str]) -> str:
    """Trimmed and capped: display names come from admin forms and show up in page headers and the log."""
    return (name or "").strip()[:MAX_DISPLAY_NAME]


def _session_row(row: sqlite3.Row) -> Session:
    return Session(id=row["id"], user_id=row["user_id"], username=row["username"], role=row["role"], created_at=row["created_at"],
                   last_seen=row["last_seen"], expires_at=row["expires_at"], ip=row["ip"], user_agent=row["user_agent"])


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise UserError(f"“{role}” isn't a role the dashboard knows. Please pick one of: {', '.join(ROLES)}.")


def _user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"], username=row["username"], display_name=row["display_name"], role=row["role"],
        active=bool(row["active"]), session_key=row["session_key"], created_at=row["created_at"], last_login=row["last_login"],
        email=row["email"], google_linked=bool(row["google_sub"]),
        locked_at=row["locked_at"], lock_evidence=_json(row["lock_evidence"]),
    )


def _json(text: Optional[str]) -> Optional[dict]:
    """Stored JSON as a dict (None when empty or unreadable)."""
    try:
        value = json.loads(text) if text else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,}$")


def _clean_email(email: Optional[str]) -> Optional[str]:
    """A lower-cased email, None for empty; UserError if it doesn't look like an address."""
    email = (email or "").strip().lower()
    if not email:
        return None
    if not EMAIL_RE.match(email):
        raise UserError(f"“{email[:80]}” doesn't look like an email address. Please check it and try again.")
    return email


def _migrate(con: sqlite3.Connection) -> None:
    """Add the Google sign-in and AI-lock columns to a users table made before them (safe to repeat)."""
    columns = {row[1] for row in con.execute("PRAGMA table_info(users)")}
    for name in ("email", "google_sub", "locked_at", "lock_evidence"):
        if name not in columns:
            con.execute(f"ALTER TABLE users ADD COLUMN {name} TEXT")  # fixed names, not input
    # Partial unique indexes: many accounts have no email / no Google link, but two can't share one.
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (email COLLATE NOCASE) WHERE email IS NOT NULL")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub ON users (google_sub) WHERE google_sub IS NOT NULL")


# --- command line ----------------------------------------------------------------


def _ask_password() -> str:
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Again: "):
        raise UserError("The two passwords don't match. Please type the same password in both boxes.")
    return first


def main(argv: Optional[list[str]] = None) -> int:
    """The `python -m auth.users` command line (see the module docstring). Changes are written to the activity log."""
    from dashboard.config import settings

    parser = argparse.ArgumentParser(prog="python -m auth.users", description="Manage dashboard accounts.")
    parser.add_argument("--db", default=settings.users_db_path, help="users database (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    create = sub.add_parser("create")
    create.add_argument("username")
    create.add_argument("--role", choices=ROLES, default="viewer")
    create.add_argument("--name", default="", help="display name")
    create.add_argument("--email", default=None, help="Google email this account signs in with")
    create.add_argument("--google-only", action="store_true", help="no password: sign in only with Google (needs --email)")
    link = sub.add_parser("link", help="set the Google email an account signs in with ('' to clear)")
    link.add_argument("username")
    link.add_argument("email")
    sub.add_parser("passwd").add_argument("username")
    role = sub.add_parser("role")
    role.add_argument("username")
    role.add_argument("role", choices=ROLES)
    for name in ("enable", "disable", "delete", "unlock"):
        sub.add_parser(name).add_argument("username")
    args = parser.parse_args(argv)

    store = UserStore(args.db)
    activity = _cli_audit(settings)
    try:
        if args.command == "list":
            for u in store.all():
                state = "locked" if u.locked else "enabled" if u.active else "disabled"
                print(f"{u.username:<20} {u.role_label:<14} {state:<9} last login {u.last_login or 'never'}")
            return 0
        if args.command == "create":
            user = store.create(args.username, None if args.google_only else _ask_password(), args.role, args.name, email=args.email)
            print(f"Created {user.username} ({user.role_label}).")
            activity.record("command line: create", category="admin", username=f"cli:{getpass.getuser()}", target=user.username,
                            detail={"role": user.role})
            return 0
        user = store.find(args.username)
        if user is None:
            raise UserError(f"No account named “{args.username}”.")
        if args.command == "passwd":
            store.set_password(user.id, _ask_password())
        elif args.command == "link":
            store.set_email(user.id, args.email)
        elif args.command == "role":
            store.update(user.id, role=args.role)
        elif args.command in ("enable", "disable"):
            store.update(user.id, active=args.command == "enable")
        elif args.command == "delete":
            store.delete(user.id)
            _retire_account_data(settings, store, user.id, user.username)
        elif args.command == "unlock":
            store.unlock(user.id)
        activity.record(f"command line: {args.command}", category="admin", username=f"cli:{getpass.getuser()}", target=user.username,
                        detail={"role": getattr(args, "role", None)})
        print("Done.")
        return 0
    except UserError as exc:
        activity.record(f"command line: {args.command}", category="admin", username=f"cli:{getpass.getuser()}",
                        target=getattr(args, "username", ""), outcome="failed", detail={"reason": str(exc)})
        print(exc, file=sys.stderr)
        return 1


def _retire_account_data(settings, store: UserStore, user_id: int, username: str) -> None:
    """After `delete`: move the account's files to the GraveYard and revoke its Drive connection, as the Users page does."""
    from auth.google import DriveTokens
    from dashboard.auth import app_secret
    from dashboard.factory import data_paths
    from models.dashboard_layout import LayoutStore
    from models.library import LibraryStore
    from models.retention import retire_account

    if settings.use_mock_db:  # mock data lives in a throwaway folder per boot; nothing to move here
        return
    paths = data_paths(settings)
    drive = DriveTokens(store.path, app_secret(settings)) if settings.google_configured else None
    moved = retire_account(user_id, username, graveyard=store.graveyard(), library=LibraryStore(paths.workspace, paths.uploads / "library"),
                           uploads_dir=paths.uploads, drive_tokens=drive, layouts=LayoutStore(paths.workspace))
    print(f"The account's files are in the GraveYard: {moved}")


def _cli_audit(settings):
    """The app's activity log, so account changes made here show up there too."""
    from auth.audit import AuditLog, attach_text_log
    from dashboard.auth import app_secret

    attach_text_log(settings.audit_text_log, settings.audit_retention_days)  # the same text copy the app appends to
    return AuditLog(settings.audit_db_path, app_secret(settings))


if __name__ == "__main__":
    sys.exit(main())
