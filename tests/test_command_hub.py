"""Command hub catalog tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from dataclasses import replace

from dashboard import command_hub as hub
from dashboard.config import Settings
from dashboard.factory import create_db
from dashboard import printed_tables
from dashboard.pages import trends
from models.repository import AnalyticsRepository
from models.table_guide import topic

MOCK = replace(Settings(), use_mock_db=True)


class CatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = create_db(MOCK)
        cls.repo = AnalyticsRepository(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_item_drops_empty_badges(self):
        card = hub.item("FY2024:1.1", "Mail volume", number="1.1", badges=[None, "", "Pieces", {"text": "Whitespace layout", "tone": "warn"}])
        self.assertEqual(card["badges"], ["Pieces", {"text": "Whitespace layout", "tone": "warn"}])

    def test_printed_tables_hold_one_report_at_a_time(self):
        reports = self.repo.get_filter_options()["reports"]
        catalog = printed_tables._catalog(self.repo, reports, "FY2023")
        self.assertTrue(catalog["lazy"])
        self.assertEqual(catalog["category"], "FY2023")
        self.assertEqual([c["id"] for c in catalog["categories"]], list(reversed(reports)))  # newest first
        self.assertTrue(catalog["items"])
        self.assertEqual({i["category"] for i in catalog["items"]}, {"FY2023"})
        counts = {c["id"]: c["count"] for c in catalog["categories"]}
        self.assertEqual(counts["FY2023"], len(catalog["items"]))

    def test_topic_catalog_groups_every_table(self):
        rows = self.repo.get_trend_tables()
        catalog = trends.topic_catalog(rows, lambda row: [f"{row['reports']} reports"])
        self.assertFalse(catalog["lazy"])
        self.assertEqual(len(catalog["items"]), rows.height)
        self.assertEqual(sum(c["count"] for c in catalog["categories"]), rows.height)
        self.assertEqual({i["category"] for i in catalog["items"]}, {c["id"] for c in catalog["categories"]})

    def test_grouped_rows_split_on_first_separator(self):
        catalog = hub.grouped(["Income › Under $35,000", "Income › $100,000 or More", "Total"], multi=True)
        self.assertTrue(catalog["multi"])
        self.assertEqual([(c["id"], c["count"]) for c in catalog["categories"]], [("Income", 2), ("Other rows", 1)])
        self.assertEqual([i["title"] for i in catalog["items"]], ["Under $35,000", "$100,000 or More", "Total"])
        self.assertEqual(catalog["items"][0]["value"], "Income › Under $35,000")  # values stay the full keys

    def test_column_and_row_catalogs(self):
        options = self.repo.get_compare_options("household income and mail volume")
        columns = trends.measure_catalog(options)
        self.assertEqual([i["value"] for i in columns["items"]], options["measures"])
        self.assertTrue(all(i["description"].endswith("values") for i in columns["items"]))
        rows = trends.rows_catalog(options)
        self.assertTrue(rows["multi"])
        self.assertEqual([i["value"] for i in rows["items"]], options["rows"])
        self.assertTrue(all("of data" in i["badges"][0] for i in rows["items"]))

    def test_topic(self):
        self.assertEqual(topic(2024, "4.5", "Bill Payment Shares by Method"), "Transactions")
        self.assertEqual(topic(2024, "A-3", "Packages Received by Household Income"), "Packages")


if __name__ == "__main__":
    unittest.main()
