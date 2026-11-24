"""Sub-page tabs (components.subpages): the component, every page's tabs, role-dependent tabs, and the callbacks the tabs
added, all still checked on the server.

Run with: .venv/Scripts/python.exe -m unittest tests.test_subpages
"""
from __future__ import annotations

import json
import unittest

from dash import html

from dashboard.components import SUBPAGE_PANEL, SUBPAGE_TAB, Subpage, bump_clicks, subpages
from dashboard.factory import create_app
from tests.support import MOCK, signed_in_client
from tests.test_auth import _fire

# Every page with tabs, and the tabs root sees (in order).
ROOT_TABS = {
    "/topics": ["all", "mail-volume", "correspondence", "bills-payments", "advertising", "periodicals", "packages", "households-technology", "about"],
    "/topics/mail-received": ["trend", "numbers", "forecast", "write-up", "about"],
    "/reports": ["build", "about"],
    "/files": ["files", "about"],
    "/overview": ["summary", "reports", "pdfs", "about"],
    "/tables": ["table", "graphs", "guide", "about"],
    "/compare": ["chart", "graphs", "values", "about"],
    "/insights": ["forecast", "graphs", "details", "category", "about"],
    "/quality": ["issues", "types", "about"],
    "/requests": ["review", "mine", "all", "about"],
    "/builder": ["start", "lines", "preview", "about"],
    "/add-data": ["source", "data", "details", "submit", "about"],
    "/versions": ["history", "rollback", "about"],
    "/users": ["accounts", "add", "change", "locked", "graveyard", "about"],
    "/library": ["annual", "user", "review", "removed", "template", "publish", "about"],
    "/audit": ["events", "sessions", "integrity", "about"],
    "/account": ["profile", "password"],
}


def _find(node, kind: str) -> list[dict]:
    """Every component in a layout tree (as JSON) whose id is a sub-page id of `kind`."""
    found = []
    if isinstance(node, dict):
        props = node.get("props")
        if isinstance(props, dict) and isinstance(props.get("id"), dict) and props["id"].get("type") == kind:
            found.append(props)
        for value in node.values():  # components, and the plain dicts a callback response wraps them in
            found += _find(value, kind)
    elif isinstance(node, list):
        for item in node:
            found += _find(item, kind)
    return found


