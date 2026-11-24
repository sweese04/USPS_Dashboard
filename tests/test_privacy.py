"""Privacy and browser exposure: the privacy notice, the sign-in cookie, clearing browser storage at sign-out, the audit
log's text copy, account clean-up and upload retention, self-hosted fonts, the Server header, and the callback map.

Run with: .venv/Scripts/python.exe -m unittest tests.test_privacy
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import tempfile
import threading
import time
import unittest
import urllib.request
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai import providers
from auth import audit as audit_mod
from auth import google
from auth.audit import AuditLog, attach_text_log
from auth.google import DriveTokens
from auth.users import UserError, UserStore
from dashboard import privacy
from dashboard.factory import create_app
from models.library import LibraryError, LibraryStore
from models.retention import prune_uploads, retire_account
from tests.support import MOCK, PASSWORD, account, signed_in_client
from tests.test_auth import _csrf, _fire

ROOT = Path(__file__).resolve().parent.parent


def _sign_in(app, client, role="analyst"):
    """Sign in through the real form; returns the POST response (its Set-Cookie is what the browser keeps)."""
    user = account(app, role)
    return client.post("/login", data={"username": user.username, "password": PASSWORD, "csrf": _csrf(client), "next": "/"})


class BrowserTest(unittest.TestCase):
    """What the browser receives: cookie, storage clearing, notice, fonts, the callback map."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def test_the_cookie_ends_with_the_browser_by_default(self):
        cookie = _sign_in(self.app, self.app.server.test_client()).headers["Set-Cookie"]
        self.assertTrue(cookie.startswith("cx_session="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertNotIn("Expires=", cookie)  # a browser-session cookie: closing the browser signs out

    def test_sign_out_clears_the_browsers_storage(self):
        client = self.app.server.test_client()
        _sign_in(self.app, client)
        resp = client.get("/logout")
        self.assertEqual(resp.headers["Clear-Site-Data"], '"cache", "storage"')
        login = client.get("/login?signed_out=1").get_data(as_text=True)
        self.assertIn("data-clear-storage", login)          # the sign-in page asks signin.js to clear session storage
        self.assertIn('src="/assets/signin.js"', login)      # (Clear-Site-Data needs HTTPS outside localhost)
        script = (ROOT / "dashboard" / "assets" / "signin.js").read_text(encoding="utf-8")
        self.assertIn('hasAttribute("data-clear-storage")', script)  # Dash loads it on every page: it must act only there
        self.assertIn("sessionStorage.clear()", (ROOT / "dashboard" / "assets" / "auth.js").read_text(encoding="utf-8"))
        signed_in = signed_in_client(self.app, "analyst")
        self.assertNotIn("data-clear-storage", signed_in.get("/topics").get_data(as_text=True))

    def test_the_sign_in_page_carries_the_monitoring_notice_and_privacy_link(self):
        page = self.app.server.test_client().get("/login").get_data(as_text=True)
        self.assertIn("Use of this dashboard is monitored", page)
        self.assertIn('href="/privacy"', page)

    def test_the_privacy_notice_is_public_and_follows_the_settings(self):
        resp = self.app.server.test_client().get("/privacy")
        self.assertEqual(resp.status_code, 200)
        text = resp.get_data(as_text=True)
        self.assertIn("Privacy notice", text)
        self.assertIn(f"{MOCK.audit_retention_days:,} days", text)
        self.assertIn("deleted when you close the browser", text)
        self.assertIn("no</strong> advertising", text)
        shell = json.loads(signed_in_client(self.app, "viewer").get("/_dash-layout").get_data(as_text=True))
        self.assertIn('"href": "/privacy"', json.dumps(shell))  # the account menu links it

    def test_notice_text_reflects_settings_and_is_escaped(self):
        cfg = replace(MOCK, session_remember=True, audit_retention_days=0, privacy_contact="<b>IT desk</b>")
        ctx = privacy.notice_context(cfg, providers.Provider())
        self.assertTrue(ctx["remember"])
        self.assertIn("indefinitely", ctx["audit_days"])
        self.assertIn("turned off", ctx["ai"])
        app = create_app(cfg)
        try:
            text = app.server.test_client().get("/privacy").get_data(as_text=True)
        finally:
            app.db.close()
        self.assertIn("&lt;b&gt;IT desk&lt;/b&gt;", text)
        self.assertNotIn("<b>IT desk</b>", text)
        self.assertIn("kept for 12 hours", text)

    def test_ai_destination_never_names_internal_servers(self):
        self.assertIn("same computer", privacy.ai_destination(providers.OllamaProvider(base_url="http://localhost:11434")))
        remote = privacy.ai_destination(providers.OllamaProvider(base_url="http://gpu-box.internal:11434"))
        self.assertIn("another computer", remote)
        self.assertNotIn("gpu-box", remote)
        self.assertIn("Anthropic", privacy.ai_destination(providers.AnthropicProvider()))

    def test_nothing_is_loaded_from_other_sites(self):
        client = signed_in_client(self.app, "analyst")
        page = client.get("/topics")
        csp = page.headers["Content-Security-Policy"]
        self.assertNotIn("googleapis", csp)
        self.assertNotIn("gstatic", csp)
        for body in (page.get_data(as_text=True), client.get("/login").get_data(as_text=True)):
            self.assertNotIn("fonts.googleapis.com", body)
        resp = self.app.server.test_client().get("/assets/fonts/fonts.css")
        css = resp.get_data(as_text=True)
        resp.close()
        self.assertNotIn("gstatic", css)
        files = re.findall(r"url\(([^)]+)\)", css)
        self.assertTrue(files)
        for name in set(files):
            self.assertTrue((ROOT / "dashboard" / "assets" / "fonts" / name).is_file(), name)

    def test_the_callback_map_leaves_out_pages_the_account_cant_open(self):
        def outputs(role):
            return " ".join(d["output"] for d in signed_in_client(self.app, role).get("/_dash-dependencies").get_json())
        viewer, analyst, admin, root = (outputs(r) for r in ("viewer", "analyst", "admin", "root"))
        for prefix in ("users-table", "audit-", "req-table", "quality-summary"):
            self.assertNotIn(prefix, viewer)
        self.assertIn("topic-", viewer)       # its own pages are still there
        self.assertIn("refresh-token", viewer)  # and the shell's
        self.assertIn("quality-summary", analyst)
        self.assertNotIn("users-table", analyst)
        self.assertIn("users-table", admin)
        self.assertNotIn("req-table", admin)  # administrators don't contribute
        for prefix in ("users-table", "audit-", "req-table", "quality-summary"):
            self.assertIn(prefix, root)


class SecureCookieTest(unittest.TestCase):
    def test_https_settings_give_a_host_only_secure_cookie_that_can_be_remembered(self):
        app = create_app(replace(MOCK, secure_cookies=True, session_remember=True))
        try:
            cookie = _sign_in(app, app.server.test_client()).headers["Set-Cookie"]
        finally:
            app.db.close()
        self.assertTrue(cookie.startswith("__Host-cx_session="))
        self.assertIn("Secure", cookie)
        self.assertIn("Path=/", cookie)
        self.assertNotIn("Domain=", cookie)
        self.assertIn("Expires=", cookie)


class AuditTextLogTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cx-auditlog-"))

    def _detach(self, handler):
        """What a restart does: the process (and its handler) goes away."""
        audit_mod.logger.removeHandler(handler)
        handler.close()
        audit_mod._text_logs.pop(str(Path(handler.baseFilename).resolve()), None)

    def test_entries_are_appended_across_restarts_and_not_doubled(self):
        path = self.dir / "audit.log"
        log = AuditLog(self.dir / "audit.db", "k")
        first = attach_text_log(path, 30)
        self.assertIs(attach_text_log(path, 30), first)  # building the app twice doesn't add a second handler
        log.record("before restart", category="security", username="system")
        self._detach(first)
        second = attach_text_log(path, 30)
        log.record("after restart", category="security", username="system")
        self._detach(second)
        text = path.read_text(encoding="utf-8")
        self.assertIn("before restart", text)
        self.assertIn("after restart", text)
        self.assertEqual(text.count("before restart"), 1)

    def test_it_keeps_the_retention_period_and_can_be_turned_off(self):
        handler = attach_text_log(self.dir / "a.log", 45)
        self.assertEqual(handler.backupCount, 45)
        self.assertEqual(handler.when, "MIDNIGHT")
        self._detach(handler)
        self.assertIsNone(attach_text_log("", 45))

    def test_the_app_writes_to_its_configured_file_not_the_console_logs(self):
        path = self.dir / "app-audit.log"
        app = create_app(replace(MOCK, audit_text_log=str(path)))
        app.db.close()
        handler = audit_mod._text_logs.get(str(path.resolve()))
        handler.flush()
        self.assertIn("server started", path.read_text(encoding="utf-8"))
        self._detach(handler)


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="cx-retention-"))
        self.uploads = self.root / "uploads"
        self.users = UserStore(self.root / "users.db")
        self.user = self.users.create("leaver", PASSWORD, "analyst")
        self.other = self.users.create("stayer", PASSWORD, "analyst")
        self.library = LibraryStore(self.root / "workspace.db", self.uploads / "library")

    def test_deleting_an_account_moves_its_files_to_the_graveyard(self):
        self.library.save_bytes(self.user, "sheet", "mine.csv", b"a,b\n1,2\n")
        self.library.save_json(self.user, "chart", "my chart", {"data": []})
        kept = self.library.save_bytes(self.other, "sheet", "theirs.csv", b"a,b\n3,4\n")
        chat = self.uploads / "assistant" / str(self.user.id) / ("a" * 32)
        chat.mkdir(parents=True)
        (chat / "upload.csv").write_text("x,1")
        other_chat = self.uploads / "assistant" / str(self.other.id) / ("b" * 32)
        other_chat.mkdir(parents=True)
        tokens = DriveTokens(self.root / "users.db", "secret")
        tokens.save(self.user.id, "refresh-token", "leaver@example.org")
        calls = []
        real, google.transport = google.transport, lambda method, url, data=None, headers=None, timeout=20.0: (calls.append(url) or (200, b"{}"))
        try:
            self.users.delete(self.user.id)
            grave = self.users.graveyard()
            done = retire_account(self.user.id, "leaver", graveyard=grave, library=self.library, uploads_dir=self.uploads, drive_tokens=tokens)
        finally:
            google.transport = real
        self.assertEqual(done, {"my_files_to_graveyard": True, "assistant_files_to_graveyard": 1, "google_drive_disconnected": True})
        names = {i.name for i in self.library.recent(grave, limit=100)}
        self.assertEqual(names, {"mine.csv", "my chart", "upload.csv"})       # kept, now the GraveYard's
        folders = [path for _id, path in self.library.folders(grave)]
        self.assertTrue(any(p.startswith("leaver (account deleted") for p in folders))
        self.assertTrue(any(p.endswith("/ AI attachments") for p in folders))
        sheet = next(i for i in self.library.recent(grave, limit=100) if i.name == "mine.csv")
        self.assertEqual(self.library.read_bytes(grave, sheet.id)[1], b"a,b\n1,2\n")  # the bytes moved with it
        self.assertFalse((self.uploads / "library" / str(self.user.id)).exists())
        self.assertFalse((self.uploads / "assistant" / str(self.user.id)).exists())
        self.assertIsNone(tokens.get(self.user.id))
        self.assertEqual(calls, [google.REVOKE_URL])                            # a credential is revoked, not kept
        self.assertEqual(self.library.get(self.other, kept.id).name, "theirs.csv")  # other people's things stay theirs
        self.assertTrue(other_chat.exists())
        # The GraveYard is a system account: it can't sign in, isn't counted or listed, and can't be changed or deleted.
        self.assertFalse(grave.active)
        self.assertIsNone(self.users.authenticate("graveyard", ""))
        self.assertNotIn("graveyard", [u.username for u in self.users.all()])
        self.assertEqual(self.users.count(), 1)
        for change in (lambda: self.users.delete(grave.id), lambda: self.users.update(grave.id, active=True),
                       lambda: self.users.set_password(grave.id, "a-long-new-password")):
            with self.assertRaises(UserError):
                change()
        with self.assertRaises(UserError):
            self.users.create("GraveYard", PASSWORD, "viewer")                 # the name is reserved
        # Only administrators and root reach the GraveYard's files.
        self.assertIs(self.library.as_graveyard(self.users.create("boss", PASSWORD, "admin"), grave), grave)
        with self.assertRaises(LibraryError):
            self.library.as_graveyard(self.other, grave)

    def test_old_uploads_and_chats_go_but_my_files_stay(self):
        old = time.time() - 400 * 86400
        self.uploads.mkdir(parents=True, exist_ok=True)
        stale, fresh = self.uploads / "20250101-000000_old.csv", self.uploads / "20261120-000000_new.csv"
        stale.write_text("old")
        fresh.write_text("new")
        os.utime(stale, (old, old))
        old_chat = self.uploads / "assistant" / "7" / ("c" * 32)
        new_chat = self.uploads / "assistant" / "8" / ("d" * 32)
        for chat in (old_chat, new_chat):
            chat.mkdir(parents=True)
            (chat / "f.csv").write_text("x")
        os.utime(old_chat / "f.csv", (old, old))
        item = self.library.save_bytes(self.user, "sheet", "kept.csv", b"a\n1\n")
        for f in (self.uploads / "library").rglob("*"):
            os.utime(f, (old, old))
        self.assertEqual(prune_uploads(self.uploads, 0), {})  # 0 keeps everything
        self.assertTrue(stale.exists())
        self.assertEqual(prune_uploads(self.uploads, 365), {"upload_copies": 1, "assistant_chats": 1})
        self.assertFalse(stale.exists())
        self.assertTrue(fresh.exists())
        self.assertFalse((self.uploads / "assistant" / "7").exists())
        self.assertTrue(new_chat.exists())
        self.assertEqual(self.library.read_bytes(self.user, item.id)[1], b"a\n1\n")

    def test_ended_sessions_are_deleted_after_30_days(self):
        token, live = self.users.start_session(self.user, 1, "10.0.0.5", "Browser")
        self.users.end_session(live.id, "signed out")
        long_ago = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat(timespec="seconds")
        self.users._write("UPDATE sessions SET ended_at = ? WHERE id = ?", long_ago, live.id)
        self.assertEqual(self.users.prune_sessions(), 1)


