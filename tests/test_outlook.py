"""The Dashboard's Outlook, What if and Make a graph: ten-year classes (models/insights.classify, models/outlook.py), scenarios
(models/scenarios.py, dashboard/whatif_view.py) and graphs from the person's own data (dashboard/pages/builder.py)."""
from __future__ import annotations

import json
import unittest

from ai import providers
from dashboard import whatif_view
from dashboard.pages import builder
from models import insights as ins
from models import outlook, scenarios
from support import MOCK, signed_in_client
from test_auth import _fire

YEARS = list(range(2010, 2026))
PATH_YEARS = list(range(2026, 2036))


def projected(key: str, values: list[float], path: list[float], *, spread: float = 0.05, **extra) -> dict:
    """A scan row with a ten-year path (its likely range `spread` either side)."""
    years = YEARS[-len(values):]
    row = {"key": key, "kind": "table", "title": f"Table {key}", "series": key, "measure": "Value", "flags": [], "href": f"/x/{key}",
           "years": years, "values": values, "points": len(values), "last_year": years[-1], "last": values[-1], "percent": False,
           "path_years": PATH_YEARS, "path": path, "path_low": [v * (1 - spread) for v in path], "path_high": [v * (1 + spread) for v in path],
           "error_pct": 3.0, "outlook10_pct": (path[-1] - values[-1]) / abs(values[-1]) * 100}
    row.update(extra)
    row["outlook_class"] = ins.classify({**row, "newest_year": 2025})
    return row


def line(start: float, step: float, n: int = 10) -> list[float]:
    return [start + step * i for i in range(n)]


class Answers(providers.Provider):
    """A stand-in model whose complete_json returns the next prepared answer."""

    name, label = "answers", "Answers"

    def __init__(self, *answers):
        super().__init__(model="test")
        self.answers, self.asked = list(answers), []

    def status(self):
        return providers.Status(True, "Ready")

    def complete_json(self, system, user, schema, think=None):
        self.asked.append(user)
        return self.answers.pop(0)


class ClassifyTest(unittest.TestCase):
    def test_rising_declining_steady_and_too_uncertain(self):
        self.assertEqual(projected("up", line(50, 2), line(70, 3))["outlook_class"], "rising")
        self.assertEqual(projected("down", line(100, -2), line(80, -2))["outlook_class"], "declining")
        self.assertEqual(projected("flat", line(100, 0.2), line(102, 0.3))["outlook_class"], "steady")
        self.assertEqual(projected("short", line(50, 2, 4), line(60, 3))["outlook_class"], "uncertain")        # four years only
        self.assertEqual(projected("zero", line(100, -2), line(80, -8))["outlook_class"], "uncertain")         # runs into zero
        self.assertEqual(projected("dk", line(50, 2), line(70, 3), series="Don't know")["outlook_class"], "uncertain")  # a non-answer
        old = projected("old", line(50, 2), line(70, 3))
        self.assertEqual(ins.classify({**old, "last_year": 2020, "newest_year": 2025}), "uncertain")          # nothing recent

    def test_ranks_counts_and_the_plain_summary(self):
        rows = [projected("big", line(50, 2), line(70, 6)), projected("small", line(52, 2), line(72, 2.5)),
                projected("down", line(100, -2), line(80, -2)), projected("flat", line(100, 0.2), line(102, 0.3)),
                projected("flagged", line(50, 2), line(70, 9), flags=["check"])]
        self.assertEqual([r["key"] for r in outlook.rank(rows, "rising")], ["big", "small"])  # biggest first; flagged left out
        self.assertEqual([r["key"] for r in outlook.rank(rows, "<junk>")], ["big", "small"])  # unknown class: coming up
        self.assertEqual(outlook.counts(rows), {"rising": 2, "declining": 1, "steady": 1, "uncertain": 0})
        twin = projected("twin", line(50, 2), line(70, 5.5), kind="topic")  # the same printed numbers as "big", as a Topics line
        self.assertEqual([r["key"] for r in outlook.rank(rows + [twin], "rising")], ["twin", "small"])
        text = outlook.plain(outlook.rank(rows, "rising"), outlook.rank(rows, "declining"), outlook.counts(rows))
        self.assertIn("2 are coming up", text)
        self.assertIn("big (Table big)", text)

    def test_the_ai_summary_is_kept_only_if_its_numbers_check_out(self):
        rows = [projected("big", line(50, 2), line(70, 6)), projected("down", line(100, -2), line(80, -2))]
        rising, declining, tally = outlook.rank(rows, "rising"), outlook.rank(rows, "declining"), outlook.counts(rows)
        good = outlook.narrate(Answers({"summary": "One series is coming up and one is in decline."}), rising, declining, tally)
        self.assertEqual(good, "One series is coming up and one is in decline.")
        self.assertIsNone(outlook.narrate(Answers({"summary": "Packages will reach 9,999 by 2035."}), rising, declining, tally))

    def test_series_are_named_so_a_row_label_cant_be_misread(self):
        # The AI once read the bare row "Less than 12" as "households aged 12-17": the facts now carry the column and table.
        band = projected("band", line(50, 2), line(70, 6), series="Less than 12", measure="Median Annual Household Income",
                         table_number="2.2", title="Characteristics of Higher- and Lower-Mail-Volume Households")
        self.assertEqual(outlook.name(band), "Less than 12 · Median Annual Household Income "
                                             "(Table 2.2, Characteristics of Higher- and Lower-Mail-Volume Households)")
        facts = outlook.facts([band], [], outlook.counts([band]))
        self.assertIn("Less than 12 · Median Annual Household Income (Table 2.2,", facts)
        topic = projected("pk", line(20, 1), line(30, 1), kind="topic", series="Packages", measure="", title="Packages households receive",
                          units="Pieces per household per year")
        self.assertEqual(outlook.name(topic), "Packages (Packages households receive, pieces per household per year)")
        self.assertIn("never guess what a row label means", outlook.SYSTEM)


