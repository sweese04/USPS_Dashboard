"""Hardening and the activity log. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import time
import unittest
import zipfile
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from auth.audit import AuditLog, Filters, Origin
from auth.users import UserError, UserStore, check_password_rules
from dashboard.factory import create_app
from models import tabular
from tests.support import MOCK, PASSWORD, account, sign_in, signed_in_client
from tests.test_auth import _csrf, _fire
from utils import jobs


class PasswordRulesTest(unittest.TestCase):
    def test_weak_passwords_are_refused(self):
        for weak in ("short", "password123", "Password!!", "1234567890", "aaaaaaaaaaaa", "qwertyuiop"):
            with self.subTest(password=weak), self.assertRaises(UserError):
                check_password_rules(weak)
        with self.assertRaises(UserError):
            check_password_rules("alice-in-wonderland", "alice")
        check_password_rules(PASSWORD, "someone")  # a passphrase is fine


class AuditLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "audit.db"
        self.log = AuditLog(self.path, "key")

    def tearDown(self):
        self.tmp.cleanup()

    def test_records_and_filters(self):
        self.log.record("sign in", category="auth", username="ada", origin=Origin(ip="10.0.0.1"))
        self.log.record("open page", category="page", username="ada", target="/topics")
        self.log.record("open page", category="security", username="bob", target="/users", outcome="denied")
        self.assertEqual(len(self.log.query()), 3)
        self.assertEqual([r["target"] for r in self.log.query(Filters(username="ADA", category="page"))], ["/topics"])
        self.assertEqual([r["username"] for r in self.log.query(Filters(outcome="denied"))], ["bob"])
        self.assertEqual(len(self.log.query(Filters(text="10.0.0"))), 1)
        self.assertEqual(len(self.log.query(Filters(text="%"))), 0)  # LIKE wildcards are literal
        stats = self.log.stats("")
        self.assertEqual((stats["sign_ins"], stats["denied"]), (1, 1))

    def test_editing_the_file_is_detected(self):
        for i in range(5):
            self.log.record("open page", category="page", username="ada", target=f"/p{i}")
        self.assertEqual(self.log.verify(), (True, 5, None))
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("UPDATE audit SET username = 'someone-else' WHERE id = 3")
        self.assertEqual(self.log.verify(), (False, 2, 3))

    def test_deleting_a_row_is_detected(self):
        for i in range(4):
            self.log.record("open page", category="page", username="ada", target=f"/p{i}")
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("DELETE FROM audit WHERE id = 2")
        self.assertFalse(self.log.verify()[0])

    def test_newlines_cant_forge_lines_in_the_text_log(self):
        with self.assertLogs("cx.audit", level="INFO") as captured:
            self.log.record("sign in", category="auth", username="eve\n2026-01-01 INFO cx.audit: OK root auth/sign in", outcome="failed")
        self.assertEqual(len(captured.output), 1)
        self.assertNotIn("\n", captured.output[0])
        self.assertIn("\\x0a", captured.output[0])

    def test_another_key_cant_vouch_for_the_log(self):
        self.log.record("sign in", category="auth", username="ada")
        self.assertFalse(AuditLog(self.path, "other-key").verify()[0])

    def test_prune_keeps_the_chain_checkable(self):
        self.log.record("old", category="ui", username="ada")
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute("UPDATE audit SET at = '2000-01-01T00:00:00.000+00:00'")
        self.log.record("new", category="ui", username="ada")
        self.assertEqual(self.log.prune(30), 1)
        remaining = [r["action"] for r in self.log.query()]
        self.assertNotIn("old", remaining)
        self.assertTrue(self.log.verify()[0])


class SessionStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = UserStore(Path(self.tmp.name) / "users.db")
        self.user = self.store.create("ada", PASSWORD, "analyst")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sessions_end(self):
        token, live = self.store.start_session(self.user, 1)
        self.assertEqual(self.store.check_session(token, 60).id, live.id)
        self.assertNotIn(token, live.id)  # only the digest is stored
        self.store.end_session(live.ref, "test")
        self.assertIsNone(self.store.check_session(token, 60))

    def test_a_wildcard_reference_ends_nothing(self):
        tokens = [self.store.start_session(self.user, 1)[0] for _ in range(3)]
        for ref in ("____________", "%%%%%%%%%%%%", "abc%"):
            self.assertEqual(self.store.end_session(ref, "test"), 0)
        self.assertTrue(all(self.store.check_session(t, 60) for t in tokens))

    def test_idle_and_expiry(self):
        token, live = self.store.start_session(self.user, 1)
        stale = (datetime.now(timezone.utc) - timedelta(minutes=90)).isoformat(timespec="seconds")
        with closing(sqlite3.connect(self.store.path)) as con, con:
            con.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (stale, live.id))
        self.assertIsNone(self.store.check_session(token, 60))
        token, live = self.store.start_session(self.user, 0)
        self.assertIsNone(self.store.check_session(token, 0))

    def test_password_role_and_disable_end_sessions(self):
        for change in (lambda: self.store.set_password(self.user.id, "another-long-phrase"),
                       lambda: self.store.update(self.user.id, role="viewer"),
                       lambda: self.store.update(self.user.id, active=False)):
            token, _ = self.store.start_session(self.store.get(self.user.id), 1)
            change()
            self.assertIsNone(self.store.check_session(token, 60))


class HardeningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = create_app(replace(MOCK, audit_db_path=str(Path(cls.tmp.name) / "audit.db"), max_request_mb=1))
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.deps = signed_in_client(cls.app, "admin").get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        cls.tmp.cleanup()

    def events(self, **kw):
        return self.app.audit.query(Filters(**kw))

    def test_security_headers(self):
        client = signed_in_client(self.app, "viewer")
        for path in ("/login", "/dashboard"):
            resp = self.app.server.test_client().get("/login") if path == "/login" else client.get(path)
            with self.subTest(path=path):
                self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
                self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(resp.headers["Cache-Control"], "no-store")
                csp = resp.headers["Content-Security-Policy"]
                self.assertIn("frame-ancestors 'none'", csp)
                self.assertNotIn("'unsafe-inline'", csp.split("script-src", 1)[1].split(";")[0])

    def test_csp_allows_exactly_the_pages_inline_scripts(self):
        resp = signed_in_client(self.app, "viewer").get("/dashboard")
        body = resp.get_data()
        inline = [s for s in re.findall(rb"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", body, re.S) if s.strip()]
        self.assertTrue(inline)  # Dash's start-up script
        for script in inline:
            digest = base64.b64encode(hashlib.sha256(script).digest()).decode()
            self.assertIn(f"'sha256-{digest}'", resp.headers["Content-Security-Policy"])

    def test_csp_allows_only_the_apps_own_inline_scripts(self):
        """A script that reached a page some other way (a page echoing what someone typed) gets no hash, so it doesn't run."""
        from dashboard import security

        page = signed_in_client(self.app, "viewer").get("/dashboard").get_data()
        evil = b"fetch('/x?c=' + document.cookie)"
        injected = page.replace(b"</body>", b"<script>" + evil + b"</script></body>")
        evil_hash = "'sha256-" + base64.b64encode(hashlib.sha256(evil).digest()).decode() + "'"
        with self.app.server.test_request_context("/echo"):
            own = security._allowed_hashes(self.app.server, page)
            with self.assertLogs("dashboard.security", "WARNING"):
                allowed = security._allowed_hashes(self.app.server, injected)
        self.assertEqual(len(own), 4)          # Dash's own: the start-up and clientside scripts, and its JSON config
        self.assertEqual(allowed, own)
        self.assertNotIn(evil_hash, allowed)

    def test_cross_site_posts_are_refused(self):
        client = self.app.server.test_client()
        token = _csrf(client)
        resp = client.post("/login", data={"csrf": token, "username": "x", "password": "y"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(resp.status_code, 403)
        admin = signed_in_client(self.app, "admin")
        resp = admin.post("/_dash-update-component", data="{}", content_type="application/json", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(any(e["action"] == "cross-site request" for e in self.events(category="security")))
        same = client.post("/login", data={"csrf": token, "username": "x", "password": "wrong-password"}, headers={"Origin": "http://localhost"})
        self.assertEqual(same.status_code, 401)  # same site: an ordinary failed sign-in

    def test_oversized_requests_are_refused(self):
        client = signed_in_client(self.app, "analyst")
        resp = client.post("/_dash-update-component", data=b"x" * (2 * 1024 * 1024), content_type="application/json")
        self.assertEqual(resp.status_code, 413)

    def test_setup_refuses_proxied_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(replace(MOCK, users_db_path=str(Path(tmp) / "users.db"), audit_db_path=str(Path(tmp) / "audit.db")))
            try:
                client = app.server.test_client()
                self.assertEqual(client.get("/setup", headers={"X-Forwarded-For": "203.0.113.9"}).status_code, 403)
            finally:
                app.db.close()

    def test_password_spraying_from_one_address_is_stopped(self):
        client = self.app.server.test_client()
        token = _csrf(client)
        env = {"REMOTE_ADDR": "198.51.100.7"}
        for i in range(30):
            client.post("/login", data={"csrf": token, "username": f"spray-{i}", "password": "Summer2026!"}, environ_base=env)
        user = account(self.app, "analyst")
        resp = client.post("/login", data={"csrf": token, "username": user.username, "password": PASSWORD}, environ_base=env)
        self.assertIn("Too many failed attempts", resp.get_data(as_text=True))

    def test_sign_out_ends_the_session_for_good(self):
        user = account(self.app, "reviewer")
        client = self.app.server.test_client()
        sign_in(self.app, client, user)
        with client.session_transaction() as s:
            stolen = dict(s)
        client.get("/logout")
        replay = self.app.server.test_client()
        with replay.session_transaction() as s:
            s.update(stolen)
        self.assertEqual(replay.get("/_dash-layout").status_code, 401)

    def test_sign_in_is_logged(self):
        client = self.app.server.test_client()
        user = account(self.app, "viewer")
        client.post("/login", data={"csrf": _csrf(client), "username": user.username, "password": "not-the-password"})
        client.post("/login", data={"csrf": _csrf(client), "username": user.username, "password": PASSWORD})
        outcomes = [e["outcome"] for e in self.events(username=user.username, category="auth") if e["action"] == "sign in"]
        self.assertIn("ok", outcomes)
        self.assertIn("failed", outcomes)
        ok = next(e for e in self.events(username=user.username, category="auth") if e["outcome"] == "ok")
        self.assertEqual(ok["ip"], "127.0.0.1")
        self.assertTrue(ok["session"])

    def test_pages_controls_and_refusals_are_logged_without_values(self):
        analyst = signed_in_client(self.app, "analyst")
        _fire(analyst, self.deps, "_pages_content", {("_pages_location", "pathname"): "/trends", ("_pages_location", "search"): ""})
        _fire(analyst, self.deps, "_pages_content", {("_pages_location", "pathname"): "/users", ("_pages_location", "search"): ""})
        other_tab = signed_in_client(self.app, "analyst")  # controls used just as a page opens count as the page loading
        _fire(other_tab, self.deps, "users-table.data", {("users-create", "n_clicks"): 1, ("users-new-password", "value"): "secret-typed-value"})
        mine = self.events(username="test-analyst", limit=50)
        self.assertTrue(any(e["category"] == "page" and e["target"] == "/trends" for e in mine))
        self.assertTrue(any(e["category"] == "security" and e["target"] == "/users" and e["outcome"] == "denied" for e in mine))
        self.assertTrue(any(e["category"] == "security" and e["action"] == "run callback" for e in mine))
        self.assertTrue(any(e["category"] == "ui" and "users-create" in e["target"] for e in mine))
        self.assertNotIn("secret-typed-value", json.dumps(self.app.audit.query()))

    def test_account_admin_is_logged(self):
        admin = signed_in_client(self.app, "admin")
        values = {("users-create", "n_clicks"): 1, ("users-new-username", "value"): "test-logged", ("users-new-password", "value"): PASSWORD,
                  ("users-new-role", "value"): "viewer"}
        _fire(admin, self.deps, "users-table.data", values)
        made = self.events(username="test-admin", category="admin")
        self.assertTrue(any(e["action"] == "create account" and e["target"] == "test-logged" for e in made))

    def test_admins_cant_reset_their_own_password_on_the_users_page(self):
        admin = signed_in_client(self.app, "admin")
        me = account(self.app, "admin")
        resp = _fire(admin, self.deps, "users-table.data", {("users-reset", "n_clicks"): 1, ("users-pick", "value"): me.id,
                                                            ("users-reset-password", "value"): "hijacked-pass-phrase"},
                     changed="users-reset.n_clicks")
        self.assertIn("use My account", resp.get_data(as_text=True))
        self.assertIsNotNone(self.app.users.authenticate(me.username, PASSWORD))

    def test_only_admins_read_the_activity_log(self):
        values = {("audit-period", "value"): "24h"}
        self.assertEqual(_fire(signed_in_client(self.app, "reviewer"), self.deps, "audit-table.data", values).status_code, 204)
        resp = _fire(signed_in_client(self.app, "admin"), self.deps, "audit-table.data", values)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("sign in", resp.get_data(as_text=True))

    def test_admin_ends_a_session(self):
        victim = self.app.users.find("test-ended") or self.app.users.create("test-ended", PASSWORD, "analyst")
        client = self.app.server.test_client()
        live = sign_in(self.app, client, victim)
        resp = _fire(signed_in_client(self.app, "admin"), self.deps, "audit-session-msg.children",
                     {("audit-end", "submit_n_clicks"): 1, ("audit-session-pick", "value"): live.ref}, changed="audit-end.submit_n_clicks")
        self.assertIn("Ended test-ended", resp.get_data(as_text=True))
        self.assertEqual(client.get("/_dash-layout").status_code, 401)

    def test_admins_cant_end_root_sessions(self):
        root = account(self.app, "root")
        live = sign_in(self.app, self.app.server.test_client(), root)
        resp = _fire(signed_in_client(self.app, "admin"), self.deps, "audit-session-msg.children",
                     {("audit-end", "submit_n_clicks"): 1, ("audit-session-pick", "value"): live.ref}, changed="audit-end.submit_n_clicks")
        self.assertIn("Only root", resp.get_data(as_text=True))

    def test_health_check_hides_details_from_the_public(self):
        public = self.app.server.test_client().get("/healthz").get_json()
        self.assertEqual(set(public), {"ok"})
        self.assertIn("database", signed_in_client(self.app, "admin").get("/healthz").get_json())


class CallbackFuzzTest(unittest.TestCase):
    """No callback crashes on a value of the wrong type (a hand-made request can send any JSON): scripts/callback_fuzz.py
    runs the full sweep (every role, more kinds of junk); this runs the quick one."""

    def test_no_callback_crashes_on_junk_input(self):
        import sys
        from unittest import mock

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import callback_fuzz

        app, client = callback_fuzz.build("root")
        try:
            with mock.patch.dict(callback_fuzz.JUNK, clear=True, values={"dict": {"x": 1}, "huge": 10 ** 18}):
                crashed = callback_fuzz.sweep(app, client)
        finally:
            app.db.close()
        self.assertEqual(crashed, [], "\n".join(f"{o}: {k}: {e}" for o, k, e in crashed))


class ThrottleTest(unittest.TestCase):
    def test_every_process_counts_failures_together_and_names_arent_stored(self):
        import sqlite3
        from contextlib import closing
        from unittest import mock

        from dashboard.auth import _Failures, _Throttle

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "users.db"
            one = _Throttle(_Failures(db, "s3cret"), "name", 5, 900.0)       # two server processes on one users database
            two = _Throttle(_Failures(db, "s3cret"), "name", 5, 900.0)
            for throttle in (one, two, one, two, one):
                throttle.fail("alice")
            self.assertTrue(two.locked("alice") and one.locked("alice"))
            self.assertFalse(one.locked("bob"))
            with closing(sqlite3.connect(db)) as con:
                keys = [k for (k,) in con.execute("SELECT key FROM sign_in_failures")]
            self.assertEqual(len(keys), 5)
            self.assertFalse([k for k in keys if "alice" in k])                # only an HMAC of the name is kept
            one.clear("alice")
            self.assertFalse(two.locked("alice"))
            later = time.time() + 3600                                         # an hour on, a spray of names leaves nothing behind
            for i in range(50):
                one.fail(f"name{i}")
            with mock.patch("dashboard.auth.time.time", lambda: later):
                one.fail("last")
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM sign_in_failures").fetchone()[0], 1)


class JobsTest(unittest.TestCase):
    def test_only_the_owner_sees_a_job(self):
        job = jobs.submit(lambda: "secret result", owner=1)
        while jobs.status(job, owner=1)["state"] == "running":
            time.sleep(0.01)
        self.assertEqual(jobs.status(job, owner=1)["result"], "secret result")
        self.assertEqual(jobs.status(job, owner=2), {"state": "unknown"})

    def test_a_failed_jobs_error_shows_only_messages_meant_for_people(self):
        from ai.providers import AIError

        def fail(error):
            """Raise `error` in the background."""
            raise error

        cases = [(OSError(r"[Errno 13] Permission denied: 'C:\\data\\versions\\v7.duckdb'"), False),
                 (KeyError("internal_key"), False), (RuntimeError("raw runtime error"), False),
                 (ValueError("Please upload a PDF."), True), (AIError("The AI model is busy."), True)]
        with self.assertLogs("utils.jobs", "INFO") as logged:
            for error, meant in cases:
                job = jobs.submit(fail, error, owner="me")
                while jobs.status(job, owner="me")["state"] == "running":
                    time.sleep(0.01)
                state = jobs.status(job, owner="me")
                self.assertEqual(state["state"], "failed")
                self.assertEqual(state["error"], str(error) if meant else jobs.UNEXPECTED, error)
            time.sleep(0.05)  # the log line is written as the job ends
        self.assertIn("Permission denied", "\n".join(logged.output))  # the details are kept for an administrator
        self.assertIn("Traceback", "\n".join(logged.output))

    def test_one_person_cant_fill_the_shared_workers(self):
        import threading

        release = threading.Event()
        held = [jobs.submit(release.wait, 10, owner="greedy") for _ in range(jobs.MAX_PER_OWNER)]
        try:
            with self.assertRaises(jobs.Busy):
                jobs.submit(release.wait, 10, owner="greedy")
            other = jobs.submit(lambda: "fine", owner="someone else")  # everyone else still gets in line
        finally:
            release.set()
        for job in held + [other]:
            while jobs.status(job, owner="greedy" if job in held else "someone else")["state"] == "running":
                time.sleep(0.01)
        self.assertEqual(jobs.status(other, owner="someone else")["result"], "fine")
        jobs.status(jobs.submit(lambda: None, owner="greedy"), owner="greedy")  # finished jobs don't count


class UploadTest(unittest.TestCase):
    def test_decompression_bombs_are_refused(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/worksheets/sheet1.xml", b"0" * (50 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, "unpacks to far more"):
            tabular.read_upload("bomb.xlsx", buf.getvalue())

    def test_non_zip_excel_is_refused(self):
        with self.assertRaisesRegex(ValueError, "valid Excel"):
            tabular.read_upload("fake.xlsx", b"not a zip")


if __name__ == "__main__":
    unittest.main()
