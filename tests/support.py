"""Shared test setup: mock-data settings with a throwaway users database, and signed-in clients."""
from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

from dashboard.config import Settings

USERS_DIR = Path(tempfile.mkdtemp(prefix="cx-users-"))
MOCK = replace(Settings(), use_mock_db=True, users_db_path=str(USERS_DIR / "users.db"), audit_db_path=str(USERS_DIR / "audit.db"),
               audit_text_log=str(USERS_DIR / "audit.log"), secret_key="test-secret", insights_on_start=False)
PASSWORD = "correct-horse"


def account(app, role: str):
    """The test account for `role` (made on first use) in `app`'s user store."""
    username = f"test-{role}"
    return app.users.find(username) or app.users.create(username, PASSWORD, role, f"Test {role.title()}")


def signed_in_client(app, role: str = "root"):
    """A test client whose session belongs to the `role` test account."""
    user = account(app, role)
    client = app.server.test_client()
    sign_in(app, client, user)
    return client


def sign_in(app, client, user):
    """Give `client` a live session for `user`, as signing in does."""
    token, live = app.users.start_session(user, 1)
    with client.session_transaction() as session:
        session["uid"], session["key"], session["sid"] = user.id, user.session_key, token
    return live