class ScenarioTest(unittest.TestCase):
    def setUp(self):
        drv = scenarios.DRIVERS["internet"].series
        self.driver = projected(drv, [40 + 3 * i + (2 if i % 2 else 0) for i in range(10)], line(72, 1))
        self.driver["key"] = drv
        wiggle = [0, 2, 0, 2, 0, 2, 0, 2, 0, 2]
        # follows the driver's ups and downs the opposite way (e-mail replacing letters)
        self.follows = projected("letters", [200 - 6 * i - 2 * w for i, w in enumerate(wiggle)], line(140, -2))
        self.unrelated = projected("other", [50 + (3 if i in (2, 7) else 0) for i in range(10)], line(50, 0.1))

    def test_assumptions_are_rebuilt_from_known_values_only(self):
        raw = [{"driver": "internet", "change_pct": -500, "by_year": 1999, "why": "x" * 900}, {"driver": "internet", "change_pct": 5},
               {"driver": "<script>", "change_pct": 5}, {"driver": "packages", "change_pct": "lots"}, "junk",
               {"driver": "packages", "change_pct": float("nan")}, {"driver": "e_bills", "change_pct": 20, "by_year": 2099}]
        out = scenarios.clean(raw, 2026, 2035)
        self.assertEqual([a["driver"] for a in out], ["internet", "e_bills"])  # each driver once; junk dropped
        self.assertEqual((out[0]["change_pct"], out[0]["by_year"], len(out[0]["why"])), (-90.0, 2026, 200))
        self.assertEqual(out[1]["by_year"], 2035)
        self.assertEqual(scenarios.clean({"driver": "internet"}, 2026, 2035), [])

    def test_assumptions_phase_in(self):
        self.assertEqual([scenarios.ramp(y, 2026, 2030) for y in (2025, 2026, 2030, 2035)], [0.0, 0.2, 1.0, 1.0])

    def test_series_that_moved_with_a_driver_follow_it(self):
        fit = scenarios.sensitivity(self.follows, self.driver)
        self.assertLess(fit[0], -scenarios.MIN_R)          # moved the opposite way
        self.assertIsNone(scenarios.sensitivity(self.follows, {"years": [], "values": []}))
        result = scenarios.apply([self.driver, self.follows, self.unrelated], [{"driver": "internet", "change_pct": -20, "by_year": 2030}])
        moved = {r["key"]: r for r in result["rows"]}
        self.assertIn("letters", moved)
        self.assertNotIn("other", moved)                    # never followed the driver
        self.assertGreater(moved["letters"]["path"][-1], self.follows["path"][-1])  # less internet: more letters
        self.assertLess(moved[self.driver["key"]]["path"][-1], self.driver["path"][-1])
        self.assertTrue(all(v >= 0 for r in result["rows"] for v in r["path"]))
        self.assertIn("letters", scenarios.plain_story(result))
        self.assertEqual(scenarios.biggest(result, True)[0]["key"], "letters")

    def test_a_loss_is_never_more_than_everything(self):
        result = scenarios.apply([self.driver, self.follows], [{"driver": "internet", "change_pct": 200, "by_year": 2027}])
        self.assertTrue(result["rows"])
        for r in result["rows"]:
            self.assertGreaterEqual(r["effect_pct"], -100)
            self.assertTrue(all(v >= scenarios.MIN_FACTOR * b - 1e-9 for v, b in zip(r["path"], r["base_path"])))

    def test_the_story_stays_with_its_assumptions_in_any_order(self):
        a = [{"driver": "internet", "change_pct": -20.0, "by_year": 2030}, {"driver": "packages", "change_pct": 30.0, "by_year": 2032}]
        self.assertTrue(whatif_view._same(a, list(reversed(a))))
        self.assertFalse(whatif_view._same(a, a[:1]))
        self.assertFalse(whatif_view._same("junk", a))

    def test_the_csv_never_holds_a_spreadsheet_formula(self):
        self.follows["series"] = "=HYPERLINK(\"http://evil\")"
        result = scenarios.apply([self.driver, self.follows], [{"driver": "internet", "change_pct": -20, "by_year": 2030}])
        text = whatif_view.csv_text(result)
        self.assertIn("'=HYPERLINK", text)
        self.assertNotIn("\n=HYPERLINK", text)

    def test_the_ai_only_picks_drivers_and_sizes(self):
        answer = {"title": "Mail comeback", "assumptions": [{"driver": "internet", "change_pct": -25, "by_year": 2032, "why": "less online"},
                                                            {"driver": "teleport", "change_pct": 50, "by_year": 2030}]}
        title, assumptions = scenarios.parse(Answers(answer), "What if people use the internet less?", 2026, 2035)
        self.assertEqual(title, "Mail comeback")
        self.assertEqual([(a["driver"], a["change_pct"], a["by_year"]) for a in assumptions], [("internet", -25.0, 2032)])


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.app.insights.ensure()
        cls.app.insights.wait(120)
        cls.analyst = signed_in_client(cls.app, "analyst")
        cls.viewer = signed_in_client(cls.app, "viewer")
        cls.deps = cls.analyst.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def fire(self, client, output, values, changed=""):
        resp = _fire(client, self.deps, output, values, changed)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        return resp.get_json()["response"]

    def test_the_outlook_tab_shows_where_series_are_heading(self):
        status = self.fire(self.viewer, "outlook-status.children", {("outlook-poll", "n_intervals"): 1, ("filter-state", "data"): {},
                                                                   ("refresh-token", "data"): 0})
        self.assertIn("Ten-year projections", json.dumps(status["outlook-status"]["children"]))
        token = status["outlook-version"]["data"]
        out = self.fire(self.viewer, "outlook-summary.children", {("outlook-version", "data"): token, ("outlook-scope", "value"): "<junk>"})
        self.assertIn("What we expect", json.dumps(out["outlook-summary"]["children"]))
        self.assertIn("Holding steady", json.dumps(out["outlook-steady-title"]["children"]))
        keys = out["outlook-keys"]["data"]
        if keys:  # mock data: whatever it projects, the first card's year by year opens
            years = self.fire(self.viewer, "outlook-chart.figure", {("outlook-picked", "data"): keys[0], ("outlook-version", "data"): token})
            self.assertEqual(len(years["outlook-table"]["data"]), ins.HORIZON)
        empty = self.fire(self.viewer, "outlook-chart.figure", {("outlook-picked", "data"): {"not": "a key"}})
        self.assertEqual(empty["outlook-table"]["data"], [])

    def test_what_if_needs_the_ai_permission(self):
        self.assertNotIn("whatif-go", json.dumps(self.fire(self.viewer, "_pages_content", {("_pages_location", "pathname"): "/dashboard",
                                                                                             ("_pages_location", "search"): ""})))
        values = {("whatif-go", "n_clicks"): 1, ("whatif-q", "value"): "What if?"}
        out = self.fire(self.viewer, "whatif-status.children", values, "whatif-go.n_clicks")
        self.assertIn("needs an Analyst", json.dumps(out))
        sliders = {(json.dumps({"driver": k, "type": whatif_view.SLIDER}, separators=(",", ":")), "value"): 20 for k in scenarios.DRIVERS}
        self.assertIsNone(self.fire(self.viewer, "whatif-result.children", {**sliders, ("whatif-ai", "data"): None})["whatif-result"]["children"])

    def test_sliders_draw_a_scenario_without_the_ai(self):
        dep = next(d for d in self.deps if d["output"] == "whatif-result.children")
        slider_input = next(i for i in dep["inputs"] if isinstance(i["id"], dict) or "driver" in str(i["id"]))
        payload = {"output": dep["output"], "outputs": {"id": "whatif-result", "property": "children"},
                   "inputs": [[{"id": {"type": whatif_view.SLIDER, "driver": k}, "property": "value", "value": -30 if k == "internet" else 0}
                               for k in scenarios.DRIVERS],
                              {"id": "whatif-ai", "property": "data", "value": {"title": "<b>Mine</b>", "assumptions": "junk"}}],
                   "changedPropIds": ["whatif-ai.data"]}
        self.assertTrue(slider_input)
        resp = self.analyst.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        body = json.dumps(resp.get_json()["response"])
        self.assertIn("Home internet use", body)
        self.assertIn("Scenario", body)

    def test_make_a_graph_reads_pasted_data(self):
        paste = "Mail\t2019\t2020\t2021\nLetters\t10\t9\t8\nPackages\t3\t4\t6\n"
        out = self.fire(self.analyst, "mg-data.data", {("mg-paste", "value"): paste}, "mg-paste.value")
        data = out["mg-data"]["data"]
        self.assertEqual({c["row_label"] for c in data["cells"]}, {"Letters", "Packages"})
        self.assertEqual({c["period_year"] for c in data["cells"]}, {2019, 2020, 2021})
        hero = self.fire(self.analyst, "mg-tg-hero.figure", {("mg-source", "value"): "mine", ("mg-data", "data"): data,
                                                              ("filter-state", "data"): {}, ("refresh-token", "data"): 0})
        self.assertTrue(hero["mg-tg-hero"]["figure"]["data"])  # the dashboard drew a graph from it
        junk = self.fire(self.analyst, "mg-tg-hero.figure", {("mg-source", "value"): "mine", ("mg-data", "data"): {"cells": ["x", {"value": "y"}]},
                                                              ("filter-state", "data"): {}, ("refresh-token", "data"): 0})
        self.assertIn("mg-tg-hero", junk)  # junk from the browser: no graph, no error

    def test_the_browsers_cells_are_rebuilt(self):
        frame = builder.frame([{"row_label": "A", "column_label": "2020", "period_year": 2020, "value": "3.5", "evil": 1},
                               {"row_label": {"x": 1}, "value": 2}, "junk", {"row_label": "B", "value": None}])
        self.assertEqual(frame.height, 2)
        self.assertNotIn("evil", frame.columns)
        self.assertIsNone(frame["row_label"][1])


if __name__ == "__main__":
    unittest.main()
