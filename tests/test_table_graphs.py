"""The Graphs tab: reading a table as rows × measures × years, choosing its graphs, drawing them, and the tab's callback."""
from __future__ import annotations

import json
import unittest

import polars as pl

from models import table_charts as tc
from models import table_shape as ts
from support import MOCK, signed_in_client
from test_auth import _fire


def cell(row_idx, col_idx, label, value, *, group=None, cgroup=None, clabel="", year=None, report="FY2015", fy=2015, table=None, unit=None):
    """One extracted cell, as `AnalyticsRepository.get_chart_cells` returns it."""
    return {"report_id": report, "fiscal_year": fy, "table_id": table or f"{report}:A2-8", "row_idx": row_idx, "col_idx": col_idx,
            "row_group": group, "row_label": label, "column_group": cgroup, "column_label": clabel, "period_year": year, "value": value,
            "unit": unit}


def frame(cells):
    return pl.DataFrame(cells, schema=ts.CELL_SCHEMA)


def a2_8(report="FY2015", fy=2015):
    """A small copy of Table A2-8: years left in the header text, a group heading read as a header, totals in odd groups."""
    headers = [("Percent of Non-Household Mail Received by Households | 1987 Financial:", 1),
               ("Percent of Non-Household Mail Received by Households | 2014 Financial:", 2),
               ("Percent of Non-Household Mail Received by Households | 2015 Financial:", 3),
               ("Pieces Per Household Per Week | 1987 Financial:", 4), ("Pieces Per Household Per Week | 2014 Financial:", 5),
               ("Pieces Per Household Per Week | 2015 Financial:", 6)]
    rows = [(3, "Industry", "Credit Card", None), (4, "Industry", "Bank", None), (5, "Other financial", "Total Financial", None),
            (7, "Merchants:", "Supermarkets", "Merchants:"), (8, "Merchants:", "Department Store", "Merchants:"),
            (9, "Merchants:", "Mail Order", "Merchants:"), (10, "Other Merchants", "Total Merchants", "Merchants:")]
    out = []
    for r, group, label, heading in rows:
        for text, c in headers:
            value = float(r * 10 + c)
            if heading:  # the extraction read the "Merchants:" heading row as a new header for everything under it
                out.append(cell(r, c, label, value, group=group, cgroup=heading, clabel=heading, report=report, fy=fy))
            else:
                out.append(cell(r, c, label, value, group=group, cgroup=text, clabel=text, report=report, fy=fy))
    return out


class SplitColumnTest(unittest.TestCase):
    def test_reads_the_year_out_of_the_header(self):
        self.assertEqual(ts.split_column("Pieces | 1987 Financial:", "Pieces Per Household Per Week | 1987 Financial:", None),
                         ("Pieces Per Household Per Week", 1987))
        self.assertEqual(ts.split_column(None, "2011 Correspondence", None), ("Correspondence", 2011))
        self.assertEqual(ts.split_column(None, "1987", None), ("Value", 1987))

    def test_a_printed_year_wins_and_ambiguous_years_stay_in_the_name(self):
        self.assertEqual(ts.split_column("Flyers", "Flyers | 2001", 2001), ("Flyers", 2001))
        self.assertEqual(ts.split_column(None, "2015", 2015), ("Value", 2015))
        self.assertEqual(ts.split_column("Share of 2010 Total", "Share of 2010 Total Share of", None), ("Share of 2010 Total", None))
        self.assertEqual(ts.split_column("Change, 2008-2010", "Change, 2008-2010 Change,", None), ("Change, 2008-2010", None))
        self.assertEqual(ts.split_column(None, "column 9", None), ("Column 9", None))


