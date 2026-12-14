"""Make one account per role (two reviewers, so they can approve each other) and write their sign-ins to accounts.txt.

    python scripts/seed_accounts.py

Existing accounts keep their passwords; accounts.txt (repo root, gitignored) is
rewritten with every account, keeping passwords it already listed.
"""
from __future__ import annotations

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auth.users import ROLE_LABELS, UserStore  # noqa: E402
from dashboard.config import settings  # noqa: E402

ACCOUNTS = (
    ("root", "root", "Root"),
    ("admin", "admin", "Administrator"),
    ("reviewer", "reviewer", "Reviewer"),
    ("reviewer2", "reviewer", "Second Reviewer"),
    ("analyst", "analyst", "Analyst"),
    ("viewer", "viewer", "Viewer"),
)
OUT = ROOT / "accounts.txt"


def main() -> None:
    """Make one account per role that doesn't exist yet and write every sign-in to accounts.txt (accounts that already exist
    are left alone; their passwords are copied over from the old accounts.txt when it has them)."""
    store = UserStore(settings.users_db_path)
    known = dict(re.findall(r"username: (\S+)\s+password: (\S+)", OUT.read_text(encoding="utf-8"))) if OUT.exists() else {}
    lines = [
        "ChallengeX Analytics - dashboard accounts",
        "Sign in at http://localhost:8050/login",
        "Kept out of git (.gitignore). Change these under My account if the dashboard is shared.",
        "Reviewers can't approve their own requests: reviewer and reviewer2 can approve each other's.",
        "",
    ]
    for username, role, name in ACCOUNTS:
        if store.find(username):
            password = known.get(username, "(already existed; unchanged)")
            lines.append(f"{ROLE_LABELS[role]:<14} username: {username:<10} password: {password}")
            continue
        password = secrets.token_urlsafe(9)
        store.create(username, password, role, name)
        lines.append(f"{ROLE_LABELS[role]:<14} username: {username:<10} password: {password}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        OUT.chmod(0o600)  # plaintext passwords: owner-only where the OS supports it (no effect on Windows ACLs)
    except OSError:
        pass
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