class AccountDeletionPageTest(unittest.TestCase):
    def test_the_users_page_moves_the_accounts_files_to_the_graveyard(self):
        app = create_app(MOCK)
        try:
            root = signed_in_client(app, "root")
            deps = root.get("/_dash-dependencies").get_json()
            leaver = app.users.create("test-leaver", PASSWORD, "viewer")
            app.library.save_bytes(leaver, "sheet", "mine.csv", b"a\n1\n")
            resp = _fire(root, deps, "users-table.data", {("users-delete", "submit_n_clicks"): 1, ("users-pick", "value"): leaver.id},
                         changed="users-delete.submit_n_clicks")
            self.assertIn("has been deleted", resp.get_data(as_text=True))
            grave = app.users.graveyard()
            with closing(app.library._connect()) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM library_items WHERE owner_id = ?", (leaver.id,)).fetchone()[0], 0)
            self.assertIn("mine.csv", [i.name for i in app.library.recent(grave)])
            entry = next(e for e in app.audit.query() if e["action"] == "delete account" and e["target"] == "test-leaver")
            self.assertTrue(json.loads(entry["detail"])["files"]["my_files_to_graveyard"])
            listed = _fire(root, deps, "users-grave.data", {("users-table", "data"): [], ("users-grave-changed", "data"): 0}).get_json()
            self.assertIn("mine.csv", json.dumps(listed))
            analyst = signed_in_client(app, "analyst")
            self.assertEqual(_fire(analyst, deps, "users-grave.data", {("users-table", "data"): [], ("users-grave-changed", "data"): 0}).status_code, 204)
            item = next(i for i in app.library.recent(grave) if i.name == "mine.csv")
            self.assertEqual(root.get(f"/files/graveyard/{item.id}/download").status_code, 200)
            self.assertEqual(analyst.get(f"/files/graveyard/{item.id}/download").status_code, 404)
        finally:
            app.db.close()


class ServerHeaderTest(unittest.TestCase):
    def test_app_py_asks_waitress_for_no_server_header(self):
        tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
        ident = next(n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SERVER_IDENT")
        self.assertEqual(ident, "")
        serve = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "serve")
        self.assertIn("ident", [k.arg for k in serve.keywords])

    def test_waitress_with_an_empty_ident_sends_no_server_header(self):
        from waitress import create_server

        def wsgi(_environ, start_response):
            start_response("200 OK", [("Content-Type", "text/plain")])
            return [b"ok"]

        server = create_server(wsgi, host="127.0.0.1", port=0, ident="")
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.effective_port}/", timeout=10) as resp:
                headers = {k.lower() for k in resp.headers.keys()}
        finally:
            server.task_dispatcher.shutdown(timeout=5)  # let the worker finish the request before its socket closes
            server.close()
        self.assertNotIn("server", headers)
        self.assertNotIn("via", headers)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    unittest.main()