class ShapeTest(unittest.TestCase):
    def test_a2_8_reads_as_two_measures_three_years_and_its_groups(self):
        shape = ts.from_cells(frame(a2_8()), units="Diary Data")
        self.assertEqual(shape.measures, ["Percent of Non-Household Mail Received by Households", "Pieces Per Household Per Week"])
        self.assertEqual(shape.years(shape.measures[0]), [1987, 2014, 2015])
        # Cells under the "Merchants:" heading got their real columns back, so every row has all six values.
        self.assertEqual(shape.data.group_by("row").len()["len"].unique().to_list(), [6])
        self.assertEqual(shape.group_order, ["Industry", "Merchants"])  # totals filed under "Other ..." joined the group above
        self.assertEqual(shape.groups["total merchants"], "Merchants")
        self.assertEqual([shape.names[r] for r in shape.chart_rows(shape.measures[0])],
                         ["Credit Card", "Bank", "Supermarkets", "Department Store", "Mail Order"])
        self.assertEqual(shape.unit(shape.measures[0]), "%")
        self.assertEqual(shape.unit(shape.measures[1]), "")

    def test_across_reports_the_newest_printing_wins_and_spellings_merge(self):
        older = [dict(c, column_group=c["column_group"].replace("Per Household Per Week", "Per Household | Per Week"),
                      column_label=c["column_label"].replace("Per Household Per Week", "Per Household | Per Week"), value=c["value"] + 0.5)
                 for c in a2_8("FY2014", 2014)]
        shape = ts.from_cells(frame(a2_8() + older))
        self.assertEqual(len(shape.measures), 2)  # "Pieces Per Household | Per Week" is the same measure
        self.assertEqual(shape.reports, ["FY2015", "FY2014"])
        newest = shape.frame(shape.measures[1], ["bank"]).filter(pl.col("year") == 2014)
        self.assertEqual(newest["report_id"].to_list(), ["FY2015"])
        every = shape.frame(shape.measures[1], ["bank"], newest=False).filter(pl.col("year") == 2014)
        self.assertEqual(sorted(every["report_id"].to_list()), ["FY2014", "FY2015"])

    def test_a_row_filed_under_another_group_in_an_older_report_is_still_one_row(self):
        older = [dict(c, row_group="Financial" if c["row_group"] == "Industry" else c["row_group"], row_label=c["row_label"] + ":")
                 for c in a2_8("FY2014", 2014)]
        shape = ts.from_cells(frame(a2_8() + older))
        self.assertEqual(len(shape.rows), 7)
        repeated = [cell(1, 1, "Other", 1.0, group="Ads", clabel="2015", year=2015), cell(2, 1, "Other", 2.0, group="Bills", clabel="2015", year=2015)]
        self.assertEqual(len(ts.from_cells(frame(repeated)).rows), 2)  # the same label twice in one printing keeps its groups apart

    def test_percent_from_the_units_line_and_shares_of_a_whole(self):
        cells = [cell(1, c, label, v, cgroup=m, clabel=f"{m} | 2015", year=2015, table="FY2015:A3-71")
                 for label, values in (("Medical", (60.0, 40.0)), ("Church", (75.0, 25.0)))
                 for c, (m, v) in enumerate(zip(("Letter", "Postcard"), values), start=1)]
        shape = ts.from_cells(frame(cells), units="Percentage of Pieces")
        self.assertEqual(shape.unit("Letter"), "%")
        self.assertTrue(shape.measures_add_to_100(["Letter", "Postcard"]))
        self.assertFalse(shape.adds_to_100("Letter", shape.chart_rows("Letter")))  # 60 + 75 is not a whole


