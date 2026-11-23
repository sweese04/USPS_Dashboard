"""Google sign-in and Drive, against a fake Google (real RS256 tokens from a test key). Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import base64
import json
import sqlite3
import tempfile
import time
import unittest
import urllib.parse
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from auth import google
from dashboard.factory import create_app
from tests.support import MOCK, PASSWORD, account, signed_in_client
from tests.test_auth import _fire

CLIENT_ID = "test-client.apps.googleusercontent.com"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class FakeGoogle:
    """Answers the HTTP calls auth/google.py makes; issues ID tokens signed with its own RSA key."""

    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims: dict = {}
        self.refresh_token = "refresh-secret-123"
        self.requests: list[tuple[str, str, bytes]] = []
        self.refresh_ok = True

    def jwks(self, key=None) -> dict:
        numbers = (key or self.key).public_key().public_numbers()
        to_b64 = lambda n: _b64(n.to_bytes((n.bit_length() + 7) // 8, "big"))  # noqa: E731
        return {"keys": [{"kty": "RSA", "kid": "k1", "alg": "RS256", "n": to_b64(numbers.n), "e": to_b64(numbers.e)}]}

    def id_token(self, key=None, **overrides) -> str:
        now = int(time.time())
        claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "g-123", "email": "ada@example.org",
                  "email_verified": True, "name": "Ada L", "iat": now, "exp": now + 3600, "hd": "example.org", **self.claims, **overrides}
        head = _b64(json.dumps({"alg": "RS256", "kid": "k1", "typ": "JWT"}).encode())
        body = _b64(json.dumps(claims).encode())
        sig = (key or self.key).sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{head}.{body}.{_b64(sig)}"

    def __call__(self, method, url, data=None, headers=None, timeout=20.0):
        self.requests.append((method, url, data or b""))
        form = dict(urllib.parse.parse_qsl((data or b"").decode(errors="replace"))) if method == "POST" else {}
        if url == google.JWKS_URL:
            return 200, json.dumps(self.jwks()).encode()
        if url == google.TOKEN_URL and form.get("grant_type") == "authorization_code":
            return 200, json.dumps({"id_token": self.id_token(), "access_token": "a", "refresh_token": self.refresh_token}).encode()
        if url == google.TOKEN_URL and form.get("grant_type") == "refresh_token":
            if not self.refresh_ok:
                return 400, b'{"error": "invalid_grant"}'
            return 200, b'{"access_token": "drive-access"}'
        if url.startswith(google.DRIVE_FILES_URL) and method == "GET":
            return 200, b'{"files": []}'
        if url.startswith(google.DRIVE_FILES_URL) and method == "POST":
            return 200, b'{"id": "folder-1"}'
        if url.startswith(google.DRIVE_UPLOAD_URL):
            return 200, json.dumps({"id": "file-9", "name": "uploaded", "webViewLink": "https://drive.google.com/file/d/file-9/view"}).encode()
        if url == google.REVOKE_URL:
            return 200, b"{}"
        return 404, b"{}"


class GoogleTestCase(unittest.TestCase):
    MODE = "both"
    DOMAINS: tuple = ()
    SIGNUP = ""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.cfg = replace(MOCK, users_db_path=str(root / "users.db"), audit_db_path=str(root / "audit.db"), google_client_id=CLIENT_ID,
                          google_client_secret="shh", auth_mode=cls.MODE, google_allowed_domains=cls.DOMAINS, google_signup_role=cls.SIGNUP)
        cls.app = create_app(cls.cfg)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        cls.tmp.cleanup()

    def setUp(self):
        self.fake = FakeGoogle()
        self._real = google.transport
        google.transport = self.fake
        google._jwks.update(keys={}, fetched=0.0)

    def tearDown(self):
        google.transport = self._real

    def google_sign_in(self, client, next_path="/topics", **claims):
        """Run the whole browser round trip; returns the callback's response."""
        start = client.get(f"/auth/google/login?next={next_path}")
        self.assertEqual(start.status_code, 302)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(start.headers["Location"]).query))
        with client.session_transaction() as session:
            nonce = session["g_flow"]["nonce"]
        self.fake.claims = {"nonce": nonce, **claims}
        return client.get(f"/auth/google/callback?state={query['state']}&code=the-code")


class TokenVerificationTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGoogle()
        self._real, google.transport = google.transport, self.fake
        google._jwks.update(keys={}, fetched=0.0)
        self.cfg = google.GoogleConfig(CLIENT_ID, "shh")

    def tearDown(self):
        google.transport = self._real

    def test_a_good_token_names_the_account(self):
        identity = google.verify_id_token(self.cfg, self.fake.id_token(nonce="n1"), "n1")
        self.assertEqual((identity.sub, identity.email, identity.domain), ("g-123", "ada@example.org", "example.org"))

    def test_every_claim_is_checked(self):
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        bad = {
            "forged signature": self.fake.id_token(key=other_key, nonce="n1"),
            "another app": self.fake.id_token(aud="someone-else", nonce="n1"),
            "expired": self.fake.id_token(exp=int(time.time()) - 3600, nonce="n1"),
            "another issuer": self.fake.id_token(iss="https://evil.example", nonce="n1"),
            "replayed": self.fake.id_token(nonce="old-nonce"),
            "unverified email": self.fake.id_token(email_verified=False, nonce="n1"),
            "garbage": "not.a.token",
        }
        for reason, token in bad.items():
            with self.subTest(reason), self.assertRaises(google.GoogleError):
                google.verify_id_token(self.cfg, token, "n1")

    def test_the_workspace_domain_is_enforced(self):
        cfg = google.GoogleConfig(CLIENT_ID, "shh", ("example.org",))
        google.verify_id_token(cfg, self.fake.id_token(nonce="n"), "n")
        with self.assertRaises(google.GoogleError):  # a personal account claiming the domain's email has no `hd`
            google.verify_id_token(cfg, self.fake.id_token(nonce="n", hd=None), "n")
        with self.assertRaises(google.GoogleError):
            google.verify_id_token(cfg, self.fake.id_token(nonce="n", hd="other.org"), "n")


class GoogleSignInTest(GoogleTestCase):
    def test_signs_in_the_account_with_that_email_and_pins_it(self):
        user = self.app.users.create("ada", PASSWORD, "analyst", email="Ada@Example.org")
        client = self.app.server.test_client()
        resp = self.google_sign_in(client, "/compare")
        self.assertEqual(resp.headers["Location"], "/compare")
        self.assertEqual(client.get("/_dash-layout").status_code, 200)  # signed in
        self.assertTrue(self.app.users.get(user.id).google_linked)
        # A different Google account using the same email later is refused: the account is pinned to the first.
        other = self.google_sign_in(self.app.server.test_client(), sub="g-999")
        self.assertEqual(other.headers["Location"], "/login")

    def test_unknown_people_are_refused_with_a_message(self):
        client = self.app.server.test_client()
        resp = self.google_sign_in(client, email="stranger@example.org", sub="g-555")
        self.assertEqual(resp.headers["Location"], "/login")
        self.assertIn("No dashboard account uses stranger@example.org", client.get("/login").get_data(as_text=True))
        self.assertEqual(client.get("/_dash-layout").status_code, 401)

    def test_a_forged_or_replayed_callback_is_refused(self):
        self.app.users.create("eve", PASSWORD, "viewer", email="eve@example.org")
        client = self.app.server.test_client()
        client.get("/auth/google/login")
        self.fake.claims = {"email": "eve@example.org", "sub": "g-eve"}
        resp = client.get("/auth/google/callback?state=guessed&code=x")
        self.assertEqual(resp.headers["Location"], "/login")
        self.assertEqual(client.get("/_dash-layout").status_code, 401)
        fresh = self.app.server.test_client()  # no flow in this browser's session at all (login CSRF)
        self.assertEqual(fresh.get("/auth/google/callback?state=x&code=y").headers["Location"], "/login")

    def test_disabled_accounts_cant_sign_in(self):
        user = self.app.users.create("dora", PASSWORD, "viewer", email="dora@example.org")
        self.app.users.update(user.id, active=False)
        client = self.app.server.test_client()
        self.google_sign_in(client, email="dora@example.org", sub="g-dora")
        self.assertEqual(client.get("/_dash-layout").status_code, 401)

    def test_both_buttons_on_the_login_page(self):
        page = self.app.server.test_client().get("/login").get_data(as_text=True)
        self.assertIn("Sign in with Google", page)
        self.assertIn('name="password"', page)

    def test_changing_an_email_unpins_and_signs_out(self):
        user = self.app.users.create("finn", PASSWORD, "viewer", email="finn@example.org")
        client = self.app.server.test_client()
        self.google_sign_in(client, email="finn@example.org", sub="g-finn")
        self.app.users.set_email(user.id, "finn2@example.org")
        self.assertFalse(self.app.users.get(user.id).google_linked)
        self.assertEqual(client.get("/_dash-layout").status_code, 401)


