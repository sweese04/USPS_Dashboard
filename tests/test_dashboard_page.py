"""The Dashboard (dashboard/pages/dashboard.py), the home page: its cards (dashboard/dashboard_cards.py), each person's layout
(models/dashboard_layout.py) and the numbers behind it (models/dashboard_metrics.py)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from dashboard import dashboard_cards as cv
from dashboard.pages import dashboard as page
from models import dashboard_layout as dl
from models import dashboard_metrics as dm
from models import indicators as ind
from support import MOCK, account, signed_in_client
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


MAIL_LINES = {"First-Class Mail": FCM, "Marketing Mail (commercial)": ([2005, 2010, 2020, 2022, 2023], [70.1, 60.0, 43.6, 46.8, 41.1]),
              "Marketing Mail (nonprofit)": ([2005, 2010, 2020, 2022, 2023], [13.4, 12.0, 11.2, 11.8, 10.8]),
              "Periodicals": ([2005, 2010, 2020, 2022, 2023], [6.0, 5.0, 3.9, 3.3, 3.4]), "Packages": PACKAGES}
BILLS = {"Mail": ([2000, 2010, 2014, 2023], [81.0, 40.0, 30.0, 15.0]), "Electronic": ([2000, 2010, 2014, 2023, 2025], [2.0, 28.0, 33.0, 47.0, 77.0]),
         "In person or by phone": ([2000, 2010, 2014, 2023], [9.0, 4.0, 4.0, 5.0])}


def _view(gid: str, lines: dict, *, percent: bool = False, unit: str = "Pieces per household per year", linked: bool = False):
    graph = SimpleNamespace(id=gid, title=gid.replace("-", " ").title(), unit=unit, percent=percent, topic="Mail volume")
    return SimpleNamespace(indicator=graph, lines=lambda: lines, sources=[], linked=linked)


def _board(year: int = 2023, **kw) -> cv.Board:
    views = {"mail-received": _view("mail-received", MAIL_LINES, linked=True),
             "packages-received": _view("packages-received", {"Packages": PACKAGES}, unit="Packages per household per year"),
             "bills-paid-by-method": _view("bills-paid-by-method", BILLS, percent=True, unit="Percent of bill payments"),
             "internet-access": _view("internet-access", {"With internet access": ([2000, 2023], [48.0, 97.0])}, percent=True,
                                      unit="Percent of households")}
    return cv.Board(views, year, every=views, **kw)


def _cards() -> list[dict]:
    graphs = {gid: list(v.lines()) for gid, v in _board().views.items()} | {"periodicals-received": ["Periodicals"]}
    return dl.validate(dl.DEFAULT, graphs, {"bills-paid-by-method": True, "internet-access": True})


def _html(component) -> str:
    from plotly.utils import PlotlyJSONEncoder
    return json.dumps(component, cls=PlotlyJSONEncoder)


class CardsTest(unittest.TestCase):
    def test_tiles_say_their_year_and_change_and_open_their_graph(self):
        b = _board()
        tiles = _html([cv.render(c, b) for c in _cards() if c["kind"] == "tile"])
        for text in ("All mail received", "93.9", "per household in 2023", "First-Class Mail", "32.2", "Bills paid electronically", "47%",
                     "of bill payments", "vs 2022", "since 2005", "/topics/mail-received"):
            self.assertIn(text, tiles)
        self.assertIn("stat-ring", tiles)  # a share out of 100 gets its ring

    def test_small_graphs_look_like_the_topics_cards(self):
        card = next(c for c in _cards() if c["kind"] == "chart" and c["style"] == "small")
        out = _html(cv.render(card, _board()))
        for text in ("topic-card", "topic-spark", "topic-value", "topic-keys", "/topics/"):
            self.assertIn(text, out)

    def test_every_chart_style_draws(self):
        lines = MAIL_LINES
        stacked = cv.figure("stacked", lines, 2023, "Packages", unit="Pieces", percent=False, height=250)
        self.assertEqual(len(stacked.data), 5)
        self.assertEqual(list(stacked.data[0].x), [2005, 2010, 2020, 2022, 2023])  # only years every class was printed
        faded = next(t for t in stacked.data if t.name == "First-Class Mail")
        self.assertLess(faded.marker.opacity[-1], 0.5)  # a picked class keeps its colour; the others fade
        share = cv.figure("share", lines, 2023, None, unit="Pieces", percent=False, height=250)
        self.assertAlmostEqual(sum(t.y[-1] for t in share.data), 100.0)
        self.assertEqual(cv.figure("index", {"First-Class Mail": FCM, "Packages": PACKAGES}, 2023, None, unit="", percent=False,
                                   height=250).data[0].y[0], 100.0)
        mix = cv.figure("mix", lines, 2023, None, unit="Pieces", percent=False, height=250)
        self.assertEqual(list(mix.data[0].y)[-1], "Marketing Mail (commercial)")  # ranked: the largest last (on top)
        for style in ("line", "area", "grouped"):
            self.assertEqual(len(cv.figure(style, lines, 2023, None, unit="Pieces", percent=False, height=250).data), 5, style)
        self.assertEqual(cv.mix_total(lines, 2025, "Pieces per household per year"), "Total: 94 pieces per household per year in 2023.")

    def test_what_changed_and_the_lists_draw_from_the_layout(self):
        b = _board()
        b.cards = _cards()
        found = cv.change_items(b.cards, b)
        self.assertTrue(any("overtook paying by mail in 2014" in i.text for i in found))
        movers = _html(cv.render(dl.validate([{"kind": "movers"}], {})[0], b))
        self.assertIn("Rising", movers)
        self.assertIn(cv.RISE, movers)  # the diverging pair, not the status colours
        self.assertNotIn("#0ca30c", movers)
        waiting = _html(cv.render(dl.validate([{"kind": "insights"}], {})[0], b))
        self.assertIn("being worked out", waiting)  # no scan yet: it says so

    def test_years_offer_every_year_a_card_has(self):
        b, cards = _board(), _cards()
        self.assertEqual(page.years_of(cards, b)[-1], 2025)  # only one series reaches 2025, and that's enough to offer it
        b.year = 2025
        tiles = _html([cv.render(c, b) for c in cards if c["kind"] == "tile"])
        self.assertIn("in 2023", tiles)  # a tile with nothing for 2025 says which year its number is from

    def test_the_warning_sits_at_the_bottom_and_links_to_how(self):
        note = _html(page.linked_note(_board()))
        self.assertIn("carried over from older tables", note)
        self.assertIn("tab=about", note)
        plain = _board()
        for view in plain.views.values():
            view.linked = False
        self.assertIsNone(page.linked_note(plain))
        tree = _html(page.layout())
        self.assertLess(tree.index("dash-grid"), tree.index("dash-linked"))  # below the cards

    def test_customising_shows_each_cards_buttons_and_stops_navigation(self):
        card = _cards()[0]
        editing = _html(cv.render(card, _board(editing=True, selected=card["id"])))
        for act in ("left", "right", "size", "edit", "remove"):
            self.assertIn(f'"act": "{act}"', editing)
        self.assertNotIn('"href"', editing)  # rearranging, not opening
        self.assertIn('"href"', _html(cv.render(card, _board())))


class LayoutTest(unittest.TestCase):
    GRAPHS = {"g": ["A", "B", "C"], "p": ["Share"]}

    def test_the_default_fits_the_built_in_graphs(self):
        graphs = {g.id: [line.name for line in g.shown_lines] for g in ind.INDICATORS}
        cards = dl.validate(dl.DEFAULT, graphs, {g.id: g.percent for g in ind.INDICATORS})
        self.assertEqual(len(cards), len(dl.DEFAULT))  # nothing in the default points at a graph or line that doesn't exist
        self.assertEqual([c["lines"] for c in cards[:1]], [dl.DEFAULT[0]["lines"]])

    def test_only_known_values_survive(self):
        raw = [{"kind": "tile", "graph": "g", "lines": ["B", "nope"], "size": "xl", "label": "x" * 200},
               {"kind": "chart", "graph": "g", "style": "pie", "size": "huge"}, {"kind": "chart", "graph": "gone"},
               {"kind": "<script>"}, "junk", {"kind": {"x": 1}}, {"kind": "chart", "graph": ["g"]}, {"kind": "chart", "graph": "p", "style": {}},
               {"kind": "insights", "size": "full"}]
        cards = dl.validate(raw, self.GRAPHS, {"p": True})
        self.assertEqual([c["kind"] for c in cards], ["tile", "chart", "chart", "insights"])
        self.assertEqual(cards[0]["lines"], ["B"])
        self.assertEqual(cards[0]["size"], "tile")  # a tile can't be extra large
        self.assertEqual(len(cards[0]["label"]), dl.LABEL_MAX)
        self.assertEqual((cards[1]["style"], cards[1]["size"], cards[1]["lines"]), ("line", "m", ["A", "B", "C"]))
        self.assertEqual(cards[2]["style"], "share")  # a percentage graph starts as shares
        self.assertEqual([c["id"] for c in cards], ["c1", "c2", "c3", "c4"])
        self.assertEqual(len(dl.validate([{"kind": "movers"}] * 99, {})), dl.MAX_CARDS)
        with self.assertRaises(dl.LayoutError):
            dl.validate({"kind": "tile"}, {})

    def test_moving_resizing_and_removing(self):
        cards = dl.validate([{"kind": "movers"}, {"kind": "changes"}, {"kind": "insights"}], {})
        self.assertEqual([c["kind"] for c in dl.move(cards, "c1", 1)], ["changes", "movers", "insights"])
        self.assertEqual([c["kind"] for c in dl.move(cards, "c1", -1)], ["movers", "changes", "insights"])  # already first
        self.assertEqual(dl.next_size(cards[1]), "xl")
        self.assertEqual([c["kind"] for c in dl.update(cards, "c2", remove=True)], ["movers", "insights"])
        with self.assertRaises(dl.LayoutError):
            dl.update(cards, "c9", size="s")

    def test_picker_values_are_checked(self):
        self.assertEqual(page.card_from_pick("tile|mail-received|Packages")["lines"], ["Packages"])
        self.assertEqual(page.card_from_pick("chart|mail-received")["kind"], "chart")
        self.assertEqual(page.card_from_pick("movers")["kind"], "movers")
        for junk in (None, "", 7, "drop|table", "movers|x", "x" * 400):
            self.assertIsNone(page.card_from_pick(junk))

    def test_each_account_keeps_its_own_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = dl.LayoutStore(Path(tmp) / "workspace.db")
            ann, bob = SimpleNamespace(id=1), SimpleNamespace(id=2)
            self.assertIsNone(store.get(ann))  # everyone starts on the default
            store.save(ann, [{"kind": "movers", "size": "m"}])
            self.assertEqual(store.get(ann)[0]["kind"], "movers")
            self.assertIsNone(store.get(bob))  # one account's layout never reaches another's
            store.reset(ann)
            self.assertIsNone(store.get(ann))
            store.save(bob, [])
            self.assertTrue(store.forget(2))  # deleting the account forgets it
            self.assertFalse(store.forget(2))


class SummaryTest(unittest.TestCase):
    def test_the_ai_reads_the_same_numbers_the_page_shows(self):
        from unittest import mock
        b = _board()
        with mock.patch.object(page, "cards_for", side_effect=lambda repo: _cards()), \
             mock.patch.object(page, "board_for", side_effect=lambda repo, cards, year=None, **kw: (setattr(b, "cards", cards), b)[1]):
            text = page.summary(repo=None)
        self.assertIn("- All mail received: 93.9 per household in 2023; −8.0% vs 2022", text)
        self.assertIn("What changed:", text)
        self.assertIn("overtook paying by mail in 2014", text)


def _fire_on(client, deps, input_id: str, values: dict):
    """Fire the (server) callback that `input_id` triggers, with `values` for its inputs and states (several callbacks share
    the Dashboard's outputs, so they're told apart by their input)."""
    dep = next(d for d in deps if not d.get("clientside_function") and any(i["id"] == input_id for i in d["inputs"]))
    prop = lambda i: {"id": i["id"], "property": i["property"], "value": values.get((i["id"], i["property"]))}  # noqa: E731
    outputs = [{"id": p.rsplit(".", 1)[0].split("@")[0], "property": p.rsplit(".", 1)[1].split("@")[0]} for p in dep["output"].strip(".").split("...")]
    payload = {"output": dep["output"], "outputs": outputs if dep["output"].startswith("..") else outputs[0],
               "inputs": [prop(i) for i in dep["inputs"]], "state": [prop(i) for i in dep["state"]],
               "changedPropIds": [f"{input_id}.{next(i['property'] for i in dep['inputs'] if i['id'] == input_id)}"]}
    return client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")


def _fire_buttons(client, deps, output_part: str, button: dict, state: dict):
    """Fire a callback whose input is a pattern-matching ALL list of buttons, as if `button` (an id) was clicked once."""
    dep = next(d for d in deps if output_part in d["output"] and not d.get("clientside_function"))
    outputs = [{"id": p.rsplit(".", 1)[0], "property": p.rsplit(".", 1)[1]} for p in dep["output"].strip(".").split("...")]
    payload = {"output": dep["output"], "outputs": outputs,
               "inputs": [[{"id": button, "property": "n_clicks", "value": 1}]],
               "state": [{"id": i["id"], "property": i["property"], "value": state.get((i["id"], i["property"]))} for i in dep["state"]],
               "changedPropIds": [json.dumps(button, separators=(",", ":"), sort_keys=True) + ".n_clicks"]}
    return client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")


class HomeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from dashboard.factory import create_app
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.viewer = signed_in_client(cls.app, "viewer")
        cls.analyst = signed_in_client(cls.app, "analyst")
        cls.deps = cls.viewer.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def setUp(self):
        for role in ("viewer", "analyst"):
            self.app.layouts.reset(account(self.app, role))

    def test_viewers_land_here_and_it_draws_even_without_data(self):
        with self.viewer.get("/") as resp:
            self.assertEqual(resp.headers["Location"], "/dashboard")
        resp = _fire(self.viewer, self.deps, "dash-grid.children", {("dash-year", "value"): None, ("dash-focus", "data"): None,
                                                                    ("dash-rev", "data"): 0, ("dash-editing", "data"): False,
                                                                    ("filter-state", "data"): {}, ("refresh-token", "data"): 0})
        self.assertEqual(resp.status_code, 200)  # viewers may use it; mock data has no Topics values, so it says so

    def test_a_person_customises_only_their_own_dashboard(self):
        viewer, analyst = account(self.app, "viewer"), account(self.app, "analyst")
        out = _fire_on(self.viewer, self.deps, page.ADD, {(page.ADD, "data"): "chart|mail-received", ("dash-rev", "data"): 0}).get_json()["response"]
        self.assertEqual(out["dash-rev"]["data"], 1)
        saved = self.app.layouts.get(viewer)
        self.assertEqual(len(saved), len(dl.DEFAULT) + 1)
        self.assertEqual(saved[-1]["graph"], "mail-received")
        self.assertEqual(out["dash-selected"]["data"], saved[-1]["id"])  # the new card is picked for editing
        self.assertIsNone(self.app.layouts.get(analyst))  # nobody else's Dashboard changed
        # Its buttons: take the first card off.
        out = _fire_buttons(self.viewer, self.deps, "dash-rev.data", {"type": cv.ACT, "card": "c1", "act": "remove"},
                            {("dash-rev", "data"): 1, ("dash-selected", "data"): None}).get_json()["response"]
        self.assertEqual(out["dash-rev"]["data"], 2)
        self.assertEqual(len(self.app.layouts.get(viewer)), len(dl.DEFAULT))
        # Junk from the browser changes nothing.
        resp = _fire_on(self.viewer, self.deps, page.ADD, {(page.ADD, "data"): "tile|no-such-graph|x", ("dash-rev", "data"): 2})
        self.assertEqual(len(self.app.layouts.get(viewer)), len(dl.DEFAULT))
        self.assertEqual(resp.status_code, 200)
        # Reset to the default forgets it.
        _fire_on(self.viewer, self.deps, "dash-reset", {("dash-reset", "n_clicks"): 1, ("dash-rev", "data"): 2})
        self.assertIsNone(self.app.layouts.get(viewer))

    def test_editing_a_cards_style_and_size(self):
        viewer = account(self.app, "viewer")
        state = {("dash-selected", "data"): "c9", ("dash-editing", "data"): True, ("dash-rev", "data"): 0}
        _fire_on(self.viewer, self.deps, "dash-style", {("dash-style", "value"): "line", **state})
        self.assertEqual(self.app.layouts.get(viewer)[8]["style"], "line")  # c9: the advertising small graph, now lines
        _fire_on(self.viewer, self.deps, "dash-size", {("dash-size", "value"): "full", **state})
        self.assertEqual(self.app.layouts.get(viewer)[8]["size"], "full")
        _fire_on(self.viewer, self.deps, "dash-size", {("dash-size", "value"): "enormous", **state})
        self.assertEqual(self.app.layouts.get(viewer)[8]["size"], "full")  # not one of the sizes: ignored

    def test_the_explain_pop_up_works_here(self):
        from ai import agent, providers
        from test_assistant import Scripted
        providers.use_provider(Scripted([{"tool": "reply", "reply": "It shows the headline numbers."}]))
        try:
            values = {("aio-request", "data"): {"text": "What does this page show?", "path": "/dashboard", "tab": "mine"}, ("ai-messages", "data"): [],
                      ("ai-chat", "data"): None, ("ai-run", "data"): None}
            resp = _fire(self.viewer, self.deps, "aio-input.value", values).get_json()["response"]
            run = agent.get(resp["ai-run"]["data"])
            self.assertIsNotNone(run)          # viewers land here, so their Explain pop-up must work here
            self.assertEqual(run.tools, {})    # explain mode: no tools, only the page's own numbers
            self.assertIn("Dashboard", run.context)
        finally:
            providers.use_provider(None)

    def test_picking_a_class_twice_shows_them_all_again(self):
        button = {"type": cv.GRAPH, "card": "c10", "style": "mix"}
        dep = next(d for d in self.deps if "dash-focus.data" == d["output"])
        click = {"points": [{"customdata": "Packages"}]}

        def fire(focus):
            """Click Packages in the mix with `focus` picked."""
            payload = {"output": dep["output"], "outputs": {"id": "dash-focus", "property": "data"},
                       "inputs": [[{"id": button, "property": "clickData", "value": click}]],
                       "state": [{"id": "dash-focus", "property": "data", "value": focus}],
                       "changedPropIds": [json.dumps(button, separators=(",", ":"), sort_keys=True) + ".clickData"]}
            return self.viewer.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json").get_json()

        self.assertEqual(fire(None)["response"]["dash-focus"]["data"], "Packages")
        self.assertIsNone(fire("Packages")["response"]["dash-focus"]["data"])


if __name__ == "__main__":
    unittest.main()