class RecommendTest(unittest.TestCase):
    def test_one_reports_table_gets_bars_groups_change_and_every_column(self):
        shape = ts.from_cells(frame(a2_8()))
        keys = [c.key for c in tc.recommend(shape, "table").charts]
        first = shape.measures[0]
        self.assertEqual(keys[0], f"bars:{first}")  # percent and pieces aren't comparable, so no side-by-side columns graph
        self.assertIn(f"bars:{shape.measures[1]}", keys)
        self.assertIn(f"bars:{first}:Industry", keys)
        self.assertIn(f"bars:{first}:Merchants", keys)
        self.assertIn(f"change:{first}", keys)
        self.assertLessEqual(len(keys), tc.MAX_CHARTS)

    def test_across_reports_lines_lead(self):
        cells = [cell(1, 1, label, float(i + y - 2000), clabel=str(y), year=y, report=f"FY{y}", fy=y, table=f"FY{y}:1.1")
                 for y in range(2010, 2016) for i, label in enumerate(("Bills", "Ads", "Letters"))]
        plan = tc.recommend(ts.from_cells(frame(cells)), "years")
        self.assertEqual(plan.charts[0].key, "lines:Value")
        self.assertIn("change:Value", [c.key for c in plan.charts])

    def test_forecasts_skip_rows_that_stopped_being_printed(self):
        cells = [cell(1, 1, label, float(y), clabel=str(y), year=y, report=f"FY{y}", fy=y, table=f"FY{y}:1.1")
                 for label, years in (("Bills", range(2010, 2025)), ("Telegrams", range(2000, 2008))) for y in years]
        shape = ts.from_cells(frame(cells))
        self.assertEqual(tc.forecastable_rows(shape, "Value"), ["bills"])

    def test_forecasts_skip_columns_without_enough_history(self):
        long = [cell(1, 1, "Bills", float(y), cgroup="Volume", clabel=f"Volume | {y}", year=y, report=f"FY{y}", fy=y, table=f"FY{y}:1.1")
                for y in range(2010, 2016)]
        short = [cell(1, 2, "Bills", 5.0, cgroup="Share", clabel="Share | 2015", year=2015, report="FY2015", fy=2015, table="FY2015:1.1")]
        plan = tc.recommend(ts.from_cells(frame(long + short)), "forecast")
        self.assertEqual([c.key for c in plan.charts], ["forecast:Volume"])
        self.assertTrue(any("Share" in n for n in plan.notes))


class FigureTest(unittest.TestCase):
    def test_every_kind_draws_big_and_small(self):
        from dashboard import table_graphs as tg

        shape = ts.from_cells(frame(a2_8()))
        m = shape.measures[0]
        for kind in ("bars", "lines", "measures", "split", "shares", "change", "heatmap", "forecast"):
            with self.subTest(kind=kind):
                chart = tc.Chart(kind, kind, kind, "", measure=m)
                big, height = tg.figure(shape, chart, start_year=2016)
                small, small_height = tg.figure(shape, chart, mini=True, start_year=2016)
                self.assertGreaterEqual(height, 300)
                self.assertEqual(small_height, tg.MINI_HEIGHT)
                self.assertFalse(small.layout.showlegend)

    def test_long_tables_get_taller_bars(self):
        from dashboard import table_graphs as tg

        cells = [cell(r, 1, f"Row {r}", float(r), clabel="2015", year=2015) for r in range(40)]
        shape = ts.from_cells(frame(cells))
        _, height = tg.figure(shape, tc.Chart("b", "bars", "", "", measure="Value"))
        self.assertGreater(height, 700)


