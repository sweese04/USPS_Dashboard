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
"""
from __future__ import annotations

import argparse
import getpass
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from werkzeug.security import check_password_hash, generate_password_hash

ROLES = ("viewer", "analyst", "reviewer", "admin", "root")
ROLE_LABELS = {"viewer": "Viewer", "analyst": "Analyst", "reviewer": "Reviewer", "admin": "Administrator", "root": "Root"}
ROLE_HINTS = {
    "viewer": "Views the Explore pages: Topics and Reports (no AI write-ups).",
    "analyst": "Also the Analyst workspace and AI write-ups. Builds graphs and proposes data changes for review.",
    "reviewer": "Everything an analyst can, plus approving other people's change requests.",
    "admin": "IT: manages viewer, analyst and reviewer accounts and can view every page. Doesn't change data.",
    "root": "Everything: administrator accounts, approving any change, and rolling data back.",
}
_STAFF = frozenset({"analyst", "reviewer", "admin", "root"})
# What each role may do. Pages and callbacks ask for a permission, never a role.
PERMISSIONS = {
    "explore": frozenset(ROLES),
    "workspace": _STAFF,                                   # the Analyst workspace pages
    "ai": _STAFF,                                          # AI write-ups
    "contribute": frozenset({"analyst", "reviewer", "root"}),  # build graphs, propose data changes
    "review": frozenset({"reviewer", "root"}),             # approve or reject other people's requests
    "manage_users": frozenset({"admin", "root"}),
    "manage_admins": frozenset({"root"}),                  # make, change or remove admin and root accounts
    "rollback": frozenset({"root"}),                       # switch the published data to an earlier version
}
PERMISSION_LABELS = {
    "explore": "any signed-in account", "workspace": "an Analyst, Reviewer, Administrator or Root account",
    "ai": "an Analyst, Reviewer, Administrator or Root account", "contribute": "an Analyst, Reviewer or Root account",
    "review": "a Reviewer or Root account", "manage_users": "an Administrator or Root account",
    "manage_admins": "the Root account", "rollback": "the Root account",
}
MIN_PASSWORD = 8
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

SCHEMA = """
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
    id: int
    username: str
    display_name: str
    role: str
    active: bool
    session_key: str  # changes on password reset or disable, which signs out every session
    created_at: str
    last_login: Optional[str]

    @property
    def name(self) -> str:
        return self.display_name or self.username

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    def can(self, permission: str) -> bool:
        return self.active and role_can(self.role, permission)


def role_can(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, ())


def assignable_roles(manager: Optional[User]) -> tuple[str, ...]:
    """The roles `manager` may give (or take away): root any, administrators the data roles."""
    if manager is None or not manager.can("manage_users"):
        return ()
    if manager.can("manage_admins"):
        return ROLES
    return ("viewer", "analyst", "reviewer")


