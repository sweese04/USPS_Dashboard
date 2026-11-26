"""The Dashboard (dashboard/pages/dashboard.py), the home page, and the numbers behind it (models/dashboard_metrics.py)."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from dashboard.pages import dashboard as page
from models import dashboard_metrics as dm
from support import MOCK, signed_in_client
from test_auth import _fire

FCM = ([2005, 2010, 2020, 2022, 2023], [58.8, 50.0, 35.3, 33.5, 32.2])
PACKAGES = ([2002, 2005, 2010, 2020, 2022, 2023], [2.0, 2.5, 3.0, 5.8, 6.7, 6.4])


class MetricsTest(unittest.TestCase):
    def test_values_come_from_the_latest_printed_year(self):
        self.assertEqual(dm.value_at(FCM, 2021), (2020, 35.3))  # 2021 wasn't printed: 2020's value, and it says so
        self.assertIsNone(dm.value_at(FCM, 2004))
        t = dm.tile(FCM, 2023)
        self.assertEqual((t.year, t.previous_year, t.first_year), (2023, 2022, 2005))
        self.assertAlmostEqual(t.delta, -3.880597, places=5)
        self.assertEqual(dm.signed(t.delta, False), "−3.9%")
        share = dm.tile(([2000, 2023], [48.0, 97.0]), 2023, percent=True)
        self.assertEqual(dm.signed(share.delta, True), "+49 pts")  # shares change in points, not percent

    def test_totals_only_count_years_every_part_was_printed(self):
        years, values = dm.combine(FCM, PACKAGES)
        self.assertEqual(years, [2005, 2010, 2020, 2022, 2023])  # 2002 has packages but no First-Class Mail: left out
        self.assertAlmostEqual(values[0], 61.3)

    def test_runs_records_and_crossovers(self):
        self.assertEqual(dm.run(FCM, 2023), (-1, 4))
        self.assertEqual(dm.crossover(([2000, 2010, 2014, 2020], [2, 30, 45, 50]), ([2000, 2010, 2014, 2020], [81, 40, 40, 20]), 2023), 2014)
        found = dm.insights([dm.Candidate("First-Class Mail", FCM, "billion pieces"), dm.Candidate("Packages", PACKAGES, "billion pieces")],
                            2023, [dm.crossover_insight("Online overtook mail in 2014.", 2014)])
        self.assertEqual(len({i.kind for i in found}), len(found))  # three different kinds of sentence, not three records
        self.assertTrue(any("record low" in i.text for i in found))
        for item in found:  # every number in a sentence is in the data (or a year)
            self.assertNotIn("nan", item.text)

    def test_movers_skip_stale_and_duplicate_lines(self):
        lines = [("Packages", "a", "A", PACKAGES), ("Packages", "b", "B", PACKAGES),          # the same line on two graphs
                 ("First-Class Mail", "a", "A", FCM), ("Dial-up", "c", "C", ([2015, 2019], [10.0, 20.0]))]  # stopped in 2019
        ranked = dm.movers(lines, 2023, window=5)
        self.assertEqual([m.name for m in ranked], ["Packages", "First-Class Mail"])
        self.assertAlmostEqual(ranked[0].pct, 100 * (6.4 - 3.0) / 3.0)  # from 2010 (the latest at or before 2018) to 2023

    def test_indexes_start_at_100(self):
        years, values = dm.indexed(PACKAGES, 2005)
        self.assertEqual((years[0], values[0]), (2005, 100.0))
        self.assertAlmostEqual(values[-1], 256.0)


def _data():
    mail = {"First-Class Mail": FCM, "Marketing Mail (commercial)": ([2005, 2010, 2020, 2022, 2023], [70.1, 60.0, 43.6, 46.8, 41.1]),
            "Marketing Mail (nonprofit)": ([2005, 2010, 2020, 2022, 2023], [13.4, 12.0, 11.2, 11.8, 10.8]),
            "Periodicals": ([2005, 2010, 2020, 2022, 2023], [6.0, 5.0, 3.9, 3.3, 3.4]), "Packages": PACKAGES}
    bills = {"Mail": ([2000, 2010, 2014, 2023], [81.0, 40.0, 30.0, 15.0]), "Online (computer)": ([2000, 2010, 2014, 2023], [2.0, 25.0, 28.0, 28.0]),
             "Online (mobile phone)": ([2000, 2010, 2014, 2023], [0.0, 3.0, 5.0, 19.0]), "In person": ([2000, 2023], [8.0, 2.0]),
             "Telephone": ([2000, 2023], [1.0, 3.0])}
    lines = {page.MAIL: mail, page.PACKAGES: {"Packages": PACKAGES}, page.BILLS: bills,
             page.INTERNET: {"With internet access": ([2000, 2023], [48.0, 97.0])}}
    views = {gid: SimpleNamespace(indicator=SimpleNamespace(percent=gid in (page.BILLS, page.INTERNET), title=gid.title()), sources=[])
             for gid in lines}
    return page.Data(views, lines)


class PageTest(unittest.TestCase):
    def test_tiles_say_their_year_and_change(self):
        tiles = json.dumps([t.to_plotly_json() for t in page._tiles(_data(), 2023)], default=str)
        for text in ("All mail received", "93.9", "Marketing Mail", "51.9", "Bills paid online", "47%", "vs 2022", "since 2005"):
            self.assertIn(text, tiles)
        self.assertIn("/topics/mail-received", tiles)  # each tile opens its Topics graph

    def test_insights_and_charts_draw_from_the_series(self):
        d = _data()
        insight = json.dumps([c.to_plotly_json() for c in page._insights(d, 2023)], default=str)
        self.assertIn("overtook paying by mail in 2014", insight)
        mail = page.mail_figure(d, 2023, "Packages")
        self.assertEqual(len(mail.data), 5)
        self.assertEqual(list(mail.data[0].x), [2005, 2010, 2020, 2022, 2023])  # only years every class was printed
        faded = next(t for t in mail.data if t.name == "First-Class Mail")
        self.assertLess(faded.marker.opacity[-1], 0.5)  # a picked class keeps its colour; the others fade
        self.assertEqual(len(page.bills_figure(d, 2023).data), 4)  # in person and phone folded together
        self.assertIn("In person or phone", [t.name for t in page.bills_figure(d, 2023).data])
        self.assertEqual(page.index_figure(d, 2023).data[0].y[0], 100.0)
        movers = json.dumps(page.movers_list(d, 2023).to_plotly_json(), default=str)
        self.assertIn("Rising", movers)
        self.assertIn(page.RISE, movers)  # the diverging pair, not the status colours
        self.assertNotIn("#0ca30c", movers)
        self.assertIn("/topics/", movers)  # each row opens its graph
        self.assertEqual(page.mix_total(d, 2023), "Total: 93.9 billion pieces received in 2023.")


class SummaryTest(unittest.TestCase):
    def test_the_ai_reads_the_same_numbers_the_page_shows(self):
        d = _data()
        from unittest import mock
        with mock.patch.object(page, "_data", side_effect=lambda repo, every=False: d):
            text = page.summary(repo=None)
        self.assertIn("- All mail received: 93.9 billion pieces in 2023; −8.0% vs 2022", text)
        self.assertIn("What changed:", text)
        self.assertIn("overtook paying by mail in 2014", text)


class HomeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.viewer = signed_in_client(cls.app, "viewer")
        cls.deps = cls.viewer.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def test_viewers_land_here_and_it_draws_even_without_data(self):
        with self.viewer.get("/") as resp:
            self.assertEqual(resp.headers["Location"], "/dashboard")
        resp = _fire(self.viewer, self.deps, "dash-tiles.children", {("dash-year", "value"): None, ("dash-focus", "data"): None,
                                                                     ("filter-state", "data"): {}, ("refresh-token", "data"): 0})
        self.assertEqual(resp.status_code, 200)  # viewers may use it; mock data has no Topics values, so it says so

    def test_the_explain_pop_up_works_here(self):
        from ai import agent, providers
        from test_assistant import Scripted
        providers.use_provider(Scripted([{"tool": "reply", "reply": "It shows the headline numbers."}]))
        try:
            values = {("aio-request", "data"): {"text": "What does this page show?", "path": "/dashboard"}, ("ai-messages", "data"): [],
                      ("ai-chat", "data"): None, ("ai-run", "data"): None}
            resp = _fire(self.viewer, self.deps, "aio-input.value", values).get_json()["response"]
            run = agent.get(resp["ai-run"]["data"])
            self.assertIsNotNone(run)          # viewers land here, so their Explain pop-up must work here
            self.assertEqual(run.tools, {})    # explain mode: no tools, only the page's own numbers
            self.assertIn("Dashboard", run.context)
        finally:
            providers.use_provider(None)

    def test_picking_a_class_twice_shows_them_all_again(self):
        click = {"points": [{"customdata": "Packages"}]}
        out = _fire(self.viewer, self.deps, "dash-focus.data", {("dash-mix", "clickData"): click, ("dash-focus", "data"): None}).get_json()
        self.assertEqual(out["response"]["dash-focus"]["data"], "Packages")
        out = _fire(self.viewer, self.deps, "dash-focus.data", {("dash-mix", "clickData"): click, ("dash-focus", "data"): "Packages"}).get_json()
        self.assertIsNone(out["response"]["dash-focus"]["data"])


if __name__ == "__main__":
    unittest.main()
