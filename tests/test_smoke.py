"""Boot and data-layer smoke tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

import polars as pl

from dashboard.factory import create_app, create_db
from models.repository import AnalyticsRepository, HdsFilters
from models.schema import ensure_schema
from utils.db import MEMORY_DB, DuckDBManager, QueryCache
from tests.support import MOCK, account, signed_in_client
from utils.mock_data import seed_mock_database

PAGE_PATHS = (
    "/", "/topics", "/topics/bills-paid-by-method", "/reports", "/overview", "/tables", "/compare", "/insights", "/quality",
    "/requests", "/builder", "/add-data", "/versions", "/users", "/account",
)


class QueryCacheTest(unittest.TestCase):
    def test_lru_eviction_and_ttl(self):
        cache = QueryCache(max_entries=2, ttl_seconds=0.05)
        df = pl.DataFrame({"a": [1]})
        cache.set("a", df)
        cache.set("b", df)
        cache.get("a")  # touch a -> b is least recent
        cache.set("c", df)
        self.assertIsNone(cache.get("b"))
        self.assertIsNotNone(cache.get("a"))
        time.sleep(0.06)
        self.assertIsNone(cache.get("a"))
        self.assertEqual(cache.stats().evictions, 1)


class DuckDBManagerTest(unittest.TestCase):
    def test_mock_database_and_caching(self):
        with DuckDBManager(MEMORY_DB, bootstrap=seed_mock_database) as db:
            self.assertEqual(db.list_tables(), ["hds_changes", "hds_indicators", "hds_issues", "hds_reports", "hds_tables",
                                                "hds_value_history", "hds_values", "v_hds_values"])
            self.assertEqual(db.scalar("SELECT COUNT(*) FROM hds_reports"), 4)
            first = db.query("SELECT report_id, SUM(value) v FROM hds_values GROUP BY 1")
            second = db.query("SELECT report_id,   SUM(value) v FROM hds_values GROUP BY 1")
            self.assertIs(first, second)  # whitespace-normalised cache key
            self.assertGreaterEqual(db.cache.stats().hits, 1)

    def test_mock_is_deterministic(self):
        sums = []
        for _ in range(2):
            with DuckDBManager(MEMORY_DB, bootstrap=seed_mock_database) as db:
                sums.append(db.scalar("SELECT SUM(value) FROM hds_values"))
        self.assertEqual(sums[0], sums[1])

    def test_file_database_gets_schema_then_opens_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "test.duckdb"
            db = DuckDBManager(path, bootstrap=ensure_schema)
            try:
                self.assertTrue(db.read_only)
                self.assertEqual(db.scalar("SELECT COUNT(*) FROM hds_values"), 0)
                with self.assertRaises(PermissionError):
                    db.execute("DELETE FROM hds_values")
            finally:
                db.close()

    def test_threads_get_distinct_cursors(self):
        import threading

        with DuckDBManager(MEMORY_DB, bootstrap=seed_mock_database) as db:
            cursors, counts = [], []

            def work():
                cursors.append(db.cursor())
                counts.append(db.scalar("SELECT COUNT(*) FROM hds_reports", cache=False))

            threads = [threading.Thread(target=work) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len({id(c) for c in cursors}), 4)
            self.assertEqual(counts, [4] * 4)


class RepositoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = create_db(MOCK)
        cls.repo = AnalyticsRepository(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_filters_narrow_results(self):
        everything = self.repo.get_totals()
        one = self.repo.get_totals(HdsFilters(reports=("FY2024",), year_min=2024, year_max=2024))
        self.assertEqual(everything["reports"], 4)
        self.assertEqual(one["reports"], 1)
        self.assertLess(one["cells"], everything["cells"])
        self.assertEqual((one["first_year"], one["last_year"]), (2024, 2024))

    def test_empty_filter_result(self):
        totals = self.repo.get_totals(HdsFilters.from_state({"reports": ["FY1900"]}))
        self.assertEqual(totals["cells"], 0)
        self.assertTrue(self.repo.get_report_summary(HdsFilters(reports=("FY1900",))).is_empty())

    def test_compare_uses_newest_edition_per_year(self):
        title_key = self.repo.get_comparable_tables()["title_key"].to_list()
        self.assertIn("total mail volume to", title_key)
        options = self.repo.get_compare_options("total mail volume to")
        self.assertEqual(options["measures"], ["Value"])
        latest = self.repo.get_compare_series("total mail volume to", ["Periodicals"], "Value")
        self.assertEqual(latest["data_year"].to_list(), list(range(2019, 2025)))
        self.assertEqual(latest.filter(latest["data_year"] == 2022)["report_id"].item(), "FY2024")
        every = self.repo.get_compare_series("total mail volume to", ["Periodicals"], "Value", all_editions=True)
        self.assertEqual(every.filter(every["data_year"] == 2022).height, 3)  # printed in FY2022, FY2023, FY2024

    def test_demographic_rows_follow_report_years(self):
        series = self.repo.get_compare_series(
            "household income and mail volume", ["Household Income › $100,000 or More"], "Received"
        )
        self.assertEqual(series["data_year"].to_list(), [2021, 2022, 2023, 2024])

    def test_table_grid_matches_printed_layout(self):
        grid = self.repo.get_table_grid("FY2024:2.3")
        self.assertEqual(grid.columns, ["Group", "Row", "Received", "Sent"])
        self.assertEqual(grid["Row"].to_list()[0], "Under $35,000")


class AppBootTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.client = signed_in_client(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def test_routes_serve(self):
        for path in (*PAGE_PATHS, "/_dash-layout", "/_dash-dependencies"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_page_layouts_build(self):
        from flask import g

        from dashboard.pages import PAGES

        with self.app.server.test_request_context("/"):  # layouts may look up asset URLs
            g.user = account(self.app, "root")
            for page in PAGES:
                with self.subTest(page=page.NAME):
                    self.assertIsNotNone(page.layout())

    def test_healthz(self):
        body = self.client.get("/healthz").get_json()
        self.assertTrue(body["ok"])
        self.assertIn("hds_values", body["tables"])

    def test_every_callback_executes(self):
        """Fire each registered callback through Dash's HTTP endpoint with realistic inputs."""
        filter_state = {"reports": [], "year_min": 2019, "year_max": 2024}
        values = {
            ("url", "pathname"): "/",
            ("_pages_location", "pathname"): "/topics/bills-paid-by-method",
            ("_pages_location", "search"): "",
            ("topic-id", "data"): "bills-paid-by-method",
            ("topic-lines", "data"): ["Mail", "Online (computer)"],
            ("topic-forecast", "value"): ["on"],
            ("topic-chart-type", "value"): "bar",
            ("compare-chart-type", "value"): "area",
            ("fi-chart-type", "value"): "scatter",
            ("filter-state", "data"): filter_state,
            ("refresh-token", "data"): 0,
            ("refresh-btn", "n_clicks"): 1,
            ("filter-reset", "n_clicks"): 1,
            ("filter-reports", "value"): ["FY2024"],
            ("filter-years", "value"): [2019, 2024],
            ("tables-table", "data"): "FY2024:1.1",
            ("tables-table-browse", "data"): "FY2023",
            ("compare-table", "data"): "total mail volume to",
            ("compare-measure", "data"): "Value",
            ("compare-rows", "data"): ["Periodicals", "Marketing Mail"],
            ("compare-editions", "value"): ["all"],
            ("quality-kinds", "value"): ["uncaptioned_grid"],
            ("fi-table", "data"): "total mail volume to",
            ("fi-measure", "data"): "Value",
            ("fi-rows", "data"): ["Periodicals", "Marketing Mail"],
            ("fi-start", "value"): 2019,
            ("fi-formula", "data"): "auto",
            ("fi-horizon", "value"): 5,
            ("fi-pick", "data"): {"title_key": "total mail volume to", "measure": "Value", "row": "Periodicals"},
            ("fi-cat-table", "data"): "household income and mail volume",
            ("fi-cat-measure", "data"): "Received",
            ("fi-cat-group", "value"): "Household Income",
            ("fi-cat-formula", "data"): "damped",
            ("fi-cat-horizon", "value"): 3,
            ("fi-cat-tracker", "active_cell"): {"row": 0, "column": 0, "column_id": "row"},
            ("users-create", "n_clicks"): 1,
            ("account-save", "n_clicks"): 1,
        }
        from dashboard.pages import PAGES, in_nav

        nav_ids = [{"type": "nav-link", "index": page.PATH} for page in PAGES if in_nav(page)]

        deps = [d for d in self.client.get("/_dash-dependencies").get_json() if not d.get("clientside_function")]
        self.assertGreaterEqual(len(deps), 8)
        for dep in deps:
            with self.subTest(output=dep["output"]):
                payload = {
                    "output": dep["output"],
                    "outputs": _outputs(dep["output"], nav_ids),
                    "inputs": [_prop(i, values, nav_ids) for i in dep["inputs"]],
                    "state": [_prop(s, values, nav_ids) for s in dep["state"]],
                    "changedPropIds": [f"{_id_str(dep['inputs'][0]['id'])}.{dep['inputs'][0]['property']}"],
                }
                resp = self.client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")
                self.assertIn(resp.status_code, (200, 204), resp.get_data(as_text=True)[:500])  # 204: ran, nothing to update