def check_password_rules(password: Optional[str]) -> None:
    if not password or len(password) < MIN_PASSWORD:
        raise UserError(f"Passwords need at least {MIN_PASSWORD} characters.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserStore:
    """Thread-safe by construction: every call opens its own short-lived connection."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute(SCHEMA)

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
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def get(self, user_id: int) -> Optional[User]:
        return self._one("SELECT * FROM users WHERE id = ?", user_id)

    def find(self, username: str) -> Optional[User]:
        return self._one("SELECT * FROM users WHERE username = ?", (username or "").strip())

    def all(self) -> list[User]:
        with closing(self._connect()) as con:
            rows = con.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE").fetchall()
        return [_user(r) for r in rows]

    def authenticate(self, username: str, password: str) -> Optional[User]:
        """The user, if the password matches and the account is enabled; records the login."""
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM users WHERE username = ?", ((username or "").strip(),)).fetchone()
        if row is None:
            check_password_hash(_DUMMY_HASH, password or "")  # same work either way, so timing doesn't reveal names
            return None
        if not check_password_hash(row["password_hash"], password or "") or not row["active"]:
            return None
        self._write("UPDATE users SET last_login = ? WHERE id = ?", _now(), row["id"])
        return self.get(row["id"])

    def verify(self, user_id: int, password: str) -> bool:
        """Whether `password` is this account's, without recording a login."""
        with closing(self._connect()) as con:
            row = con.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        return bool(row) and check_password_hash(row["password_hash"], password or "")

    # --- writes --------------------------------------------------------------

    def create(self, username: str, password: str, role: str = "viewer", display_name: str = "") -> User:
        username = (username or "").strip()
        if not USERNAME_RE.match(username):
            raise UserError("Usernames are 3-32 letters, digits, dots, dashes or underscores.")
        _check_role(role)
        check_password_rules(password)
        try:
            self._write(
                "INSERT INTO users (username, display_name, role, password_hash, session_key, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                username, (display_name or "").strip(), role, generate_password_hash(password), secrets.token_hex(16), _now(),
            )
        except sqlite3.IntegrityError:
            raise UserError(f"The username “{username}” is taken.") from None
        return self.find(username)

    def set_password(self, user_id: int, password: str) -> User:
        check_password_rules(password)
        self._write(
            "UPDATE users SET password_hash = ?, session_key = ? WHERE id = ?",
            generate_password_hash(password), secrets.token_hex(16), user_id,
        )
        return self._require(user_id)

    def update(self, user_id: int, *, role: Optional[str] = None, active: Optional[bool] = None, display_name: Optional[str] = None) -> User:
        user = self._require(user_id)
        if role is not None:
            _check_role(role)
        losing_root = user.role == "root" and user.active and ((role is not None and role != "root") or active is False)
        if losing_root and self._active_roots() <= 1:
            raise UserError("This is the last active root account; make another one first.")
        self._write(
            "UPDATE users SET role = ?, active = ?, display_name = ?, session_key = ? WHERE id = ?",
            role or user.role,
            int(user.active if active is None else active),
            user.display_name if display_name is None else display_name.strip(),
            secrets.token_hex(16) if active is False else user.session_key,
            user_id,
        )
        return self._require(user_id)

    def delete(self, user_id: int) -> None:
        user = self._require(user_id)
        if user.role == "root" and user.active and self._active_roots() <= 1:
            raise UserError("This is the last active root account; make another one first.")
        self._write("DELETE FROM users WHERE id = ?", user_id)

    def _require(self, user_id: int) -> User:
        user = self.get(user_id)
        if user is None:
            raise UserError("That account no longer exists.")
        return user

    def _active_roots(self) -> int:
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM users WHERE role = 'root' AND active = 1").fetchone()[0]


_DUMMY_HASH = generate_password_hash("not-a-real-password")


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise UserError(f"Unknown role “{role}”; pick one of {', '.join(ROLES)}.")


def _user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"], username=row["username"], display_name=row["display_name"], role=row["role"],
        active=bool(row["active"]), session_key=row["session_key"], created_at=row["created_at"], last_login=row["last_login"],
    )


# --- command line ----------------------------------------------------------------


def _ask_password() -> str:
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Again: "):
        raise UserError("The passwords don't match.")
    return first


def main(argv: Optional[list[str]] = None) -> int:
    from dashboard.config import settings

    parser = argparse.ArgumentParser(prog="python -m auth.users", description="Manage dashboard accounts.")
    parser.add_argument("--db", default=settings.users_db_path, help="users database (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    create = sub.add_parser("create")
    create.add_argument("username")
    create.add_argument("--role", choices=ROLES, default="viewer")
    create.add_argument("--name", default="", help="display name")
    sub.add_parser("passwd").add_argument("username")
    role = sub.add_parser("role")
    role.add_argument("username")
    role.add_argument("role", choices=ROLES)
    for name in ("enable", "disable", "delete"):
        sub.add_parser(name).add_argument("username")
    args = parser.parse_args(argv)

    store = UserStore(args.db)
    try:
        if args.command == "list":
            for u in store.all():
                print(f"{u.username:<20} {u.role_label:<14} {'enabled' if u.active else 'disabled':<9} last login {u.last_login or 'never'}")
            return 0
        if args.command == "create":
            user = store.create(args.username, _ask_password(), args.role, args.name)
            print(f"Created {user.username} ({user.role_label}).")
            return 0
        user = store.find(args.username)
        if user is None:
            raise UserError(f"No account named “{args.username}”.")
        if args.command == "passwd":
            store.set_password(user.id, _ask_password())
        elif args.command == "role":
            store.update(user.id, role=args.role)
        elif args.command in ("enable", "disable"):
            store.update(user.id, active=args.command == "enable")
        elif args.command == "delete":
            store.delete(user.id)
        print("Done.")
        return 0
    except UserError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
