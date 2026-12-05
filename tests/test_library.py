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

    def test_saves_at_the_same_moment_cant_go_over_the_quota_together(self):
        import threading
        from unittest import mock

        gate = threading.Barrier(4)
        early = self.store._check_quota

        def check_then_wait(user, adding):
            """The early check passes for all four (none is saved yet), then they write at once."""
            early(user, adding)
            gate.wait(5)

        saved, refused = [], []

        def save(i):
            try:
                saved.append(self.store.save_bytes(self.ada, "sheet", f"part{i}.csv", b"x" * (400 * 1024)))
            except LibraryError:
                refused.append(i)

        with mock.patch.object(self.store, "_check_quota", check_then_wait):
            threads = [threading.Thread(target=save, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(10)
        self.assertEqual((len(saved), len(refused)), (2, 2))                  # 2 × 400 KB fit in 1 MB; the other two are refused
        self.assertLessEqual(self.store.usage(self.ada), 1024 * 1024)
        self.assertEqual(len(list((Path(self.tmp.name) / "files" / str(self.ada.id)).iterdir())), 2)  # refused files aren't left behind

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

    def test_crafted_folder_ids_are_refused_not_crashed_on(self):
        """The Move picker and the folder path only ever send folder ids; anything else is answered calmly, not with a 500."""
        user = self.user("viewer")
        item = self.app.library.save_json(user, "chart", "Movable", FIGURE)
        folder = self.app.library.create_folder(user, "Keep")
        move = lambda target: _fire(self.clients["viewer"], self.deps, "files-msg.children", {  # noqa: E731
            ("files-move", "n_clicks"): 1, ("files-selected", "data"): item.id, ("files-move-to", "value"): target,
            ("files-view", "value"): "browse", ("files-changed", "data"): 0}, changed="files-move.n_clicks")
        for bad in ("not-a-folder", "1; DROP TABLE", {"id": 1}):
            resp = move(bad)
            self.assertEqual(resp.status_code, 200, bad)
            self.assertIn("pick a folder", resp.get_data(as_text=True))
        self.assertIn("has been moved", move(folder.id).get_data(as_text=True))
        self.assertEqual(self.app.library.get(user, item.id).parent_id, folder.id)
        dep = next(d for d in self.deps if d["output"].startswith("..files-folder.data"))
        for index in ("x/../1", "1.5", ["1"]):  # a folder-path button with a made-up id
            crumb = {"id": {"index": index, "type": "files-crumb"}, "property": "n_clicks", "value": 1}
            payload = {"output": dep["output"], "outputs": [{"id": "files-folder", "property": "data"}, {"id": "files-selected", "property": "data"},
                                                            {"id": "files-table", "property": "active_cell"}],
                       "inputs": [{"id": "files-table", "property": "active_cell", "value": None}, [crumb]],
                       "state": [{"id": "files-table", "property": "derived_viewport_data", "value": []}],
                       "changedPropIds": [json.dumps(crumb["id"], separators=(",", ":"), sort_keys=True) + ".n_clicks"]}
            resp = self.clients["viewer"].post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")
            self.assertIn(resp.status_code, (200, 204), index)
            self.assertNotIn('"files-folder"', resp.get_data(as_text=True))  # nothing opened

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

    def test_old_graph_drafts_are_kept_but_no_longer_open(self):
        analyst = self.app.users.find("test-analyst")
        item = self.app.library.save_json(analyst, "graph", "My draft", {"title": "My draft", "lines": []})
        self.assertIn("My draft", json.dumps([i.name for i in self.app.library.recent(analyst, kind="graph")]))
        self.assertNotIn("/builder?file=", self.page("analyst", "/files"))
        self.assertIsNotNone(item.id)

    def test_spreadsheets_open_in_add_data(self):
        item = self.app.library.save_bytes(self.user("analyst"), "sheet", "volumes.csv", b"Class,2025\nFirst-Class Mail,44.0\n",
                                           meta={"filename": "volumes.csv"})
        self.assertIn("Opened volumes.csv from My files", self.page("analyst", "/add-data", f"?file={item.id}"))
        other = self.app.library.save_bytes(self.user("viewer"), "sheet", "viewer.csv", b"a,b\n1,2\n", meta={"filename": "viewer.csv"})
        self.assertIn("Couldn't open that file", self.page("analyst", "/add-data", f"?file={other.id}"))


if __name__ == "__main__":
    unittest.main()