class CardKeyTest(unittest.TestCase):
    """The key under each card's preview (table_graphs.key), styled like the Topics cards' and read from the preview's traces."""

    @staticmethod
    def labels(fig):
        from dashboard import table_graphs as tg
        found = tg.key(fig)
        if found is None:
            return None
        items = found.children if isinstance(found.children, list) else [found.children]
        texts = [c.children[-1] if isinstance(c.children, list) else c.children for c in items]
        return texts[0] if len(texts) == 1 and not isinstance(found.children, list) else texts

    def test_one_entry_per_series_then_more(self):
        import plotly.graph_objects as go
        fig = go.Figure([go.Scatter(name=n, mode="lines", line=dict(color=c)) for n, c in
                         (("Bank", "#123456"), ("Online", "#654321"), ("Mail", "#111111"), ("Phone", "#222222"))])
        fig.add_trace(go.Scatter(name="Other rows (6)", legendgroup="other", mode="lines", line=dict(color="#cccccc")))
        self.assertEqual(self.labels(fig), ["Bank", "Online", "Mail", "+7 more"])  # 3 names, then the 4th and the 6 grey rows
        from dashboard import table_graphs as tg
        swatch = tg.key(fig).children[0].children[0]
        self.assertEqual(swatch.style, {"background": "#123456"})  # the colour the preview draws

    def test_a_rows_forecast_and_range_are_one_entry_and_dashes_are_named(self):
        import plotly.graph_objects as go
        fig = go.Figure([go.Scatter(name="Bank", legendgroup="bank", mode="lines", line=dict(color="#123456")),
                         go.Scatter(name="Bank range", legendgroup="bank", fill="toself", showlegend=False),
                         go.Scatter(name="Bank (forecast)", legendgroup="bank", showlegend=False, mode="lines", line=dict(color="#123456", dash="dash"))])
        self.assertEqual(self.labels(fig), ["Bank", "dashed = forecast"])

    def test_open_markers_get_a_hollow_swatch_and_heat_maps_a_note(self):
        import plotly.graph_objects as go
        from dashboard import table_graphs as tg
        from dashboard.theme import SURFACE
        change = go.Figure([go.Scatter(name="2019", mode="markers", marker=dict(color=SURFACE, line=dict(color="#123456"))),
                            go.Scatter(name="2024", mode="markers", marker=dict(color="#123456"))])
        first = tg.key(change).children[0].children[0]
        second = tg.key(change).children[1].children[0]
        self.assertEqual((first.className, first.style), ("tg-swatch-ring", {"borderColor": "#123456"}))
        self.assertEqual((second.className, second.style), ("tg-swatch-dot", {"background": "#123456"}))
        self.assertEqual(self.labels(go.Figure(go.Heatmap(z=[[1, 2]]))), "Darker = larger within its column")

    def test_every_card_kind_on_the_mock_tables_has_a_key(self):
        from dashboard import table_graphs as tg
        from dashboard.factory import create_app
        app = create_app(MOCK)
        try:
            for title_key in app.repo.get_trend_tables()["title_key"].to_list():
                shape = ts.from_cells(app.repo.get_chart_cells(title_key=title_key))
                for mode in ("years", "forecast"):
                    for chart in tc.recommend(shape, mode).charts:
                        with self.subTest(table=title_key, kind=chart.kind):
                            self.assertIsNotNone(tg.key(tg.figure(shape, chart, mini=True, start_year=2025)[0]))
        finally:
            app.db.close()


class GraphsTabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app

        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.clients = {role: signed_in_client(cls.app, role) for role in ("viewer", "analyst")}
        cls.deps = signed_in_client(cls.app, "root").get("/_dash-dependencies").get_json()
        cls.key = cls.app.server.extensions["cx_repo"].get_trend_tables()["title_key"][0]

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def fire(self, role, order=None, clicked=None):
        values = {("trends-table", "data"): self.key, ("trends-editions", "value"): ["on"], ("trends-forecast", "value"): [],
                  ("filter-state", "data"): {}, ("refresh-token", "data"): 0, ("trends-tg-order", "data"): order}
        if clicked is not None:
            values[(f"trends-tg-card-{clicked}", "n_clicks")] = 1
        return _fire(self.clients[role], self.deps, "trends-tg-hero.figure", values,
                     changed=f"trends-tg-card-{clicked}.n_clicks" if clicked is not None else "")

    def test_viewers_cant_draw_the_graphs(self):
        self.assertEqual(self.fire("viewer").status_code, 204)  # Trends is an analyst page; its Graphs callback is gated with it

    def test_draws_the_table_and_a_card_click_swaps_it_with_the_big_graph(self):
        first = self.fire("analyst").get_json()["response"]
        order = first["trends-tg-order"]["data"]
        self.assertGreaterEqual(len(order), 2)
        self.assertTrue(first["trends-tg-hero"]["figure"]["data"])
        self.assertFalse(first["trends-tg-card-0"]["hidden"])
        self.assertIn("Source:", json.dumps(first["trends-tg-source"]["children"]))
        self.assertIn("topic-keys", json.dumps(first["trends-tg-card-0"]["children"]))  # each card has its key, as on Topics
        swapped = self.fire("analyst", order=order, clicked=0).get_json()["response"]["trends-tg-order"]["data"]
        self.assertEqual(swapped[:2], [order[1], order[0]])

    def test_a_tampered_order_is_ignored(self):
        order = self.fire("analyst", order=["not-a-graph", 7], clicked=0).get_json()["response"]["trends-tg-order"]["data"]
        self.assertNotIn("not-a-graph", order)


if __name__ == "__main__":
    unittest.main()