class ComponentTest(unittest.TestCase):
    def tree(self, active):
        pages = [Subpage("one", "One", html.P("1")), None, Subpage("two", "Two", html.P("2"), badge="b2"), Subpage("three", "Three", "3")]
        return json.loads(json.dumps(subpages("g", pages, active).to_plotly_json(), default=lambda o: o.to_plotly_json()))

    def test_the_url_picks_a_known_tab_and_anything_else_opens_the_first(self):
        for active, expected in (("two", "two"), ("", "one"), (None, "one"), ("nope", "one"), ("<script>alert(1)</script>", "one")):
            with self.subTest(active=active):
                tree = self.tree(active)
                shown = [p["id"]["tab"] for p in _find(tree, SUBPAGE_PANEL) if not p["hidden"]]
                selected = [t["id"]["tab"] for t in _find(tree, SUBPAGE_TAB) if t["aria-selected"] == "true"]
                self.assertEqual(shown, [expected])
                self.assertEqual(selected, [expected])

    def test_none_entries_are_left_out_and_earlier_steps_are_marked_done(self):
        tabs = _find(self.tree("three"), SUBPAGE_TAB)
        self.assertEqual([t["id"]["tab"] for t in tabs], ["one", "two", "three"])
        self.assertEqual([t["className"] for t in tabs], ["cx-tab is-done", "cx-tab is-done", "cx-tab is-active"])
        self.assertIn('"id": "b2"', json.dumps(tabs[1]))  # the badge

    def test_bump_clicks_only_trusts_whole_numbers(self):
        self.assertEqual(bump_clicks(3), 4)
        for junk in (None, [], "7", -2, True, 1.5, {"x": 1}):
            self.assertEqual(bump_clicks(junk), 1, junk)


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst", "reviewer", "admin", "root")}
        cls.deps = cls.clients["root"].get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def layout(self, role: str, path: str, search: str = "") -> dict:
        resp = _fire(self.clients[role], self.deps, "_pages_content", {("_pages_location", "pathname"): path, ("_pages_location", "search"): search})
        self.assertEqual(resp.status_code, 200)
        return resp.get_json()

    def tabs(self, role: str, path: str, search: str = "") -> tuple[list[str], list[str]]:
        tree = self.layout(role, path, search)
        return ([t["id"]["tab"] for t in _find(tree, SUBPAGE_TAB)], [p["id"]["tab"] for p in _find(tree, SUBPAGE_PANEL) if not p["hidden"]])

    def test_every_page_has_its_tabs_and_opens_on_the_first(self):
        for path, expected in ROOT_TABS.items():
            with self.subTest(path=path):
                tabs, shown = self.tabs("root", path)
                self.assertEqual(tabs, expected)
                self.assertEqual(shown, [expected[0]])

    def test_every_about_tab_explains_how_its_page_works_folded(self):
        import json

        for path, expected in ROOT_TABS.items():
            if "about" not in expected:
                continue
            with self.subTest(path=path):
                panel = next(p for p in _find(self.layout("root", path), SUBPAGE_PANEL) if p["id"]["tab"] == "about")
                text = json.dumps(panel, ensure_ascii=False)
                self.assertIn("how-card", text)                       # components.how_it_works ...
                other = text.find('about-card"')                      # ... before the page's other About cards
                self.assertTrue(other == -1 or text.index("how-card") < other)
                self.assertGreaterEqual(text.count('"how-step"'), 3)  # numbered steps
                self.assertNotIn('"open": true', text.split("how-card", 1)[1].split('about-card"', 1)[0])  # all folded

    def test_a_deep_link_opens_its_tab(self):
        for path, expected in ROOT_TABS.items():
            with self.subTest(path=path):
                self.assertEqual(self.tabs("root", path, f"?tab={expected[-1]}")[1], [expected[-1]])

    def test_tabs_follow_the_role_and_a_link_cant_open_a_hidden_one(self):
        tabs, shown = self.tabs("analyst", "/versions", "?tab=rollback")
        self.assertEqual(tabs, ["history", "about"])
        self.assertEqual(shown, ["history"])
        self.assertNotIn("ver-pick", json.dumps(self.layout("analyst", "/versions", "?tab=rollback")))  # the controls aren't there at all
        self.assertEqual(self.tabs("analyst", "/requests", "?tab=review")[0], ["mine", "all", "about"])
        self.assertEqual(self.tabs("reviewer", "/requests")[1], ["review"])
        self.assertIn("No access", json.dumps(self.layout("viewer", "/insights", "?tab=details")))  # tabs don't change who opens a page

    def test_the_callbacks_tabs_added_are_checked_on_the_server(self):
        refused = (
            ("viewer", "req-badge-mine.children", {("req-changed", "data"): 0}),
            ("analyst", "users-badge-locked.children", {("users-table", "data"): []}),
            ("viewer", "fi-context.children", {("fi-table", "data"): "x", ("fi-rows", "data"): ["y"]}),
            ("viewer", "compare-context.children", {("compare-table", "data"): "x", ("compare-rows", "data"): ["y"]}),
            ("viewer", "tables-guide.children", {("tables-table", "data"): "FY2024:2.3"}),
        )
        for role, output, values in refused:
            with self.subTest(output=output):
                self.assertEqual(_fire(self.clients[role], self.deps, output, values).status_code, 204)

    def test_request_counts_fill_both_badges(self):
        # (Which list each tab shows is checked in the browser: scripts/subpages_check.py --flows.)
        resp = _fire(self.clients["root"], self.deps, "req-badge-review.children", {("req-changed", "data"): 0})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.get_json()["response"]), {"req-badge-review", "req-badge-mine"})

    def test_context_lines_describe_the_choice(self):
        resp = _fire(self.clients["analyst"], self.deps, "fi-context.children",
                     {("fi-table", "data"): None, ("fi-rows", "data"): []})
        self.assertIn("Pick a table", json.dumps(resp.get_json()))
        catalog = self.app.repo.get_title_catalog()
        key, title = catalog["title_key"][0], catalog["title"][0]
        resp = _fire(self.clients["analyst"], self.deps, "fi-context.children",
                     {("fi-table", "data"): key, ("fi-measure", "data"): "Value", ("fi-rows", "data"): ["A › First", "Second"],
                      ("fi-horizon", "value"): 99, ("fi-formula", "data"): "not-a-formula"})
        text = json.dumps(resp.get_json())
        self.assertIn(title, text)
        self.assertIn("First, Second", text)
        self.assertIn("10 years ahead", text)  # clamped: the slider's value comes from the browser
        self.assertIn("Auto", text)


if __name__ == "__main__":
    unittest.main()
