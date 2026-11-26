"""Sources and report PDFs: which printed table each view's numbers came from, the PDF library, the /source-pdf route,
My files downloads, and the links every page shows.

Run with: .venv/Scripts/python.exe -m unittest tests.test_sources
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import polars as pl

from dashboard import report_pdf
from dashboard.factory import create_app
from dashboard.pages.assistant import PDF_LINK
from dashboard.sources_view import pdf_href
from models import indicators as ind
from models.sources import Source, SourceLibrary, series_sources, stitched_sources, table_source
from tests.support import MOCK, signed_in_client
from tests.test_auth import _fire


class StubRepo:
    """Just `get_report_documents`, for the library on its own."""

    def __init__(self, rows):
        self.rows = rows

    def get_report_documents(self):
        return pl.DataFrame(self.rows)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cx-pdfs-"))
        (self.dir / "good.pdf").write_bytes(b"%PDF-1.4 good")
        (self.dir / "edited.pdf").write_bytes(b"%PDF-1.4 edited later")
        (self.dir / "extra report.pdf").write_bytes(b"%PDF-1.4 never extracted")
        (self.dir / "notes.txt").write_text("not a pdf")
        (self.dir.parent / "outside.pdf").write_bytes(b"%PDF-1.4 outside")
        sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
        base = {"title": "Report", "page_count": 10, "tables": 3}
        self.lib = SourceLibrary(self.dir, StubRepo([
            {**base, "report_id": "FY2024", "fiscal_year": 2024, "source_file": "good.pdf", "sha256": sha(b"%PDF-1.4 good")},
            {**base, "report_id": "FY2023", "fiscal_year": 2023, "source_file": "edited.pdf", "sha256": sha(b"%PDF-1.4 as extracted")},
            {**base, "report_id": "FY2022", "fiscal_year": 2022, "source_file": "gone.pdf", "sha256": None},
            {**base, "report_id": "FY2021", "fiscal_year": 2021, "source_file": "../outside.pdf", "sha256": None},
            {**base, "report_id": "FY2020", "fiscal_year": 2020, "source_file": "notes.txt", "sha256": None},
        ]))

    def test_each_report_gets_an_honest_status(self):
        status = {d.key: d.status for d in self.lib.documents()}
        self.assertEqual(status["FY2024"], "verified")
        self.assertEqual(status["FY2023"], "changed")           # the fingerprint doesn't match the one recorded at extraction
        self.assertEqual(status["FY2022"], "missing")
        self.assertEqual(status["FY2021"], "missing")           # only the recorded name's last part is used: never a file outside
        self.assertEqual(status["FY2020"], "missing")           # only PDFs
        extra = [d for d in self.lib.documents() if d.status == "not extracted"]
        self.assertEqual([d.filename for d in extra], ["extra report.pdf"])
        self.assertTrue(extra[0].key.startswith("file-"))

    def test_keys_from_a_url_only_match_the_librarys_own(self):
        self.assertEqual(self.lib.document("FY2024").path.name, "good.pdf")
        for bad in ("../outside", "good.pdf", "FY2024/../x", "", None, "x" * 100, "FY 2024", "file-0000000000000000"):
            self.assertIsNone(self.lib.document(bad), bad)
        self.assertEqual(self.lib.available(), {"FY2024", "FY2023", self.lib.documents()[-1].key})


class SourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst", "root")}
        cls.deps = cls.clients["root"].get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def test_every_view_can_name_its_printed_tables_and_pages(self):
        src = table_source(self.app.repo, "FY2024:2.3")
        self.assertEqual((src.report_id, src.label, src.pages, src.source_file), ("FY2024", "Table 2.3", "page 18", "mock_2024.pdf"))
        self.assertTrue(src.from_pdf)
        series = series_sources(self.app.repo, "total mail volume to", ["First-Class Mail"], "Value")
        self.assertTrue(series)
        self.assertTrue(all(s.page_start == 12 and s.table_number == "1.1" for s in series))
        self.assertEqual(series[-1].years[1], max(s.years[1] for s in series))  # each printing with the years it supplied
        df = pl.DataFrame({"data_year": [2020, 2023], "report_id": ["FY2022", "FY2024"], "table_number": ["1.1", "1.1"]})
        self.assertEqual([s.table_id for s in stitched_sources(self.app.repo, df)], ["FY2022:1.1", "FY2024:1.1"])

    def test_mock_mode_has_stand_in_pdfs_and_every_report_is_listed(self):
        docs = self.app.sources.documents()
        self.assertTrue(docs and all(d.available for d in docs))
        self.assertEqual({d.report_id for d in docs}, set(self.app.repo.get_report_documents()["report_id"].to_list()))

    def test_the_pdf_route_opens_downloads_and_logs_once(self):
        client = self.clients["viewer"]

        def get(path, **kw):
            """GET and close the response (a file is streamed: the test client otherwise leaves it open)."""
            resp = client.get(path, **kw)
            resp.get_data()
            resp.close()
            return resp

        resp = get("/source-pdf/FY2024")
        self.assertEqual((resp.status_code, resp.mimetype), (200, "application/pdf"))
        self.assertTrue(resp.data.startswith(b"%PDF-"))
        self.assertIn("inline", resp.headers["Content-Disposition"])
        self.assertEqual(resp.headers["Cache-Control"], "private, max-age=3600")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment", get("/source-pdf/FY2024?download=1").headers["Content-Disposition"])
        before = len(self.app.audit.query())
        get("/source-pdf/FY2023", headers={"Range": "bytes=0-99"})
        get("/source-pdf/FY2023", headers={"Range": "bytes=100-199"})  # the viewer fetching more: not logged again
        opened = [e for e in self.app.audit.query()[: len(self.app.audit.query()) - before] if e["action"] == "open source PDF"]
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0]["target"], "FY2023")

    def test_the_pdf_route_refuses_what_it_should(self):
        self.assertEqual(self.app.server.test_client().get("/source-pdf/FY2024").status_code, 302)  # signed out: to the sign-in page
        client = self.clients["viewer"]
        for key in ("FY2099", "x" * 80, "file-0000000000000000", "mock_2024.pdf"):
            self.assertEqual(client.get("/source-pdf/" + key).status_code, 404, key)
        for path in ("/source-pdf/..%2F..%2Fapp.py", "/source-pdf/../../app.py"):  # no file: Dash's page shell, as for any unknown URL
            resp = client.get(path)
            self.assertNotEqual(resp.mimetype, "application/pdf")
            self.assertNotIn(b"import", resp.data[:4000])

    def test_my_files_downloads_are_owner_only(self):
        analyst, viewer = self.app.users.find("test-analyst"), self.app.users.find("test-viewer")
        item = self.app.library.save_bytes(analyst, "report", "Trends", b"%PDF-1.4 built report")
        resp = self.clients["analyst"].get(f"/files/item/{item.id}/download")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp.headers["Content-Disposition"])
        self.assertIn("Trends.pdf", resp.headers["Content-Disposition"])
        self.assertIn("inline", self.clients["analyst"].get(f"/files/item/{item.id}/download?inline=1").headers["Content-Disposition"])
        self.assertEqual(self.clients["viewer"].get(f"/files/item/{item.id}/download").status_code, 404)  # someone else's
        sheet = self.app.library.save_bytes(viewer, "sheet", "data.csv", b"a,b\n1,2\n", meta={"filename": "data.csv"})
        resp = self.clients["viewer"].get(f"/files/item/{sheet.id}/download?inline=1")
        self.assertIn("attachment", resp.headers["Content-Disposition"])  # only PDFs open in the browser

    def test_overview_lists_every_pdf_and_only_your_own_reports(self):
        analyst = self.app.users.find("test-analyst")
        mine = self.app.library.save_bytes(analyst, "report", "My trends report", b"%PDF-1.4 mine")
        self.app.library.save_bytes(self.app.users.find("test-root"), "report", "Root's private report", b"%PDF-1.4 theirs")
        resp = _fire(self.clients["analyst"], self.deps, "overview-pdfs.data", {("refresh-token", "data"): 0}).get_json()["response"]
        editions = [r["edition"] for r in resp["overview-pdfs"]["data"]]
        self.assertIn("FY2024", editions)
        self.assertIn("/source-pdf/FY2024?download=1", json.dumps(resp["overview-pdfs"]["data"]))
        built = json.dumps(resp["overview-built"]["data"])
        self.assertIn("My trends report", built)
        self.assertIn(f"/files/item/{mine.id}/download", built)
        self.assertNotIn("Root's private report", built)
        self.assertEqual(_fire(self.clients["viewer"], self.deps, "overview-pdfs.data", {("refresh-token", "data"): 0}).status_code, 204)

    def test_pages_link_their_numbers_to_the_pdf(self):
        trends = _fire(self.clients["analyst"], self.deps, "trends-values.data", {
            ("trends-table", "data"): "total mail volume to", ("trends-measure", "data"): "Value",
            ("trends-rows", "data"): ["First-Class Mail"], ("trends-editions", "value"): [], ("trends-forecast", "value"): [],
            ("trends-chart-type", "value"): "line", ("filter-state", "data"): {}, ("refresh-token", "data"): 0}).get_json()["response"]
        self.assertIn("/viewer?doc=FY", json.dumps(trends["trends-values"]["data"]))   # each value: the page it's printed on
        self.assertIn("page=12", json.dumps(trends["trends-sources"]))
        hero = _fire(self.clients["analyst"], self.deps, "trends-tg-hero.figure", {
            ("trends-table", "data"): "total mail volume to", ("trends-measure", "data"): "Value", ("trends-rows", "data"): ["First-Class Mail"],
            ("filter-state", "data"): {}, ("refresh-token", "data"): 0}).get_json()["response"]
        self.assertIn("Download PDF", json.dumps(hero["trends-tg-source"]))  # the line under the big graph
        meta = _fire(self.clients["analyst"], self.deps, "tables-meta.children", {("tables-table", "data"): "FY2024:2.3"}).get_json()
        self.assertIn("/viewer?doc=FY2024&page=18", json.dumps(meta))  # opens in the dashboard's viewer at its page
        self.assertIn("/source-pdf/FY2024?download=1", json.dumps(meta))
        issues = _fire(self.clients["analyst"], self.deps, "quality-issues.data", {("quality-kinds", "value"): [],
                       ("filter-state", "data"): {}, ("refresh-token", "data"): 0}).get_json()["response"]
        self.assertIn("page=40", json.dumps(issues["quality-issues"]["data"]))
        topic = _fire(self.clients["viewer"], self.deps, "topic-sources.children", {
            ("topic-lines", "data"): None, ("topic-forecast", "value"): [], ("topic-chart-type", "value"): "line",
            ("filter-state", "data"): {}, ("refresh-token", "data"): 0, ("topic-id", "data"): ind.catalog(self.app.repo)[0].id})
        self.assertEqual(topic.status_code, 200)  # viewers see sources on the Topics pages too

    def test_generated_reports_list_pages_and_escape_everything(self):
        src = Source("T", "FY2024", 2024, "2.3", 1, "<script>alert(1)</script>", 45, 46, "a&b.pdf", (2019, 2024))
        item = report_pdf._source_item(src)
        self.assertIn("pages 45–46", item)
        self.assertIn("&lt;script&gt;", item)
        self.assertNotIn("<script>", item)
        self.assertIn("a&amp;b.pdf", item)

    def test_the_chat_only_links_known_flask_addresses(self):
        for good in (pdf_href("FY2024", 45), pdf_href("FY2012-A", download=True), "/files/item/12/download", "/files/item/3/download?inline=1"):
            self.assertTrue(PDF_LINK.fullmatch(good), good)
        for bad in ("javascript:alert(1)", "//evil.example/x.pdf", "/source-pdf/../app.py", "/source-pdf/FY2024?download=1&x=<b>",
                    "https://evil.example/source-pdf/FY2024", "/files/item/x/download"):
            self.assertIsNone(PDF_LINK.fullmatch(bad), bad)


if __name__ == "__main__":
    unittest.main()
