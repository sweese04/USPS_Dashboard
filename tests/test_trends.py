"""Trends (dashboard/pages/trends.py): the page that merged Compare Across Years and Future Insights. Old addresses
redirect here; one table list covers both; the Forecast switch turns the projections (and their details) on; the
Category tracker opens a row on Over time with Forecast on."""
from __future__ import annotations

import json
import unittest

from ai import guard
from dashboard import assistant as tools
from dashboard.pages import trends
from support import MOCK, account, signed_in_client
from test_auth import _fire

TABLE = "total mail volume to"


class MovedTest(unittest.TestCase):
    def test_old_addresses_translate(self):
        self.assertEqual(trends.moved_to("/compare", {}), "/trends")
        self.assertEqual(trends.moved_to("/compare", {"tab": "values"}), "/trends?tab=values")
        self.assertEqual(trends.moved_to("/insights", {}), "/trends?forecast=on")
        self.assertEqual(trends.moved_to("/insights", {"tab": "details"}), "/trends?tab=values&forecast=on")
        self.assertEqual(trends.moved_to("/insights", {"tab": "category"}), "/trends?tab=category")
        self.assertEqual(trends.moved_to("/compare", {"tab": "graphs"}), "/trends?tab=chart")
        self.assertEqual(trends.moved_to("/compare", {"tab": "<script>", "pick": "a b&c=d"}), "/trends?pick=a+b%26c%3Dd")  # untrusted

    def test_removed_pages_land_on_their_new_homes(self):
        from dashboard.pages import dashboard, report_library
        self.assertEqual(trends.moved_to("/tables", {"pick": "FY2024:2.3"}), "/trends?tab=printed&table=FY2024%3A2.3")
        self.assertEqual(trends.moved_to("/tables", {}), "/trends?tab=printed")
        self.assertEqual(dashboard.moved_to("/topics", {"tab": "packages"}), "/dashboard?tab=topics")
        self.assertEqual(report_library.moved_to("/overview", {"tab": "pdfs"}), "/library?tab=annual")


class TrendsPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.client = signed_in_client(cls.app, "analyst")
        cls.deps = signed_in_client(cls.app, "root").get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def fire(self, output, values, changed=""):
        resp = _fire(self.client, self.deps, output, {("filter-state", "data"): {}, ("refresh-token", "data"): 0, **values}, changed)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        return resp.get_json()["response"]

    def chart(self, **choices):
        values = {("trends-table", "data"): TABLE, ("trends-measure", "data"): "Value", ("trends-rows", "data"): ["Periodicals"],
                  ("trends-editions", "value"): [], ("trends-forecast", "value"): [], ("trends-chart-type", "value"): "line"}
        values.update({("trends-" + k.replace("_", "-"), "data" if k in ("table", "measure", "rows", "formula") else "value"): v
                       for k, v in choices.items()})
        return self.fire("trends-values.data", values)

    def graphs(self, order=None, clicked=None, **choices):
        """The Over time graphs (the gallery) for these choices; `clicked` presses a card."""
        values = {("trends-table", "data"): TABLE, ("trends-measure", "data"): "Value", ("trends-rows", "data"): ["Periodicals"],
                  ("trends-editions", "value"): [], ("trends-forecast", "value"): [], ("trends-chart-type", "value"): "line",
                  ("trends-tg-order", "data"): order}
        values.update({("trends-" + k.replace("_", "-"), "data" if k in ("table", "measure", "rows", "formula") else "value"): v
                       for k, v in choices.items()})
        if clicked is not None:
            values[(f"trends-tg-card-{clicked}", "n_clicks")] = 1
        return self.fire("trends-tg-hero.figure", values, f"trends-tg-card-{clicked}.n_clicks" if clicked is not None else "")

    def test_old_pages_redirect_here_after_sign_in(self):
        with self.client.get("/insights?tab=category") as resp:
            self.assertEqual((resp.status_code, resp.headers["Location"]), (302, "/trends?tab=category"))
        with self.client.get("/compare?tab=graphs&show=lines") as resp:
            self.assertEqual(resp.headers["Location"], "/trends?tab=chart&show=lines")  # the graphs are on Over time now
        with self.app.server.test_client().get("/compare") as resp:  # signed out: sign in first
            self.assertTrue(resp.headers["Location"].startswith("/login?next="))

    def test_one_table_list_covers_both_old_pages(self):
        tables = self.app.repo.get_trend_tables()
        self.assertIn(TABLE, tables["title_key"].to_list())
        self.assertTrue(((tables["reports"] >= 2) | (tables["max_years"] >= 4)).all())
        row = tables.filter(tables["title_key"] == TABLE).row(0, named=True)
        badges = trends._table_badges(row)
        self.assertIn("reports", badges[0])
        self.assertIn(badges[1], ("Can be forecast", "Under 4 years: no forecast"))

    def test_forecast_is_off_until_ticked(self):
        off = self.chart()
        self.assertEqual(off["trends-forecast-table"]["data"], [])
        self.assertIsNone(off["trends-explain"]["children"])
        on = self.chart(forecast=["on"], formula="linear", horizon=3)
        self.assertEqual([r["year"] for r in on["trends-forecast-table"]["data"]], [2025, 2026, 2027])
        self.assertTrue(on["trends-scores-table"]["data"])
        self.assertIn("forecast", json.dumps(on["trends-method"]["children"]).lower())
        shown = self.fire("trends-forecast-controls.hidden", {("trends-forecast", "value"): ["on"]})
        self.assertEqual((shown["trends-forecast-controls"]["hidden"], shown["trends-forecast-details"]["hidden"]), (False, False))
        hidden = self.fire("trends-forecast-controls.hidden", {("trends-forecast", "value"): []})
        self.assertTrue(hidden["trends-forecast-controls"]["hidden"])

    def test_every_printing_works_with_and_without_a_forecast(self):
        every = self.chart(editions=["on"])
        newest = self.chart()
        self.assertGreater(len(every["trends-values"]["data"]), len(newest["trends-values"]["data"]))  # earlier printings too
        with_forecast = self.graphs(editions=["on"], forecast=["on"])
        names = [t.get("name") or "" for t in with_forecast["trends-tg-hero"]["figure"]["data"]]
        self.assertTrue(any(n.endswith("earlier printings") for n in names))  # hollow dots for the passed-over printings

    def open_row(self, active_cell, rows):
        """Fire the tracker's row click (its outputs include the Over time tab button, which has a pattern id)."""
        dep = next(d for d in self.deps if "trends-forecast.value" in d["output"])
        parse = lambda id_: json.loads(id_) if id_.startswith("{") else id_  # noqa: E731
        values = {"trends-cat-tracker.active_cell": active_cell, "trends-cat-tracker.data": rows}
        prop = lambda i: {"id": parse(i["id"]), "property": i["property"], "value": values.get(f"{i['id']}.{i['property']}")}  # noqa: E731
        outputs = [{"id": parse(p.rsplit(".", 1)[0]), "property": p.rsplit(".", 1)[1]} for p in dep["output"][2:-2].split("...")]
        payload = {"output": dep["output"], "outputs": outputs, "inputs": [prop(i) for i in dep["inputs"]],
                   "state": [prop(i) for i in dep["state"]], "changedPropIds": ["trends-cat-tracker.active_cell"]}
        return self.client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")

    def test_a_tracker_row_opens_on_over_time_with_forecast_on(self):
        rows = [{"row": "Periodicals", "_key": "Periodicals"}]
        out = self.open_row({"row": 0, "column": 0}, rows).get_json()["response"]
        self.assertEqual(out["trends-rows"]["data"], ["Periodicals"])
        self.assertEqual(out["trends-forecast"]["value"], ["on"])
        self.assertEqual(self.open_row({"row": 9}, rows).status_code, 204)  # a row that isn't there changes nothing

    def test_your_rows_lead_the_graphs_and_swap_like_any_card(self):
        first = self.graphs()
        order = first["trends-tg-order"]["data"]
        self.assertEqual(order[0], "lead")                                   # the picked rows' chart is the big graph
        self.assertIn("Periodicals", first["trends-tg-title"]["children"])
        self.assertFalse(first["trends-tg-lead-actions"]["hidden"])          # the chart-type switch applies to it
        self.assertFalse(first["trends-tg-card-0"]["hidden"])                # the table's other graphs are cards below
        swapped = self.graphs(order=order, clicked=0)
        self.assertEqual(swapped["trends-tg-order"]["data"][:2], [order[1], "lead"])  # a card up top; your rows drop into its place
        self.assertTrue(swapped["trends-tg-lead-actions"]["hidden"])
        self.assertIn("Your rows", json.dumps(swapped["trends-tg-card-0"]["children"]))
        again = self.graphs(order=swapped["trends-tg-order"]["data"], rows=["Periodicals", "Marketing Mail"])
        self.assertEqual(again["trends-tg-order"]["data"][0], "lead")       # changing a choice brings your rows back up top

    def printed(self, followed, current, seen, opened=None, changed="trends-table.data"):
        """Fire the As printed picker as if `changed` triggered it; returns (the table it shows, what it remembers following)."""
        out = self.fire("tables-table-catalog.data", {("trends-table", "data"): followed, ("tables-table", "data"): current,
                                                      ("tables-followed", "data"): seen, ("tables-open", "data"): opened}, changed)
        return out.get("tables-table", {}).get("data"), out.get("tables-followed", {}).get("data")

    def test_as_printed_follows_the_table_picked_on_over_time(self):
        repo = self.app.repo
        newest = repo.get_newest_printing(TABLE)
        self.assertEqual(repo.get_table(newest)["title_key"], TABLE)
        ids = repo.get_all_tables()["table_id"].to_list()
        other = next(t for t in ids if repo.get_table(t)["title_key"] != TABLE)
        older = [t for t in ids if t != newest and repo.get_table(t)["title_key"] == TABLE]
        self.assertTrue(older, "the mock data prints this title in more than one report")
        # the reported bug: Over time on one table, As printed still on another
        self.assertEqual(self.printed(TABLE, other, {"key": "some other title"}), (newest, {"key": TABLE}))
        self.assertEqual(self.printed(TABLE, other, None)[0], newest)                                   # the first look follows too
        self.assertEqual(self.printed(TABLE, other, {"key": TABLE}, changed="refresh-token.data")[0], other)  # a refresh keeps a pick made here
        self.assertEqual(self.printed(TABLE, older[0], {"key": "some other title"})[0], older[0])     # an older printing of it stays
        self.assertEqual(self.printed(TABLE, other, None, opened=other)[0], other)                      # ?table= wins on the first look
        self.assertEqual(self.printed(TABLE, other, {"key": TABLE}, opened=newest)[0], other)           # ...and only then
        shown, seen = self.printed(["<x>"], {"a": 1}, "junk")                                         # untrusted values
        self.assertIsNotNone(repo.get_table(shown))
        self.assertEqual(seen, {"key": None})

    def test_a_table_named_for_as_printed_opens_its_title_on_over_time(self):
        from models.forecast import MIN_POINTS
        newest = self.app.repo.get_newest_printing(TABLE)
        other = next(k for k in self.app.repo.get_trend_tables(min_years=MIN_POINTS)["title_key"].to_list() if k != TABLE)
        dep = next(d for d in self.deps if "trends-table-catalog.data" in d["output"])
        values = {("filter-state", "data"): {}, ("refresh-token", "data"): 0, ("trends-table", "data"): other, ("tables-open", "data"): newest}
        prop = lambda i: {"id": i["id"], "property": i["property"], "value": values.get((i["id"], i["property"]))}  # noqa: E731
        outputs = [{"id": p.rsplit(".", 1)[0], "property": p.rsplit(".", 1)[1]} for p in dep["output"].strip(".").split("...")]
        payload = {"output": dep["output"], "outputs": outputs, "inputs": [prop(i) for i in dep["inputs"]],
                   "state": [prop(i) for i in dep["state"]], "changedPropIds": []}                    # first load
        out = self.client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json").get_json()
        self.assertEqual(out["response"]["trends-table"]["data"], TABLE)

    def test_the_address_wins_even_when_the_shells_refresh_arrives_first(self):
        """On a full page load the shell's refresh can be the picker's first trigger: ?pick= must still open, and only once."""
        from models.forecast import MIN_POINTS
        other = next(k for k in self.app.repo.get_trend_tables(min_years=MIN_POINTS)["title_key"].to_list() if k != TABLE)
        values = {("trends-table", "data"): other, ("trends-open", "data"): {"pick": TABLE, "measure": "", "row": ""}}
        out = self.fire("trends-table-catalog.data", values, changed="refresh-token.data")
        self.assertEqual((out["trends-table"]["data"], out["trends-opened"]["data"]), (TABLE, True))
        out = self.fire("trends-table-catalog.data", {**values, ("trends-opened", "data"): True}, changed="refresh-token.data")
        self.assertEqual(out["trends-table"]["data"], other)                          # later refreshes keep the person's own pick

    def test_viewers_cant_use_it(self):
        resp = _fire(signed_in_client(self.app, "viewer"), self.deps, "trends-values.data",
                     {("trends-table", "data"): TABLE, ("trends-measure", "data"): "Value", ("trends-rows", "data"): ["Periodicals"]})
        self.assertEqual(resp.status_code, 204)

    def test_the_assistant_opens_it_with_forecast_on(self):
        user = account(self.app, "analyst")
        ctx = tools.Context(user=user, repo=self.app.repo, data=self.app.data,
                            folder=tools.chat_folder(self.app.server.extensions["cx_uploads"], user, "e5" * 16), intent=guard.Intent("open it"))
        tool = next(t for t in tools.build_tools(ctx) if t.name == "open_view")
        href = tool.run({"page": "trends", "table": TABLE, "forecast": True}).links[0]["href"]
        self.assertTrue(href.startswith("/trends?"))
        self.assertIn("forecast=on", href)
        self.assertIn("pick=total+mail+volume+to", href)


if __name__ == "__main__":
    unittest.main()
