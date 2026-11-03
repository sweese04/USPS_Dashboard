"""My files: the per-user store and the pages that save to it. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from auth.users import UserStore
from dashboard.factory import create_app
from models.library import LibraryError, LibraryStore
from tests.support import MOCK, PASSWORD, signed_in_client
from tests.test_auth import _fire

FIGURE = {"data": [{"type": "scatter", "x": [2020, 2021], "y": [1, 2], "name": "Mail"}], "layout": {"title": {"text": "Mail"}}}


class LibraryStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        users = UserStore(root / "users.db")
        self.ada, self.bob = users.create("ada", PASSWORD, "analyst"), users.create("bob", PASSWORD, "viewer")
        self.store = LibraryStore(root / "workspace.db", root / "files", quota_bytes=1024 * 1024)

    def tearDown(self):
        self.tmp.cleanup()

    def test_items_are_private_to_their_owner(self):
        report = self.store.save_bytes(self.ada, "report", "Q1", b"%PDF-1.4 ada's report")
        chart = self.store.save_json(self.ada, "chart", "Mail", FIGURE)
        for attempt in (lambda: self.store.read_bytes(self.bob, report.id), lambda: self.store.read_json(self.bob, chart.id),
                        lambda: self.store.rename(self.bob, report.id, "mine now"), lambda: self.store.delete(self.bob, chart.id),
                        lambda: self.store.move(self.bob, report.id, None), lambda: self.store.list(self.bob, report.id)):
            with self.assertRaises(LibraryError):
                attempt()
        self.assertEqual(self.store.list(self.bob), [])
        self.assertEqual(self.store.read_bytes(self.ada, report.id)[1], b"%PDF-1.4 ada's report")
        self.assertEqual(self.store.read_json(self.ada, chart.id)[1], FIGURE)

    def test_folders_nest_and_deleting_one_removes_its_contents(self):
        work = self.store.create_folder(self.ada, "Work")
        inner = self.store.create_folder(self.ada, "2026", work.id)
        report = self.store.save_bytes(self.ada, "report", "Q1", b"%PDF-1.4", parent_id=inner.id)
        self.assertEqual([i.name for i in self.store.list(self.ada)], ["Work"])
        self.assertEqual([f.name for f in self.store.breadcrumbs(self.ada, inner.id)], ["Work", "2026"])
        self.assertEqual(self.store.folders(self.ada), [(work.id, "Work"), (inner.id, "Work / 2026")])
        blobs = list((Path(self.tmp.name) / "files").rglob("*.bin"))
        self.assertEqual(len(blobs), 1)
        self.assertEqual(self.store.delete(self.ada, work.id), 3)
        self.assertFalse(blobs[0].exists())
        with self.assertRaises(LibraryError):
            self.store.get(self.ada, report.id)

    def test_a_folder_cant_go_inside_itself(self):
        outer = self.store.create_folder(self.ada, "Outer")
        inner = self.store.create_folder(self.ada, "Inner", outer.id)
        with self.assertRaises(LibraryError):
            self.store.move(self.ada, outer.id, inner.id)
        with self.assertRaises(LibraryError):  # someone else's folder isn't a target either
            self.store.move(self.ada, inner.id, self.store.create_folder(self.bob, "Bob's").id)

    def test_quota_and_limits(self):
        self.store.save_bytes(self.ada, "sheet", "big.csv", b"x" * (900 * 1024))
        with self.assertRaisesRegex(LibraryError, "storage"):
            self.store.save_bytes(self.ada, "sheet", "more.csv", b"x" * (200 * 1024))
        self.store.save_bytes(self.bob, "sheet", "own.csv", b"x" * (200 * 1024))  # quotas are per user
        with self.assertRaises(LibraryError):
            self.store.save_json(self.ada, "report", "wrong kind", {})

    def test_names_are_labels_never_paths(self):
        item = self.store.save_bytes(self.ada, "sheet", "../../etc/passwd\nx", b"a,b\n1,2")
        self.assertEqual(item.name, "../../etc/passwd x")
        self.assertEqual(len(list((Path(self.tmp.name) / "files" / str(self.ada.id)).iterdir())), 1)
        for bad in ("abc", None, "1; DROP TABLE library_items"):
            with self.assertRaises(LibraryError):
                self.store.get(self.ada, bad)


class MyFilesPageTest(unittest.TestCase):
    STATE = {"reports": [], "year_min": 2019, "year_max": 2024}

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst")}
        cls.deps = cls.clients["analyst"].get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def user(self, role):
        return self.app.users.find(f"test-{role}")

    def page(self, role, path, search=""):
        resp = _fire(self.clients[role], self.deps, "_pages_content", {("_pages_location", "pathname"): path, ("_pages_location", "search"): search})
        self.assertEqual(resp.status_code, 200)
        return json.dumps(resp.get_json())

    def test_every_account_has_my_files(self):
        self.assertIn("files-table", self.page("viewer", "/files"))
        layout = json.dumps(self.clients["viewer"].get("/_dash-layout").get_json())
        self.assertIn('"/files"', layout)

    def test_upload_and_list(self):
        csv = "data:text/csv;base64," + base64.b64encode(b"Class,2025\nFirst-Class Mail,44.0\n").decode()
        values = {("files-upload", "contents"): [csv, "data:application/pdf;base64,bm90IGEgcGRm"],
                  ("files-upload", "filename"): ["volumes.csv", "fake.pdf"], ("files-view", "value"): "browse", ("files-changed", "data"): 0}
        resp = _fire(self.clients["viewer"], self.deps, "files-msg.children", values, changed="files-upload.contents")
        text = resp.get_data(as_text=True)
        self.assertIn("Uploaded volumes.csv", text)
        self.assertIn("Not uploaded: fake.pdf", text)  # .pdf without PDF contents is refused
        names = [i.name for i in self.app.library.list(self.user("viewer"))]
        self.assertIn("volumes.csv", names)

    def test_someone_elses_file_shows_nothing(self):
        item = self.app.library.save_json(self.user("analyst"), "chart", "Analyst's chart", FIGURE)
        resp = _fire(self.clients["viewer"], self.deps, "files-detail.children", {("files-selected", "data"): item.id})
        self.assertNotIn("Analyst's chart", resp.get_data(as_text=True))
        resp = _fire(self.clients["analyst"], self.deps, "files-detail.children", {("files-selected", "data"): item.id})
        self.assertIn("Analyst's chart", resp.get_data(as_text=True))

    def test_saving_a_chart_from_a_topic_page(self):
        values = {("topic-save-file", "n_clicks"): 1, ("topic-chart", "figure"): FIGURE, ("topic-id", "data"): "bills-paid-by-method"}
        resp = _fire(self.clients["viewer"], self.deps, "topic-save-file-msg.children", values)
        self.assertIn("to My files", resp.get_data(as_text=True))
        saved = self.app.library.recent(self.user("viewer"), kind="chart")
        self.assertTrue(saved and saved[0].name.startswith("How bills get paid"))
        bad = {**values, ("topic-chart", "figure"): {"data": "<script>"}}
        self.assertIn("no chart to save", _fire(self.clients["viewer"], self.deps, "topic-save-file-msg.children", bad).get_data(as_text=True))

    def test_graph_drafts_save_and_reopen_in_the_builder(self):
        line = {"name": "Mail", "rows": ["First-Class Mail"], "measures": ["Value"], "complement": False, "title_keys": ["total mail volume to"],
                "op": "", "of": [], "hidden": False}
        values = {("gb-save-file", "n_clicks"): 1, ("gb-file", "data"): None, ("gb-lines", "data"): [line], ("gb-title", "value"): "My draft",
                  ("gb-topic", "value"): "Mail volume", ("gb-display", "value"): "chart", ("gb-percent", "value"): []}
        resp = _fire(self.clients["analyst"], self.deps, "gb-save-file-msg.children", values)
        file_id = resp.get_json()["response"]["gb-file"]["data"]
        self.assertIn("My draft", self.page("analyst", "/builder", f"?file={file_id}"))
        resp = _fire(self.clients["analyst"], self.deps, "gb-save-file-msg.children", {**values, ("gb-file", "data"): file_id})
        self.assertIn("Updated", resp.get_data(as_text=True))  # saving again updates the same file
        self.assertNotIn("My draft", self.page("viewer", "/files"))  # (and it's nobody else's)

    def test_spreadsheets_open_in_add_data(self):
        item = self.app.library.save_bytes(self.user("analyst"), "sheet", "volumes.csv", b"Class,2025\nFirst-Class Mail,44.0\n",
                                           meta={"filename": "volumes.csv"})
        self.assertIn("Opened volumes.csv from My files", self.page("analyst", "/add-data", f"?file={item.id}"))
        other = self.app.library.save_bytes(self.user("viewer"), "sheet", "viewer.csv", b"a,b\n1,2\n", meta={"filename": "viewer.csv"})
        self.assertIn("Couldn't open that file", self.page("analyst", "/add-data", f"?file={other.id}"))


if __name__ == "__main__":
    unittest.main()
