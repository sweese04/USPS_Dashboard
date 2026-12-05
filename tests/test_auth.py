"""Accounts and sign-in. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from auth.users import PERMISSIONS, ROLES, UserError, UserStore, assignable_roles, role_can
from dashboard.factory import create_app
from tests.support import MOCK, PASSWORD, account, sign_in, signed_in_client


class UserStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = UserStore(Path(self.tmp.name) / "users.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_passwords_are_hashed_and_checked(self):
        user = self.store.create("Ada", PASSWORD, "analyst", "Ada L.")
        self.assertEqual((user.username, user.role, user.name), ("Ada", "analyst", "Ada L."))
        self.assertIsNone(self.store.authenticate("ada", "wrong-password"))
        signed_in = self.store.authenticate("ada", PASSWORD)  # usernames ignore case
        self.assertEqual(signed_in.id, user.id)
        self.assertIsNotNone(signed_in.last_login)
        raw = (Path(self.tmp.name) / "users.db").read_bytes()
        self.assertNotIn(PASSWORD.encode(), raw)

    def test_rules(self):
        self.store.create("ada", PASSWORD)
        for args in (("ada", PASSWORD), ("a", PASSWORD), ("bad name", PASSWORD), ("bob", "short"), ("bob", PASSWORD, "superuser")):
            with self.subTest(args=args), self.assertRaises(UserError):
                self.store.create(*args)

    def test_permissions(self):
        can = {role: {p for p in PERMISSIONS if role_can(role, p)} for role in ROLES}
        self.assertEqual(can["viewer"], {"explore", "explain", "publish"})
        self.assertEqual(can["analyst"], {"explore", "explain", "workspace", "ai", "contribute", "publish"})
        self.assertEqual(can["reviewer"], {"explore", "explain", "workspace", "ai", "contribute", "review", "publish"})
        self.assertEqual(can["admin"], {"explore", "explain", "workspace", "ai", "manage_users", "audit", "publish", "manage_library"})  # IT: no proposing or approving data
        self.assertEqual(can["root"], set(PERMISSIONS))
        viewer = self.store.create("vic", PASSWORD, "viewer")
        disabled = self.store.update(viewer.id, active=False)
        self.assertFalse(disabled.can("explore"))
        self.assertIsNone(self.store.authenticate("vic", PASSWORD))

    def test_only_root_manages_admins(self):
        admin = self.store.create("ann", PASSWORD, "admin")
        root = self.store.create("rob", PASSWORD, "root")
        self.assertEqual(assignable_roles(admin), ("viewer", "analyst", "reviewer"))
        self.assertEqual(assignable_roles(root), ROLES)
        self.assertEqual(assignable_roles(self.store.create("ana", PASSWORD, "analyst")), ())

    def test_last_root_is_protected(self):
        root = self.store.create("rob", PASSWORD, "root")
        for change in (lambda: self.store.update(root.id, role="admin"), lambda: self.store.update(root.id, active=False),
                       lambda: self.store.delete(root.id)):
            with self.assertRaises(UserError):
                change()
        other = self.store.create("ria", PASSWORD, "root")
        self.store.update(root.id, role="analyst")  # fine once another root exists
        with self.assertRaises(UserError):
            self.store.delete(other.id)

    def test_password_reset_rotates_session_key(self):
        user = self.store.create("ada", PASSWORD)
        changed = self.store.set_password(user.id, "another-password")
        self.assertNotEqual(user.session_key, changed.session_key)
        self.assertTrue(self.store.verify(user.id, "another-password"))
        self.assertFalse(self.store.verify(user.id, PASSWORD))


def _csrf(client, path="/login") -> str:
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).get_data(as_text=True)).group(1)


def _fire(client, deps, output_part: str, values: dict, changed: str = ""):
    dep = next(d for d in deps if output_part in d["output"] and not d.get("clientside_function"))
    prop = lambda i: {"id": i["id"], "property": i["property"], "value": values.get((i["id"], i["property"]))}  # noqa: E731
    outputs = [{"id": p.rsplit(".", 1)[0], "property": p.rsplit(".", 1)[1]} for p in dep["output"].strip(".").split("...")]
    payload = {
        "output": dep["output"], "outputs": outputs if dep["output"].startswith("..") else outputs[0],
        "inputs": [prop(i) for i in dep["inputs"]], "state": [prop(i) for i in dep["state"]],
        "changedPropIds": [changed or f"{dep['inputs'][0]['id']}.{dep['inputs'][0]['property']}"],
    }
    return client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")


class SignInTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.admin = account(cls.app, "admin")
        cls.deps = signed_in_client(cls.app).get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def setUp(self):
        self.client = self.app.server.test_client()

    def test_signed_out_requests_are_turned_away(self):
        resp = self.client.get("/topics")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["Location"], "/login?next=/topics")
        self.assertEqual(self.client.get("/_dash-layout").status_code, 401)
        self.assertEqual(self.client.post("/_dash-update-component", json={}).status_code, 401)
        for public in ("/login", "/healthz", "/assets/auth.css"):
            with self.subTest(path=public), self.client.get(public) as resp:
                self.assertEqual(resp.status_code, 200)

    def test_login_and_logout(self):
        resp = self.client.post("/login", data={"csrf": _csrf(self.client), "username": "test-admin", "password": PASSWORD, "next": "/trends"})
        self.assertEqual((resp.status_code, resp.headers["Location"]), (302, "/trends"))
        self.assertEqual(self.client.get("/_dash-layout").status_code, 200)
        self.assertEqual(self.client.get("/login").headers["Location"], "/dashboard")  # already signed in
        self.client.get("/logout")
        self.assertEqual(self.client.get("/_dash-layout").status_code, 401)

    def test_bad_login(self):
        token = _csrf(self.client)
        wrong = self.client.post("/login", data={"csrf": token, "username": "test-admin", "password": "nope-nope"})
        self.assertEqual(wrong.status_code, 401)
        self.assertIn("match an enabled account", wrong.get_data(as_text=True))
        forged = self.client.post("/login", data={"csrf": "forged", "username": "test-admin", "password": PASSWORD})
        self.assertEqual(forged.status_code, 401)

    def test_next_stays_on_site(self):
        for target in ("//evil.example", "https://evil.example/", "/\\evil.example", "/logout"):
            with self.subTest(target=target):
                client = self.app.server.test_client()
                resp = client.post("/login", data={"csrf": _csrf(client), "username": "test-admin", "password": PASSWORD, "next": target})
                self.assertEqual(resp.headers["Location"], "/dashboard")

    def test_repeated_failures_lock_the_name(self):
        user = self.app.users.find("test-locked") or self.app.users.create("test-locked", PASSWORD, "viewer")
        token = _csrf(self.client)
        for _ in range(5):
            self.client.post("/login", data={"csrf": token, "username": user.username, "password": "wrong-password"})
        resp = self.client.post("/login", data={"csrf": token, "username": user.username, "password": PASSWORD})
        self.assertEqual(resp.status_code, 401)
        self.assertIn("Too many failed attempts", resp.get_data(as_text=True))

    def test_password_reset_ends_other_sessions(self):
        user = self.app.users.find("test-reset") or self.app.users.create("test-reset", PASSWORD, "viewer")
        client = self.app.server.test_client()
        sign_in(self.app, client, user)
        self.assertEqual(client.get("/_dash-layout").status_code, 200)
        self.app.users.set_password(user.id, "a-new-password")
        self.assertEqual(client.get("/_dash-layout").status_code, 401)


class RoleTest(unittest.TestCase):
    STATE = {"reports": [], "year_min": 2019, "year_max": 2024}

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst", "reviewer", "admin", "root")}
        # Root's map has every callback (other roles' maps leave out pages they can't open), so the tests can craft a
        # direct call to any callback, as an attacker who read the source could, and check the server refuses it.
        cls.deps = cls.clients["root"].get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def page(self, role: str, path: str) -> str:
        resp = _fire(self.clients[role], self.deps, "_pages_content", {("_pages_location", "pathname"): path, ("_pages_location", "search"): ""})
        self.assertEqual(resp.status_code, 200)
        return json.dumps(resp.get_json())

    def test_sidebar_shows_only_what_the_role_can_open(self):
        def links(role):
            return set(re.findall(r'"href": ?"(/[a-z-]*)"', json.dumps(self.clients[role].get("/_dash-layout").get_json())))

        self.assertIn("/dashboard", links("viewer"))
        self.assertNotIn("/trends", links("viewer"))
        self.assertNotIn("/requests", links("viewer"))
        self.assertIn("/trends", links("analyst"))
        self.assertIn("/requests", links("analyst"))
        self.assertNotIn("/users", links("analyst"))
        self.assertIn("/users", links("admin"))
        self.assertNotIn("/requests", links("admin"))  # IT doesn't propose or review data
        self.assertTrue({"/users", "/requests", "/builder", "/add-data", "/trends"} <= links("root"))
        for gone in ("/topics", "/overview", "/tables"):  # folded into the Dashboard, the Report Library and Trends
            self.assertNotIn(gone, links("root"))

    def test_sidebar_has_no_filters(self):
        shell = json.dumps(self.clients["analyst"].get("/_dash-layout").get_json())
        for gone in ("filter-reports", "filter-years", "filter-reset"):
            self.assertNotIn(gone, shell)
        self.assertIn("refresh-btn", shell)  # Refresh data moved to the top bar

    def test_the_home_page_is_the_dashboard_for_every_role(self):
        for role in ("viewer", "analyst", "admin", "root"):
            with self.subTest(role=role):
                with self.clients[role].get("/") as resp:
                    self.assertEqual((resp.status_code, resp.headers["Location"]), (302, "/dashboard"))
                self.assertNotIn("No access", self.page(role, "/dashboard"))

    def test_sign_in_lands_on_the_dashboard(self):
        client = self.app.server.test_client()
        for target in (None, "/"):
            with self.subTest(next=target):
                data = {"csrf": _csrf(client), "username": "test-admin", "password": PASSWORD, **({"next": target} if target else {})}
                self.assertEqual(client.post("/login", data=data).headers["Location"], "/dashboard")
                client.get("/logout")

    def test_pages_check_the_role(self):
        self.assertIn("No access", self.page("viewer", "/trends"))
        self.assertNotIn("No access", self.page("viewer", "/dashboard"))
        self.assertNotIn("No access", self.page("analyst", "/trends"))
        self.assertIn("No access", self.page("analyst", "/users"))
        self.assertIn("users-table", self.page("admin", "/users"))
        self.assertIn("account-save", self.page("viewer", "/account"))
        self.assertIn("No access", self.page("viewer", "/add-data"))
        self.assertIn("No access", self.page("admin", "/builder"))
        self.assertNotIn("No access", self.page("analyst", "/builder"))

    def test_callbacks_check_the_role(self):
        quality = {("filter-state", "data"): self.STATE, ("refresh-token", "data"): 0}
        self.assertEqual(_fire(self.clients["viewer"], self.deps, "quality-summary.data", quality).status_code, 204)
        self.assertEqual(_fire(self.clients["analyst"], self.deps, "quality-summary.data", quality).status_code, 200)
        self.assertEqual(_fire(self.clients["analyst"], self.deps, "users-table.data", {}).status_code, 204)
        self.assertEqual(_fire(self.clients["admin"], self.deps, "req-table.data", {("req-view", "value"): "all"}).status_code, 204)
        self.assertEqual(_fire(self.clients["analyst"], self.deps, "req-table.data", {("req-view", "value"): "all"}).status_code, 200)

    def test_viewers_cant_use_ai_write_ups(self):
        values = {("report-build", "n_clicks"): 1, ("report-indicators", "data"): ["bills-paid-by-method"], ("report-options", "value"): ["ai"],
                  ("report-chart-type", "value"): "line", ("filter-state", "data"): self.STATE}
        resp = _fire(self.clients["viewer"], self.deps, "report-ai-job.data", values)  # Build PDF
        self.assertIn("need an Analyst", resp.get_data(as_text=True))

    def test_viewers_cant_draft_ai_write_ups_on_a_topic_page(self):
        # The topic page is open to viewers, so its Draft callback has to check the "ai" permission itself.
        values = {("topic-ai-draft", "n_clicks"): 1, ("topic-lines", "data"): None, ("topic-forecast", "value"): [],
                  ("filter-state", "data"): self.STATE, ("topic-id", "data"): "bills-paid-by-method"}
        resp = _fire(self.clients["viewer"], self.deps, "topic-ai-job.data", values)  # Draft with AI
        self.assertIn("need an Analyst", resp.get_data(as_text=True))
        status = _fire(self.clients["viewer"], self.deps, "topic-ai-status.children", {("topic-id", "data"): "bills-paid-by-method"})
        self.assertTrue(status.get_json()["response"]["topic-ai-draft"]["disabled"])

    def test_admin_manages_accounts(self):
        admin = self.clients["admin"]
        values = {("users-create", "n_clicks"): 1, ("users-new-username", "value"): "test-made", ("users-new-password", "value"): PASSWORD,
                  ("users-new-role", "value"): "analyst"}
        self.assertIn("Added test-made", _fire(admin, self.deps, "users-table.data", values).get_data(as_text=True))
        made = self.app.users.find("test-made")
        self.assertEqual(made.role, "analyst")
        refused = _fire(admin, self.deps, "users-table.data", {("users-create", "n_clicks"): 1, ("users-new-username", "value"): "test-admin2",
                                                               ("users-new-password", "value"): PASSWORD, ("users-new-role", "value"): "admin"})
        self.assertIn("Only the root account", refused.get_data(as_text=True))
        self.assertIsNone(self.app.users.find("test-admin2"))
        me = self.app.users.find("test-admin")
        delete = lambda user: _fire(admin, self.deps, "users-table.data", {("users-delete", "submit_n_clicks"): 1, ("users-pick", "value"): user.id},  # noqa: E731
                                    changed="users-delete.submit_n_clicks")
        self.assertIn("your own account", delete(me).get_data(as_text=True))
        self.assertIsNotNone(self.app.users.find("test-admin"))
        delete(made)
        self.assertIsNone(self.app.users.find("test-made"))


class FirstRunTest(unittest.TestCase):
    def test_setup_creates_root_from_this_machine_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(replace(MOCK, users_db_path=str(Path(tmp) / "users.db")))
            try:
                client = app.server.test_client()
                self.assertEqual(client.get("/login").headers["Location"], "/setup")
                remote = app.server.test_client()
                self.assertEqual(remote.get("/setup", environ_base={"REMOTE_ADDR": "203.0.113.9"}).status_code, 403)
                form = {"csrf": _csrf(client, "/setup"), "username": "owner", "password": PASSWORD, "confirm": PASSWORD}
                resp = client.post("/setup", data=form)
                self.assertEqual(resp.status_code, 302)
                self.assertEqual(app.users.find("owner").role, "root")
                self.assertEqual(client.get("/_dash-layout").status_code, 200)
                self.assertEqual(client.get("/setup").headers["Location"], "/login")  # only while there are no accounts
            finally:
                app.db.close()


if __name__ == "__main__":
    unittest.main()
