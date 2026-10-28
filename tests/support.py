"""Shared test setup: mock-data settings with a throwaway users database, and signed-in clients."""
from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

from dashboard.config import Settings

USERS_DIR = Path(tempfile.mkdtemp(prefix="cx-users-"))
MOCK = replace(Settings(), use_mock_db=True, users_db_path=str(USERS_DIR / "users.db"), secret_key="test-secret")
PASSWORD = "correct-horse"


def account(app, role: str):
    """The test account for `role` (made on first use) in `app`'s user store."""
    username = f"test-{role}"
    return app.users.find(username) or app.users.create(username, PASSWORD, role, f"Test {role.title()}")


def signed_in_client(app, role: str = "admin"):
    """A test client whose session belongs to the `role` test account."""
    user = account(app, role)
    client = app.server.test_client()
    with client.session_transaction() as session:
        session["uid"], session["key"] = user.id, user.session_key
    return client
