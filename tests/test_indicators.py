"""Curated indicator tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import polars as pl

from dashboard.config import DB_PATH
from dashboard.pages import page_for
from models import indicators as ind
from models.repository import AnalyticsRepository


class DefinitionTest(unittest.TestCase):
    def test_ids_unique_and_topics_known(self):
        ids = [i.id for i in ind.INDICATORS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.topic in ind.TOPICS for i in ind.INDICATORS))
        self.assertTrue(all(any(i.topic == t for i in ind.INDICATORS) for t in ind.TOPICS), "a topic with no indicators")

    def test_every_built_in_graph_is_explained(self):
        for indicator in ind.INDICATORS:
            with self.subTest(indicator=indicator.id):
                about = ind.about(indicator)
                self.assertTrue(all(about.get(k, "").strip() for k in ("what", "why", "read")), "missing About this graph text")
                self.assertTrue(indicator.question.endswith("."), "the question should be a full sentence")
        self.assertEqual(set(ind.ABOUT), set(ind.BY_ID), "About text for a graph that doesn't exist")
        builder_made = ind.Indicator("my-graph", "Packages", "Mine", "Q.", "Units", ("t",), (ind.Line("A", ("A",)),), author="someone")
        self.assertEqual(ind.about(builder_made), {})

    def test_untouched_built_in_graphs_follow_the_code(self):
        """Version 1 stored the built-in graphs; until a request edits one, the code's wording is shown."""
        seed = ind.INDICATORS[0]
        stale = json.dumps({**seed.to_dict(), "question": "Old wording."})
        edited = json.dumps({**ind.INDICATORS[1].to_dict(), "question": "A reviewer's wording."})

        class FakeRepo:
            def get_indicator_definitions(self):
                return [(stale, ind.SEED_CHANGE), (edited, "c42")]

        published = ind.catalog(FakeRepo())
        self.assertEqual(published[0].question, seed.question)
        self.assertEqual(published[1].question, "A reviewer's wording.")

    def test_built_in_graphs_added_later_appear_and_removed_ones_stay_removed(self):
        first, removed = ind.INDICATORS[0], ind.INDICATORS[1]

        class FakeRepo:
            def get_indicator_definitions(self):
                return [(json.dumps(first.to_dict()), ind.SEED_CHANGE), (json.dumps(ind.tombstone(removed.id)), "c7")]

        ids = [i.id for i in ind.catalog(FakeRepo())]
        self.assertNotIn(removed.id, ids)
        self.assertEqual(set(ids), set(ind.BY_ID) - {removed.id})
        topics = [ind.BY_ID[i].topic for i in ids]
        self.assertEqual(topics, sorted(topics, key=list(ind.TOPICS).index), "each added graph sits with its own topic")

    def test_every_topic_has_three_graphs(self):
        for topic in ind.TOPICS:
            self.assertEqual(sum(i.topic == topic for i in ind.INDICATORS), 3, topic)

    def test_aliases(self):
        self.assertEqual(ind.aliases("Mail", ("Method › ", "")), ("Method › Mail", "Mail"))
        self.assertEqual(ind.aliases("None", ("",), ("", " N/A")), ("None", "None N/A"))

    def test_complement_line(self):
        class FakeRepo:
            def get_stitched_series(self, *_args):
                return pl.DataFrame({"data_year": [2020, 2021], "value": [86.0, 80.0], "unit": ["%", "%"],
                                     "report_id": ["FY2021", "FY2021"], "table_number": ["A8-11", "A8-11"]})

        df = ind.load(FakeRepo(), ind.get("online-shopping"))
        self.assertEqual(df["value"].to_list(), [14.0, 20.0])
        self.assertEqual(df["line"].unique().to_list(), ["Made an online purchase"])

    def test_detail_urls_route_to_the_detail_page(self):
        self.assertEqual(page_for("/topics/bills-paid-by-method").NAME, "Topic")
        self.assertEqual(page_for("/topics").NAME, "Topics")
        self.assertIsNone(page_for("/nowhere"))


@unittest.skipUnless(Path(DB_PATH).exists(), "needs the extracted reports in data/analytics.duckdb")
class LiveDataTest(unittest.TestCase):
    """Guards the curation against re-extraction: every indicator still finds a long, sane series."""

    @classmethod
    def setUpClass(cls):
        from utils.db import DuckDBManager

        cls.db = DuckDBManager(DB_PATH, read_only=True)
        cls.repo = AnalyticsRepository(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_every_indicator_has_a_long_first_line(self):
        for indicator in ind.INDICATORS:
            with self.subTest(indicator=indicator.id):
                df = ind.load(self.repo, indicator)
                first = df.filter(pl.col("line") == indicator.lines[0].name)
                self.assertGreaterEqual(first.height, 12, f"{indicator.lines[0].name} has {first.height} years")
                self.assertEqual(first["data_year"].n_unique(), first.height, "one value per year")
                if indicator.percent:
                    self.assertTrue(first["value"].is_between(0, 100).all(), "shares stay within 0-100")

    def test_national_totals_are_labelled_as_billions(self):
        """E.1's household figures are national totals: packages in billions must agree with "All packages" in millions."""
        def latest(graph_id: str, line: str) -> tuple[int, float]:
            df = ind.load(self.repo, ind.BY_ID[graph_id]).filter(pl.col("line") == line).sort("data_year")
            return df["data_year"][-1], df["value"][-1]

        year, billions = latest("packages-received", "Packages")
        same_year, millions = latest("packages-by-service", "All packages")
        self.assertEqual(year, same_year)
        self.assertAlmostEqual(billions, millions / 1000, delta=0.5)
        for graph_id in ("mail-received", "periodicals-received", "packages-received"):
            self.assertEqual(ind.BY_ID[graph_id].unit, "Billions of pieces")

    def test_no_line_jumps_tenfold(self):
        """A year-to-year jump of 10x usually means two editions printed different units under one name."""
        for indicator in ind.INDICATORS:
            df = ind.load(self.repo, indicator)
            for line in indicator.lines:
                values = df.filter(pl.col("line") == line.name).sort("data_year")["value"].to_list()
                for a, b in zip(values, values[1:]):
                    if min(a, b) >= 1:
                        with self.subTest(indicator=indicator.id, line=line.name):
                            self.assertLess(max(a, b) / min(a, b), 10)


if __name__ == "__main__":
    unittest.main()
