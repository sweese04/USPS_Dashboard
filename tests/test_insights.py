"""Insights (models/insights.py, Trends → Insights): every series scored for its move, its surprise against the forecast and
its change in outlook, ranked like a market's movers, scanned in the background once per data version."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from models import insights as ins
from models.repository import AnalyticsRepository
from support import MOCK, signed_in_client
from test_table_links import build_db
from utils.db import DuckDBManager

YEARS = list(range(2010, 2021))


def row(key: str, move: float, **extra) -> dict:
    base = {"key": key, "kind": "table", "title": key, "series": key, "measure": "Value", "move_pct": move, "surprise_pct": move / 2,
            "revision_pct": None, "last_year": 2020, "prev_year": 2019, "last": 100 + move, "prev": 100.0, "flags": [], "href": "/x"}
    return {**base, **extra}


class ScoreTest(unittest.TestCase):
    def test_a_steady_series_then_a_jump(self):
        values = [100.0 + 2 * i for i in range(10)] + [160.0]  # rose 2 a year, then jumped
        s = ins.score(YEARS, values, percent=False)
        self.assertEqual((s["prev_year"], s["prev"], s["last"]), (2019, 118.0, 160.0))
        self.assertAlmostEqual(s["move_pct"], (160 - 118) / 118 * 100)
        self.assertAlmostEqual(s["expected"], 120.0, delta=1.0)  # the earlier years expected about 120
        self.assertGreater(s["surprise_pct"], 25)
        self.assertTrue(s["outside"])  # well outside the forecast's likely range
        self.assertEqual(s["next_year"], 2021)
        self.assertIsNotNone(s["outlook_pct"])

    def test_short_series_get_only_what_they_can(self):
        s = ins.score([2023, 2024], [10.0, 12.0], percent=False)
        self.assertAlmostEqual(s["move_pct"], 20.0)
        self.assertIsNone(s["expected"])
        self.assertIsNone(s["next"])
        self.assertIsNone(ins.score([2024], [5.0], percent=False)["move_pct"])

    def test_flags_mark_what_needs_a_persons_eye(self):
        self.assertEqual(ins.flags({"last": 500.0, "prev": 4.0, "last_year": 2025}, 2025), ["check"])         # over tenfold
        self.assertEqual(ins.flags({"last": -53.0, "prev": 86.0, "last_year": 2025}, 2025), ["check"])        # a count turned negative
        self.assertEqual(ins.flags({"last": 0.4, "prev": 0.2, "last_year": 2025}, 2025), ["small base"])
        self.assertEqual(ins.flags({"last": 0.4, "prev": 0.2, "last_year": 2025, "percent": True}, 2025), [])
        self.assertEqual(ins.flags({"last": 10.0, "prev": 9.0, "last_year": 2018}, 2025), ["stale"])

    def test_change_columns_are_not_values(self):
        for text in ("% Change 2014-2024", "% change 2020-2025 First-Class Ads1", "Change, 2003-2005", "Growth", "Percent change"):
            self.assertTrue(ins.CHANGE_RE.search(text), text)
        for text in ("Value", "Received", "Share of total mail", "Exchange of letters"):
            self.assertFalse(ins.CHANGE_RE.search(text), text)


class RankTest(unittest.TestCase):
    ROWS = [row("a", 50.0), row("b", -80.0), row("c", 5.0), row("d", 900.0, flags=["check"]), row("e", 30.0, flags=["stale"], last_year=2015),
            row("f", 50.0, kind="topic", title="A graph"), row("g", 20.0, revision_pct=-12.0)]

    def test_largest_first_with_the_doubtful_left_out(self):
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS)], ["b", "f", "g", "c"])  # f and a are the same numbers: the Topics line wins
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, flagged=True, stale=True)][:2], ["d", "b"])

    def test_directions_scopes_rankings_and_words(self):
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, direction="down")], ["b"])
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, scope="topics")], ["f"])
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, by="revision")], ["g"])
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, query="graph")], ["f"])
        self.assertEqual([r["key"] for r in ins.rank(self.ROWS, by="'; DROP", direction="sideways", scope="?")], ["b", "f", "g", "c"])
        self.assertEqual(len(ins.rank(self.ROWS, limit=2)), 2)

    def test_headlines(self):
        self.assertEqual(ins.headline(row("x", -20.0, last=80.0)), "x: x: 80.0 in 2020, down 20.0% from 100.0 in 2019.")
        surprise = ins.headline(row("x", 10.0, expected=100.0, surprise_pct=10.0, outside=True), "surprise")
        self.assertIn("10.0% above the 100.0 the forecast expected (outside its likely range)", surprise)


class ScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        build_db(Path(cls.tmp.name) / "hds.duckdb")
        cls.db = DuckDBManager(Path(cls.tmp.name) / "hds.duckdb", read_only=True)
        cls.repo = AnalyticsRepository(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.tmp.cleanup()

    def test_every_series_is_scored_and_linked_rows_are_marked(self):
        scan = ins.scan(self.repo, 3, topics=False)
        keys = {r["key"]: r for r in scan.rows}
        fcm = keys[f"t|first class mail received by household demographics|All Households|Value"]
        self.assertEqual((fcm["last_year"], fcm["last"], fcm["prev"]), (2024, 221.7, 244.4))
        self.assertIn("/trends?tab=chart&pick=", fcm["href"])
        self.assertEqual(scan.newest_year, 2025)
        self.assertTrue(any(r["linked"] for r in scan.rows))

    def test_the_service_scans_once_per_version_and_keeps_the_newest(self):
        with tempfile.TemporaryDirectory() as folder:
            version = {"n": 1}
            service = ins.InsightService(folder, self.repo, version=lambda: version["n"])
            self.assertTrue(service.ensure())
            self.assertTrue(service.wait(60))
            self.assertFalse(service.ensure())  # already scanned
            self.assertEqual(service.latest().version, 1)
            for n in range(2, 2 + ins.KEEP + 1):
                version["n"] = n
                service.ensure()
                service.wait(60)
            self.assertEqual(len(list(Path(folder).glob("insights-v*.json.gz"))), ins.KEEP)
            newest = service.latest()
            self.assertEqual((newest.version, newest.previous_version), (ins.KEEP + 2, ins.KEEP + 1))

    def test_a_scan_saved_in_an_older_format_is_redone(self):
        # The first live scan predated the Outlook's projections: its rows had no `outlook_class`, and because a file existed
        # it was never redone, so the Dashboard's Outlook stayed empty.
        import gzip
        import json
        with tempfile.TemporaryDirectory() as folder:
            old = {"version": 1, "generated_at": "2026-11-26 12:34", "rows": [{"key": "old", "last": 1.0}], "newest_year": 2025,
                   "previous_version": None, "seconds": 1.0}  # no "format": saved before formats were recorded
            Path(folder, "insights-v0001.json.gz").write_bytes(gzip.compress(json.dumps(old).encode("utf-8")))
            service = ins.InsightService(folder, self.repo, version=lambda: 1)
            self.assertEqual(service.latest().format, 1)  # still shown while it's redone
            self.assertFalse(service.current(1))
            self.assertTrue(service.ensure())
            self.assertTrue(service.wait(60))
            redone = service.latest()
            self.assertEqual(redone.format, ins.FORMAT)
            self.assertNotIn("old", {r["key"] for r in redone.rows})
            self.assertTrue(all("outlook_class" in r for r in redone.rows))
            self.assertFalse(service.ensure())  # current now
            self.assertEqual(ins.InsightService(folder, self.repo, version=lambda: 1).latest().format, ins.FORMAT)  # as saved


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.app.insights.ensure()
        cls.app.insights.wait(120)
        cls.analyst = signed_in_client(cls.app, "analyst")
        cls.deps = cls.analyst.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def fire(self, output: str, values: dict):
        from test_auth import _fire
        return _fire(self.analyst, self.deps, output, values).get_json()["response"]

    def test_the_tab_says_which_version_it_shows_and_ranks_everything(self):
        out = self.fire("ins-status.children", {("ins-poll", "n_intervals"): 1, ("filter-state", "data"): {}, ("refresh-token", "data"): 0})
        self.assertIn("Insights for data version", json.dumps(out["ins-status"]["children"]))
        self.assertTrue(out["ins-poll"]["disabled"])  # done: no more polling
        choices = {("ins-version", "data"): 1, ("ins-by", "value"): "move", ("ins-dir", "value"): "both", ("ins-scope", "value"): "all",
                   ("ins-opts", "value"): [], ("ins-q", "value"): ""}
        out = self.fire("ins-summary.children", choices)
        for graph_id in ("ins-g-movers", "ins-g-spread", "ins-g-sections", "ins-g-surprise", "ins-g-topics"):
            self.assertIn(graph_id, out)  # five graphs on the Insights tab
        cards = json.dumps(out["ins-cards"]["children"])
        self.assertIn("/trends?tab=chart", cards)
        self.assertRegex(cards, r"tone-(rise|fall)")  # green rose, red fell
        table = self.fire("ins-table.data", choices)  # the All series tab, following the same choices
        self.assertTrue(table["ins-table"]["data"])
        self.assertIn("Following the Insights tab's choices", json.dumps(table["ins-table-note"]["children"]))

    def test_viewers_cant_run_the_tab(self):
        """Trends needs the workspace permission; its Insights callbacks are gated with it (a viewer's call is refused)."""
        from test_auth import _fire
        viewer = signed_in_client(self.app, "viewer")
        resp = _fire(viewer, self.deps, "ins-status.children", {("ins-poll", "n_intervals"): 1})
        self.assertEqual(resp.status_code, 204)
        self.assertNotIn("ins-status", json.dumps(viewer.get("/_dash-dependencies").get_json()))  # not even in their callback map

    def test_an_insight_opens_its_series_on_over_time(self):
        """?pick=&measure=&row= (an insight card's address) picks that table, column and row."""
        from test_auth import _fire
        options = self.app.repo.get_trend_tables(min_years=4)
        key = options["title_key"][0]
        info = self.app.repo.get_compare_options(key)
        measure, row_key = info["measures"][-1], info["rows"][-1]
        out = _fire(self.analyst, self.deps, "trends-measure-catalog.data",
                    {("trends-table", "data"): key, ("filter-state", "data"): {},
                     ("trends-open", "data"): {"pick": key, "measure": measure, "row": row_key}}).get_json()["response"]
        self.assertEqual(out["trends-measure"]["data"], measure)
        self.assertEqual(out["trends-rows"]["data"], [row_key])
        junk = _fire(self.analyst, self.deps, "trends-measure-catalog.data",
                     {("trends-table", "data"): key, ("filter-state", "data"): {},
                      ("trends-open", "data"): {"pick": key, "measure": "<nope>", "row": ["x"]}}).get_json()["response"]
        self.assertEqual(junk["trends-measure"]["data"], info["measures"][0])  # not this table's: the usual first column

    def test_junk_controls_fall_back_to_the_defaults(self):
        junk = {("ins-version", "data"): 1, ("ins-by", "value"): {"x": 1}, ("ins-dir", "value"): 7, ("ins-scope", "value"): None,
                ("ins-opts", "value"): ["flagged", {"y": 2}], ("ins-q", "value"): ["a"]}
        self.assertIn("ins-g-movers", self.fire("ins-summary.children", junk))
        self.assertIn("ins-table", self.fire("ins-table.data", junk))


class GraphsTest(unittest.TestCase):
    """The Insights graphs, from a handful of rows (insights_view)."""
    ROWS = [row("up big", 60.0, section="Packages", kind="topic", years=[2021, 2022, 2023], values=[1.0, 2.0, 3.2], next_year=2024,
                next=3.5, next_low=3.0, next_high=4.0),
            row("down", -30.0, section="Advertising"), row("up small", 4.0, section="Packages"), row("flat", 0.5, section="Bills")]

    def test_colours_follow_direction(self):
        from dashboard import insights_view as iv
        movers = iv.movers_figure(self.ROWS, "move")
        colours = dict(zip(movers.data[0].y, movers.data[0].marker.color))
        self.assertEqual(colours["up big · up big"], iv.COLOURS["rise"]["mark"])
        self.assertEqual(colours["down · down"], iv.COLOURS["fall"]["mark"])
        self.assertEqual(movers.data[0].x[0], -30.0)  # falls left of zero, rises right: direction never rests on colour alone
        spread = iv.spread_figure(self.ROWS, "move")
        self.assertEqual(sum(spread.data[0].y), 4)
        sections = iv.sections_figure(self.ROWS, "move")
        self.assertEqual({t.name for t in sections.data}, {"Fell", "Rose"})
        self.assertEqual(len(iv.topics_figure(self.ROWS, "move").data), 3)  # history, newest point, forecast with its range
        self.assertIn("Rose", json.dumps(iv.colour_key().to_plotly_json(), default=str))
        self.assertEqual(iv._signed(-12.34), "▼ −12.3%")


if __name__ == "__main__":
    unittest.main()