class CallbackOutputTest(unittest.TestCase):
    """What the main callbacks return, checked against the mock data (not just that they respond)."""

    STATE = {"reports": [], "year_min": 2019, "year_max": 2024}

    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.client = signed_in_client(cls.app)
        cls.deps = cls.client.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def call(self, output_part: str, values: dict, changed: str = "") -> dict:
        """Fire the callback whose output includes `output_part`; returns {component id: {prop: value}}.

        `changed` names the input that triggered it ("id.prop"); by default its first input.
        """
        dep = next(d for d in self.deps if output_part in d["output"] and not d.get("clientside_function"))
        prop = lambda i: {"id": i["id"], "property": i["property"], "value": values.get((i["id"], i["property"]))}  # noqa: E731
        payload = {
            "output": dep["output"],
            "outputs": _outputs(dep["output"], []),
            "inputs": [prop(i) for i in dep["inputs"]],
            "state": [prop(i) for i in dep["state"]],
            "changedPropIds": [changed or f"{dep['inputs'][0]['id']}.{dep['inputs'][0]['property']}"],
        }
        resp = self.client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        return resp.get_json()["response"]

    def test_overview_kpis_follow_filters(self):
        out = self.call("kpi-reports-value", {("filter-state", "data"): {"reports": ["FY2024"], "year_min": 2022, "year_max": 2024}})
        self.assertEqual(out["kpi-reports-value"]["children"], "1")
        self.assertEqual(out["kpi-years-value"]["children"], "2022–2024")
        self.assertEqual([r["report"] for r in out["overview-reports-table"]["data"]], ["FY2024"])

    def test_compare_plots_newest_edition_per_year(self):
        out = self.call("compare-chart.figure", {
            ("compare-table", "data"): "total mail volume to", ("compare-measure", "data"): "Value",
            ("compare-rows", "data"): ["Periodicals"], ("compare-editions", "value"): [],
            ("filter-state", "data"): self.STATE,
        })
        rows = out["compare-values"]["data"]
        self.assertEqual([r["data_year"] for r in rows], list(range(2019, 2025)))
        self.assertEqual({r["series"] for r in rows}, {"Periodicals"})
        self.assertEqual(next(r["report_id"] for r in rows if r["data_year"] == 2022), "FY2024")
        names = {t.get("name") for t in out["compare-chart"]["figure"]["data"]}
        self.assertIn("Periodicals", names)

    def test_forecast_starts_after_latest_year_inside_its_range(self):
        out = self.call("fi-chart.figure", {
            ("fi-table", "data"): "total mail volume to", ("fi-measure", "data"): "Value",
            ("fi-rows", "data"): ["Periodicals"], ("fi-formula", "data"): "linear", ("fi-horizon", "value"): 3,
            ("filter-state", "data"): self.STATE,
        })
        rows = out["fi-forecast-table"]["data"]
        self.assertEqual([r["year"] for r in rows], [2025, 2026, 2027])  # mock data runs to 2024
        for r in rows:
            self.assertLessEqual(r["low"], r["forecast"])
            self.assertLessEqual(r["forecast"], r["high"])
            self.assertEqual(r["formula"], "Linear trend")

    def test_table_explorer_shows_the_picked_table(self):
        out = self.call("tables-grid.data", {("tables-table", "data"): "FY2024:2.3"})
        self.assertEqual([c["id"] for c in out["tables-grid"]["columns"]], ["Group", "Row", "Received", "Sent"])
        self.assertEqual(out["tables-grid"]["data"][0]["Row"], "Under $35,000")

    def test_table_hub_browses_another_report_without_changing_the_table(self):
        values = {("tables-table-browse", "data"): "FY2023", ("tables-table", "data"): "FY2024:2.3"}
        out = self.call("tables-table-catalog.data", values, changed="tables-table-browse.data")
        catalog = out["tables-table-catalog"]["data"]
        self.assertEqual(catalog["category"], "FY2023")
        self.assertEqual({i["category"] for i in catalog["items"]}, {"FY2023"})
        self.assertNotIn("tables-table", out)  # browsing never changes the committed table


def _id_str(id_):
    return id_ if isinstance(id_, str) else json.dumps(id_, sort_keys=True, separators=(",", ":"))


def _parse_id(id_str):
    return json.loads(id_str) if id_str.startswith("{") else id_str


def _outputs(output_key, nav_ids):
    outputs = []
    for part in output_key[2:-2].split("...") if output_key.startswith("..") else [output_key]:
        id_str, prop = part.rsplit(".", 1)
        id_ = _parse_id(id_str)
        if isinstance(id_, dict) and id_.get("index") == ["ALL"]:
            outputs.append([{"id": n, "property": prop} for n in nav_ids])
        else:
            outputs.append({"id": id_, "property": prop})
    return outputs if output_key.startswith("..") else outputs[0]


def _prop(dep, values, nav_ids):
    id_ = _parse_id(dep["id"])
    if isinstance(id_, dict):
        return [{"id": n, "property": dep["property"], "value": n} for n in nav_ids]
    return {"id": id_, "property": dep["property"], "value": values.get((id_, dep["property"]))}


if __name__ == "__main__":
    unittest.main()