class GoogleOnlyModeTest(GoogleTestCase):
    MODE = "google"
    DOMAINS = ("example.org",)
    SIGNUP = "viewer"

    def test_password_sign_in_is_off(self):
        account(self.app, "analyst")
        client = self.app.server.test_client()
        page = client.get("/login").get_data(as_text=True)
        self.assertNotIn('name="password"', page)
        with client.session_transaction() as session:  # a valid form token, so only the mode can be what refuses it
            session["csrf"] = "t"
        resp = client.post("/login", data={"username": "test-analyst", "password": PASSWORD, "csrf": "t"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(client.get("/_dash-layout").status_code, 401)

    def test_first_sign_in_makes_a_viewer_account(self):
        client = self.app.server.test_client()
        self.google_sign_in(client, email="new.person@example.org", sub="g-new", name="New Person")
        user = self.app.users.find_by_email("new.person@example.org")
        self.assertEqual((user.username, user.role), ("new.person", "viewer"))
        self.assertEqual(client.get("/_dash-layout").status_code, 200)

    def test_other_domains_are_refused(self):
        client = self.app.server.test_client()
        self.google_sign_in(client, email="someone@gmail.com", sub="g-gmail", hd=None)
        self.assertIsNone(self.app.users.find_by_email("someone@gmail.com"))
        self.assertEqual(client.get("/_dash-layout").status_code, 401)


class AdminSignupRoleIgnoredTest(GoogleTestCase):
    SIGNUP = "admin"  # not allowed: automatic accounts are never administrators

    def test_no_account_is_made(self):
        self.google_sign_in(self.app.server.test_client(), email="boss@example.org", sub="g-boss")
        self.assertIsNone(self.app.users.find_by_email("boss@example.org"))


class GoogleOffTest(unittest.TestCase):
    def test_routes_dont_exist_without_credentials(self):
        app = create_app(MOCK)
        try:
            client = app.server.test_client()
            self.assertEqual(client.get("/auth/google/login").status_code, 404)
            self.assertEqual(client.get("/auth/google/callback?state=x").status_code, 404)
            self.assertNotIn("Sign in with Google", client.get("/login").get_data(as_text=True))
        finally:
            app.db.close()


class DriveTest(GoogleTestCase):
    def connect(self, client):
        start = client.get("/auth/google/drive")
        self.assertEqual(start.status_code, 302)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(start.headers["Location"]).query))
        self.assertIn(google.DRIVE_SCOPE, query["scope"])
        self.assertEqual(query["access_type"], "offline")
        self.fake.claims = {"email": "ada@example.org", "sub": "g-drive"}
        return client.get(f"/auth/google/callback?state={query['state']}&code=c")

    def test_connect_save_and_disconnect(self):
        client = signed_in_client(self.app, "analyst")
        user = self.app.users.find("test-analyst")
        self.assertEqual(self.connect(client).headers["Location"], "/files?tab=drive")  # back on My files' Google Drive tab
        with closing(sqlite3.connect(self.cfg.users_db_path)) as con:
            stored = con.execute("SELECT refresh_token FROM google_tokens WHERE user_id = ?", (user.id,)).fetchone()[0]
        self.assertNotIn(self.fake.refresh_token, stored)  # encrypted at rest

        item = self.app.library.save_bytes(user, "sheet", "volumes.csv", b"Class,2025\nFirst-Class Mail,44\n", meta={"filename": "volumes.csv"})
        deps = client.get("/_dash-dependencies").get_json()
        resp = _fire(client, deps, "files-drive-msg.children", {("files-drive-save", "n_clicks"): 1, ("files-selected", "data"): item.id})
        self.assertIn("Saved", resp.get_data(as_text=True))
        upload = next(body for method, url, body in self.fake.requests if url.startswith(google.DRIVE_UPLOAD_URL))
        self.assertIn(google.SHEETS_MIME.encode(), upload)  # spreadsheets become Google Sheets
        self.assertIn(b"First-Class Mail,44", upload)

        _fire(client, deps, "files-drive-status.children", {("files-drive-disconnect", "submit_n_clicks"): 1})
        self.assertIsNone(self.app.server.extensions["cx_drive"].get(user.id))
        self.assertTrue(any(url == google.REVOKE_URL for _, url, _ in self.fake.requests))

    def test_someone_elses_file_cant_be_sent_to_drive(self):
        client = signed_in_client(self.app, "viewer")
        self.connect(client)
        owner = account(self.app, "reviewer")
        theirs = self.app.library.save_bytes(owner, "report", "Theirs", b"%PDF-1.4 private")
        deps = client.get("/_dash-dependencies").get_json()
        resp = _fire(client, deps, "files-drive-msg.children", {("files-drive-save", "n_clicks"): 1, ("files-selected", "data"): theirs.id})
        self.assertIn("doesn't exist", resp.get_data(as_text=True))
        self.assertFalse(any(url.startswith(google.DRIVE_UPLOAD_URL) for _, url, _ in self.fake.requests))

    def test_revoked_access_asks_to_reconnect(self):
        client = signed_in_client(self.app, "root")
        user = self.app.users.find("test-root")
        self.connect(client)
        self.fake.refresh_ok = False
        with self.assertRaises(google.DriveNotConnected):
            google.upload(self.app.server.extensions["cx_google"], self.app.server.extensions["cx_drive"], user.id, "x", b"x", "text/csv")
        self.assertIsNone(self.app.server.extensions["cx_drive"].get(user.id))


if __name__ == "__main__":
    unittest.main()
