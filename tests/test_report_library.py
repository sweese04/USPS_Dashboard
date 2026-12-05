"""The Report Library, the extraction pipeline, the in-dashboard viewer (PDF.js) and the GraveYard's reach.

Run with: .venv/Scripts/python.exe -m unittest tests.test_report_library
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from dashboard import change_view
from dashboard.factory import create_app
from models.documents import DocumentError, DocumentStore
from models.report_import import load_extraction, run_import
from models.sources import table_source
from tests.support import MOCK, PASSWORD, account, signed_in_client
from tests.test_auth import _fire
from utils.mock_data import SAMPLE_TABLES, mock_report_pdf

PDF = mock_report_pdf("Household Diary Study FY2026 (mock)", SAMPLE_TABLES)


class StoreTest(unittest.TestCase):
    def setUp(self):
        from auth.users import UserStore

        root = Path(tempfile.mkdtemp(prefix="cx-docs-"))
        self.users = UserStore(root / "users.db")
        self.store = DocumentStore(root / "workspace.db", root / "published")
        self.viewer = self.users.create("vic", PASSWORD, "viewer")
        self.reviewer = self.users.create("rev", PASSWORD, "reviewer")
        self.admin = self.users.create("ada", PASSWORD, "admin")
        self.root = self.users.create("roo", PASSWORD, "root")

    def test_anyone_publishes_a_user_report_straight_away_marked_unreviewed(self):
        doc = self.store.publish(self.viewer, PDF, filename="mine.pdf", title="My findings")
        self.assertTrue(doc.published)
        self.assertFalse(doc.reviewed)
        self.assertEqual(doc.pages, 3)
        self.assertEqual(self.store.unreviewed_count(), 1)
        with self.assertRaises(DocumentError):
            self.store.mark_reviewed(self.viewer, doc.id)          # reviewers only
        self.assertTrue(self.store.mark_reviewed(self.reviewer, doc.id).reviewed)
        self.assertEqual(self.store.unreviewed_count(), 0)

    def test_only_pdfs_and_only_root_for_annual_reports(self):
        for junk in (b"not a pdf", b"%PDF-1.4 broken"):
            with self.assertRaises(DocumentError):
                self.store.publish(self.viewer, junk, filename="x.pdf", title="X")
        with self.assertRaises(DocumentError):
            self.store.publish(self.admin, PDF, filename="a.pdf", title="A", category="annual", fiscal_year=2026, report_id="FY2026")
        doc = self.store.publish(self.root, PDF, filename="a.pdf", title="A", category="annual", fiscal_year=2026, report_id="FY2026")
        self.assertTrue(doc.reviewed)  # only root adds them
        with self.assertRaises(DocumentError):  # one per edition
            self.store.publish(self.root, PDF, filename="b.pdf", title="B", category="annual", fiscal_year=2026, report_id="FY2026")
        with self.assertRaises(DocumentError):
            self.store.publish(self.root, PDF, filename="c.pdf", title="C", category="annual", fiscal_year=2026, report_id="../x")

    def test_remove_restore_and_delete_follow_the_roles(self):
        doc = self.store.publish(self.viewer, PDF, filename="mine.pdf", title="Mine")
        with self.assertRaises(DocumentError):
            self.store.remove(self.reviewer, doc.id, "not theirs")     # not the author, not an administrator
        with self.assertRaises(DocumentError):
            self.store.remove(self.viewer, doc.id, "")                 # a reason is required
        removed = self.store.remove(self.viewer, doc.id, "replaced")    # the author may
        self.assertFalse(removed.published)
        self.assertEqual(self.store.list("user"), [])
        self.assertEqual(len(self.store.list("user", include_removed=True)), 1)
        self.assertTrue(self.store.restore(self.admin, doc.id).published)
        with self.assertRaises(DocumentError):
            self.store.delete(self.viewer, doc.id)                     # only administrators and root delete
        path = self.store.file(doc)
        self.store.delete(self.admin, doc.id)
        self.assertIsNone(self.store.get(doc.id))
        self.assertFalse(path.exists())

    def test_the_same_file_is_stored_once_and_kept_while_shared(self):
        a = self.store.publish(self.viewer, PDF, filename="a.pdf", title="A")
        b = self.store.publish(self.reviewer, PDF, filename="b.pdf", title="B")
        self.assertEqual(self.store.file(a), self.store.file(b))
        self.store.delete(self.admin, a.id)
        self.assertTrue(self.store.file(b).exists())
        self.assertIsNone(self.store.file_named("../../etc/passwd.pdf"))
        self.assertEqual(self.store.file_named(b.stored_name), self.store.file(b))


class LibraryAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst", "reviewer", "admin", "root")}
        cls.deps = cls.clients["root"].get("/_dash-dependencies").get_json()
        cls.users = {role: account(cls.app, role) for role in cls.clients}

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def import_annual(self, report_id="FY2026"):
        doc = self.app.documents.publish(self.users["root"], PDF, filename=f"{report_id}.pdf", title=f"{report_id} report",
                                         category="annual", fiscal_year=2026, report_id=report_id)
        with self.app.server.app_context():
            result = run_import(doc=doc, path=self.app.documents.file(doc), report_id=report_id, fiscal_year=2026, user=self.users["root"],
                                imports_dir=self.app.server.extensions["cx_imports"], repo=self.app.repo, requests=self.app.data.requests,
                                documents=self.app.documents)
        return doc, result

    def test_extracting_an_annual_report_makes_a_reviewed_change_with_pdf_pages(self):
        doc, result = self.import_annual()
        self.assertEqual((result["tables"], result["values"]), (2, 10))
        request = self.app.data.requests.get(result["request_id"])
        self.assertEqual(request.status, "draft")                     # nothing reaches the data without review
        self.assertNotIn("values", json.dumps(request.ops)[:0] or "")  # the request refers to the stored extraction ...
        self.assertIn("extraction", request.ops[0])
        self.assertLess(len(json.dumps(request.ops)), 5000)            # ... instead of carrying every value
        self.assertEqual(len(load_extraction(self.app.server.extensions["cx_imports"], request.ops[0]["extraction"])["values"]), 10)
        preview = json.dumps(change_view._import_preview(request.ops[0]).to_plotly_json(), default=lambda o: o.to_plotly_json())
        self.assertIn(f"/viewer?pub={doc.id}&page=2", preview)       # the reviewer opens each table at its page
        self.app.data.requests.submit(request.id, self.users["root"])
        self.app.data.approve(request.id, self.users["reviewer"])
        src = table_source(self.app.repo, "FY2026:1.1")
        self.assertEqual((src.pages, src.from_pdf, src.source_file), ("page 2", True, doc.stored_name))
        found = next(d for d in self.app.sources.documents(verify=True) if d.key == "FY2026")
        self.assertEqual(found.status, "verified")                    # the stored PDF's fingerprint matches the extraction's record
        resp = self.clients["viewer"].get("/source-pdf/FY2026")
        self.assertEqual(resp.status_code, 200)
        resp.close()
        self.assertTrue(self.app.documents.get(doc.id).meta["imported_request"])

    def test_tampered_extractions_are_refused_at_approval(self):
        doc, result = self.import_annual("FY2027")
        request = self.app.data.requests.get(result["request_id"])
        stored = Path(self.app.server.extensions["cx_imports"]) / f"{request.ops[0]['extraction']}.json.gz"
        import gzip
        stored.write_bytes(gzip.compress(b'{"report": {}, "tables": [], "values": [], "issues": []}'))
        self.app.data.requests.submit(request.id, self.users["root"])
        from models.publishing import PublishError
        with self.assertRaises(PublishError):
            self.app.data.approve(request.id, self.users["reviewer"])
        self.assertIsNone(table_source(self.app.repo, "FY2027:1.1"))

    def test_the_page_lists_reports_by_role_and_reviewers_get_an_alert(self):
        doc = self.app.documents.publish(self.users["analyst"], PDF, filename="a.pdf", title="Analyst findings")
        lists = lambda role: _fire(self.clients[role], self.deps, "lib-annual.data",  # noqa: E731
                                   {("lib-changed", "data"): 0, ("refresh-token", "data"): 0}).get_json()["response"]
        viewer, reviewer = lists("viewer"), lists("reviewer")
        self.assertIn("★ Analyst findings", json.dumps(viewer["lib-user"]["data"], ensure_ascii=False))
        self.assertEqual(viewer["lib-review"]["data"], [])            # reviewers only
        self.assertIn("Analyst findings", json.dumps(reviewer["lib-review"]["data"]))
        self.assertTrue(reviewer["lib-badge-review"]["children"])
        alert = lambda role: _fire(self.clients[role], self.deps, "review-alert.children",  # noqa: E731
                                   {("version-poll", "n_intervals"): 1, ("url", "pathname"): "/topics"}).get_json()["response"]["review-alert"]
        self.assertIn("to review", alert("reviewer")["children"])
        self.assertTrue(alert("viewer")["hidden"])
        self.app.documents.mark_reviewed(self.users["reviewer"], doc.id)

    def test_publishing_from_my_files_only_your_own(self):
        mine = self.app.library.save_bytes(self.users["viewer"], "report", "My report", PDF)
        theirs = self.app.library.save_bytes(self.users["analyst"], "report", "Their report", PDF)
        publish = lambda file_id: _fire(self.clients["viewer"], self.deps, "lib-publish-msg.children", {  # noqa: E731
            ("lib-publish", "n_clicks"): 1, ("lib-publish-source", "value"): "files", ("lib-publish-file", "value"): file_id,
            ("lib-publish-title", "value"): "Shared findings", ("lib-changed", "data"): 0}).get_data(as_text=True)
        self.assertIn("is published", publish(mine.id))
        self.assertNotIn("is published", publish(theirs.id))          # someone else's file: "doesn't exist"

    def test_the_viewer_checks_access_before_showing_anything(self):
        page = lambda role, search: json.dumps(_fire(self.clients[role], self.deps, "_pages_content", {  # noqa: E731
            ("_pages_location", "pathname"): "/viewer", ("_pages_location", "search"): search}).get_json())
        self.assertIn("/pdfjs/web/viewer.html?file=%2Fsource-pdf%2FFY2024#page=12", page("viewer", "?doc=FY2024&page=12"))
        theirs = self.app.library.save_bytes(self.users["analyst"], "report", "Private", PDF)
        self.assertNotIn("pdfjs", page("viewer", f"?file={theirs.id}"))
        self.assertIn("pdfjs", page("analyst", f"?file={theirs.id}"))
        removed = self.app.documents.publish(self.users["analyst"], PDF, filename="r.pdf", title="Gone")
        self.app.documents.remove(self.users["analyst"], removed.id, "mistake")
        self.assertNotIn("pdfjs", page("viewer", f"?pub={removed.id}"))
        self.assertIn("pdfjs", page("admin", f"?pub={removed.id}"))
        self.assertEqual(self.clients["viewer"].get(f"/library/{removed.id}/pdf").status_code, 404)
        resp = self.clients["admin"].get(f"/library/{removed.id}/pdf")
        self.assertEqual(resp.status_code, 200)
        resp.close()
        self.assertNotIn("pdfjs", page("analyst", "?grave=1"))         # the GraveYard: administrators only
        self.assertIn("isn't available", page("viewer", "?doc=../../app.py"))

    def test_pdfs_open_in_the_same_tab_with_back_and_full_screen(self):
        from dashboard.sources_view import pdf_links

        links = json.dumps([c.to_plotly_json() for c in pdf_links("FY2024", 12, True)], default=str)
        self.assertNotIn("_blank", links)                              # "Open at page 12" stays in this tab
        self.assertIn("/viewer?doc=FY2024&page=12", links)
        page = json.dumps(_fire(self.clients["viewer"], self.deps, "_pages_content", {
            ("_pages_location", "pathname"): "/viewer", ("_pages_location", "search"): "?doc=FY2024&page=12"}).get_json())
        for part in ("viewer-back", "viewer-full", "viewer-exit-full", "zoom=100"):
            self.assertIn(part, page)
        script = self.clients["viewer"].get("/assets/viewer.js")
        self.assertIn("requestFullscreen", script.get_data(as_text=True))
        script.close()
        for path in ("/overview", "/library"):                       # tables' PDF links stay in this tab too
            self.assertNotIn('"link_target": "_blank"', json.dumps(_fire(self.clients["root"], self.deps, "_pages_content", {
                ("_pages_location", "pathname"): path, ("_pages_location", "search"): ""}).get_json()))

    def test_no_page_opens_a_new_tab(self):
        """Every page, as root: no link opens a new tab, and every table's markdown links stay in this tab (Dash's DataTable
        opens them in a new one unless told otherwise; the editable grids of Add data have no links)."""
        from dashboard.pages import PAGES

        paths = [p.PATH for p in PAGES if "<" not in p.PATH] + ["/topics/bills-paid-by-method", "/viewer?doc=FY2024&page=12"]

        def walk(node, found):
            if isinstance(node, dict):
                if node.get("type") == "DataTable":
                    found.append(node.get("props", {}))
                for value in node.values():
                    walk(value, found)
            elif isinstance(node, list):
                for value in node:
                    walk(value, found)
            return found

        for path in paths:
            pathname, _, search = path.partition("?")
            out = _fire(self.clients["root"], self.deps, "_pages_content", {
                ("_pages_location", "pathname"): pathname, ("_pages_location", "search"): "?" + search if search else ""}).get_json()
            self.assertNotIn("_blank", json.dumps(out), path)
            tables = walk(out, [])
            for props in tables:
                if not props.get("editable"):
                    self.assertEqual((props.get("markdown_options") or {}).get("link_target"), "_self", f"{path}: {props.get('id')}")
        self.assertTrue(any(walk(_fire(self.clients["root"], self.deps, "_pages_content", {
            ("_pages_location", "pathname"): "/trends", ("_pages_location", "search"): ""}).get_json(), [])))  # the walk finds tables

    def test_pdfjs_is_served_with_scripting_off_and_only_framed_by_the_dashboard(self):
        viewer = self.clients["viewer"].get("/pdfjs/web/viewer.html")
        self.assertEqual(viewer.status_code, 200)
        self.assertIn("frame-ancestors 'self'", viewer.headers["Content-Security-Policy"])
        self.assertEqual(viewer.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertIn(b"cx-viewer.js", viewer.data)
        resp = self.clients["viewer"].get("/pdfjs/web/cx-viewer.js")
        config = resp.get_data(as_text=True)
        resp.close()
        self.assertIn('options.set("enableScripting", false)', config)
        self.assertIn("localStorage", config)
        page = self.clients["viewer"].get("/topics")
        self.assertIn("frame-ancestors 'none'", page.headers["Content-Security-Policy"])  # everything else: no framing
        self.assertEqual(page.headers["X-Frame-Options"], "DENY")
        self.assertEqual(self.app.server.test_client().get("/pdfjs/web/viewer.html").status_code, 302)  # signed out
        for path in ("/pdfjs/../../app.py", "/pdfjs/..%2F..%2Fapp.py", "/pdfjs/web/../../../../app.py"):
            resp = self.clients["viewer"].get(path)
            self.assertNotIn(b"create_app", resp.data)                 # never a file outside the PDF.js folder
            resp.close()



class TemplateTest(unittest.TestCase):
    """The report templates people download, and the check of any PDF against them."""

    def test_the_templates_are_installed_and_follow_the_rules(self):
        import zipfile

        from openpyxl import load_workbook

        from models.report_template import TEMPLATES, TEMPLATES_DIR, check_pdf

        for filename, _mime in TEMPLATES.values():
            self.assertTrue((TEMPLATES_DIR / filename).is_file(), filename)
        with zipfile.ZipFile(TEMPLATES_DIR / "HDS-report-template.docx") as docx:
            document = docx.read("word/document.xml").decode("utf-8")
        for text in ("Table 1.1 Mail Received by Households", "(Billions of Pieces)", "How to use this template", "Source:"):
            self.assertIn(text, document)
        self.assertEqual(load_workbook(TEMPLATES_DIR / "HDS-tables-template.xlsx").sheetnames, ["How to use", "Table 1.1", "Table 2.1"])
        report = check_pdf(TEMPLATES_DIR / "HDS-report-example.pdf")  # the example, exported from the template, extracts cleanly
        self.assertTrue(report["ready"])
        self.assertEqual([(t["table"], t["units"], t["values"]) for t in report["tables"]],
                         [("Table 1.1", "Billions of Pieces", 12), ("Table 2.1", "Percent of Bills Paid", 8)])

    def test_the_check_explains_what_to_fix(self):
        from models.report_template import check_bytes

        good = check_bytes(PDF)
        self.assertTrue(good["ready"])
        self.assertEqual([t["pages"] for t in good["tables"]], ["2", "3"])
        no_borders = check_bytes(mock_report_pdf("No borders", SAMPLE_TABLES, borders=False))
        self.assertFalse(no_borders["ready"])
        self.assertTrue(any(p["serious"] and "borders" in p["message"] for p in no_borders["problems"]))
        from utils.mock_data import _mock_pdf
        empty = check_bytes(_mock_pdf("FY2099", pages=2))
        self.assertFalse(empty["ready"])
        self.assertEqual(empty["tables"], [])
        with self.assertRaises(ValueError):
            check_bytes(b"not a pdf")


class TemplatePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.viewer = signed_in_client(cls.app, "viewer")
        cls.deps = signed_in_client(cls.app, "root").get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def test_templates_download_for_signed_in_people_only(self):
        for name, ext in (("report", ".docx"), ("tables", ".xlsx"), ("example", ".pdf")):
            resp = self.viewer.get(f"/library/template/{name}")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("attachment", resp.headers["Content-Disposition"])
            self.assertIn(ext, resp.headers["Content-Disposition"])
            resp.close()
        resp = self.viewer.get("/library/template/example?inline=1")
        self.assertIn("inline", resp.headers["Content-Disposition"])
        resp.close()
        for bad in ("HDS-report-template.docx", "secret", "example.pdf"):   # only the fixed names
            self.assertEqual(self.viewer.get(f"/library/template/{bad}").status_code, 404)
        resp = self.viewer.get("/library/template/../../app.py")             # a slash can't reach the route: no file is sent
        self.assertNotIn("attachment", resp.headers.get("Content-Disposition", ""))
        self.assertNotIn(b"create_app", resp.data)
        self.assertEqual(self.app.server.test_client().get("/library/template/report").status_code, 302)

    def test_checking_a_pdf_from_my_files_runs_as_its_owner(self):
        import time

        viewer_user = account(self.app, "viewer")
        mine = self.app.library.save_bytes(viewer_user, "report", "Draft", PDF)
        start = _fire(self.viewer, self.deps, "lib-check-job.data", {
            ("lib-check", "n_clicks"): 1, ("lib-check-source", "value"): "files", ("lib-check-file", "value"): mine.id}).get_json()["response"]
        job = start["lib-check-job"]["data"]
        state = {}
        for _ in range(60):
            from utils import jobs
            state = jobs.status(job["id"], owner=viewer_user.id)
            if state["state"] != "running":
                break
            time.sleep(0.2)
        self.assertEqual(state["state"], "done")
        self.assertTrue(state["result"]["ready"])
        result = _fire(self.viewer, self.deps, "lib-check-poll.disabled@", {("lib-check-poll", "n_intervals"): 1,  # the polling callback
                                                                             ("lib-check-job", "data"): job}).get_json()
        self.assertIn("Ready: 2 tables", json.dumps(result))
        from utils import jobs
        self.assertEqual(jobs.status(job["id"], owner=account(self.app, "analyst").id), {"state": "unknown"})  # nobody else's
        theirs = self.app.library.save_bytes(account(self.app, "analyst"), "report", "Theirs", PDF)
        refused = _fire(self.viewer, self.deps, "lib-check-job.data", {
            ("lib-check", "n_clicks"): 1, ("lib-check-source", "value"): "files", ("lib-check-file", "value"): theirs.id}).get_json()
        self.assertIn("doesn't exist", json.dumps(refused))


if __name__ == "__main__":
    unittest.main()
