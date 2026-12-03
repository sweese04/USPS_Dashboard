"""Linked tables (models/table_links.py): older series carried into the redesigned FY2024/FY2025 tables, converted to their
layout, and everything that reads them (the repository's LINKED source, revisions, the report importer's checks).

Builds a tiny database with one old table (national totals in billions), one household count, and the new per-household
and year-in-the-heading tables they feed, so every rule can be checked by hand.
"""
from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

import duckdb
import polars as pl

from models import table_links as tl
from models.repository import AnalyticsRepository
from models.schema import ensure_schema
from utils.db import DuckDBManager

E1, HH = "mail received and sent by households", "households by type of internet access"
BILLS_OLD = "shares of bills paid by method"


def _value(table_id, report_id, fy, row, col, label, value, *, group=None, column_group=None, period=None, raw=None):
    return (table_id, report_id, fy, row, col, group, label, None, str(period or column_group or "Value"), column_group, period,
            raw if raw is not None else f"{value:g}", value, None, None)


def build_db(path: Path) -> None:
    """Reports FY2012, FY2016, FY2024 and FY2025 with just enough tables to exercise each rule."""
    con = duckdb.connect(str(path))
    ensure_schema(con)
    for rid, fy in (("FY2012", 2012), ("FY2016", 2016), ("FY2024", 2024), ("FY2025", 2025)):
        con.execute("INSERT INTO hds_reports (report_id, fiscal_year, title, source_file, page_count) VALUES (?, ?, ?, ?, 90)",
                    [rid, fy, f"{rid} report", f"{rid}.pdf"])
    tables = [
        ("FY2012:E.1", "FY2012", "E.1", "Mail Received and Sent by Households", "Billions of Pieces", E1, 6),
        ("FY2012:2.8", "FY2012", "2.8", "Households by Type of Internet Access", "Millions of Households", HH, 22),
        ("FY2016:A8-6", "FY2016", "A8-6", "Shares of Bills Paid by Method", None, BILLS_OLD, 70),
        ("FY2024:A-15", "FY2024", "A-15", "First-Class Mail Received by Household Demographics", "Pieces per Household per Year", tl.FCM_RECEIVED, 71),
        ("FY2024:A-6", "FY2024", "A-6", "Bills Paid by Method", "Percentage of Pieces", tl.BILLS_PAID, 62),
        ("FY2025:A-10", "FY2025", "A-10", "Method of Paying Bills, by Age", None, tl.HOUSEHOLD_METHODS_25, 63),
        ("FY2016:A9-1", "FY2016", "A9-1", "Shares of Households Using Method of Paying Bills", None, "shares of households using method of paying bills", 71),
    ]
    for tid, rid, number, title, units, key, page in tables:
        con.execute("""INSERT INTO hds_tables (table_id, report_id, table_number, part, title, units, title_key, page_start, page_end)
                       VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?)""", [tid, rid, number, title, units, key, page, page])
    values = [
        _value("FY2012:E.1", "FY2012", 2012, 0, 1, "First-Class Mail", 70.0, column_group="Received", period=2012, raw="70.0"),
        _value("FY2012:2.8", "FY2012", 2012, 4, 1, "Total Households", 121.1, group="None", period=2012, raw="121.1"),
        _value("FY2016:A8-6", "FY2016", 2016, 0, 1, "Mail", 36.0, group="Method", period=2014),
        _value("FY2016:A8-6", "FY2016", 2016, 0, 2, "Mail", 30.0, group="Method", period=2015),
        _value("FY2016:A8-6", "FY2016", 2016, 0, 3, "Mail", 40.0, group="Method", period=2012),
        _value("FY2024:A-15", "FY2024", 2024, 0, 1, "All Households", 244.4, period=2023, raw="244.4"),
        _value("FY2024:A-15", "FY2024", 2024, 0, 2, "All Households", 221.7, period=2024, raw="221.7"),
        _value("FY2024:A-6", "FY2024", 2024, 0, 1, "Mail", 33.0, period=2014),
        _value("FY2024:A-6", "FY2024", 2024, 0, 2, "Mail", 31.0, period=2015),
        _value("FY2025:A-10", "FY2025", 2025, 0, 1, "Mail", 69.0, group="All Households", column_group="2015 All Households"),
        _value("FY2025:A-10", "FY2025", 2025, 0, 2, "Mail", 44.0, group="All Households", column_group="2025 All Households"),
        _value("FY2016:A9-1", "FY2016", 2016, 0, 1, "Mail", 70.0, group="Method", period=2015),
        _value("FY2016:A9-1", "FY2016", 2016, 0, 2, "Mail", 75.0, group="Method", period=2012),
    ]
    con.executemany("INSERT INTO hds_values VALUES (" + ", ".join("?" * 15) + ")", values)
    con.close()


class LinkedDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / "hds.duckdb"
        build_db(path)
        cls.db = DuckDBManager(path, read_only=True)
        cls.repo = AnalyticsRepository(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.tmp.cleanup()

    def test_household_counts_prefer_the_reports_and_fall_back_to_the_census(self):
        counts = tl.households(self.repo)
        self.assertEqual(counts[2012].millions, 121.1)
        self.assertTrue(counts[2012].printed)
        self.assertEqual(counts[2012].source, "FY2012 report, Table 2.8, page 22")
        self.assertEqual(counts[2002].millions, tl.CENSUS_HOUSEHOLDS[2002])  # no report printed one
        self.assertIn("Census Bureau", counts[2002].source)

    def test_national_totals_become_per_household_figures(self):
        df = self.repo.get_compare_series(tl.FCM_RECEIVED, [tl.ALL], "Value")
        self.assertEqual(df["data_year"].to_list(), [2012, 2023, 2024])
        first = df.row(0, named=True)
        self.assertEqual(first["value"], round(70.0 * 1000 / 121.1, 1))  # 578.0 pieces per household
        self.assertEqual(first["report_id"], "FY2012")  # cited where it was printed
        self.assertIn("÷ 121.1 million households", first["link_how"])
        self.assertIsNone(df.row(1, named=True)["link_how"])  # FY2024's own printing is used as printed

    def test_the_household_table_is_cited_too(self):
        tables = set(self.repo.get_series_tables(tl.FCM_RECEIVED, [tl.ALL], "Value")["table_id"].to_list())
        self.assertEqual(tables, {"FY2012:E.1", "FY2012:2.8", "FY2024:A-15"})

    def test_years_in_column_headings_are_read_and_the_newest_report_wins(self):
        df = self.repo.get_stitched_series([tl.HOUSEHOLD_METHODS_25], ["All Households"], ["All Households › Mail"])
        by_year = {r["data_year"]: r for r in df.iter_rows(named=True)}
        self.assertEqual(sorted(by_year), [2012, 2015, 2025])
        self.assertEqual((by_year[2015]["value"], by_year[2015]["report_id"]), (69.0, "FY2025"))  # FY2025 beats FY2016's 70
        self.assertIn("heading", by_year[2015]["link_how"])
        self.assertEqual(by_year[2012]["report_id"], "FY2016")  # older years come from the old table, renamed

    def test_printed_tables_stay_as_printed(self):
        cells = self.repo.get_chart_cells(table_id="FY2025:A-10")
        self.assertEqual(sorted(cells["column_group"].to_list()), ["2015 All Households", "2025 All Households"])
        self.assertEqual(set(cells["period_year"].to_list()), {None})
        grid = self.repo.get_table_grid("FY2025:A-10")
        self.assertIn("2015 All Households", grid.columns)

    def test_a_title_followed_over_time_includes_its_linked_rows(self):
        cells = self.repo.get_chart_cells(title_key=tl.FCM_RECEIVED)
        self.assertIn(2012, cells["period_year"].to_list())
        trend = self.repo.get_trend_tables(min_years=3)
        self.assertIn(tl.FCM_RECEIVED, trend["title_key"].to_list())  # three years now, so it's worth following

    def test_merged_categories_are_added_up(self):
        link = tl.Link("t", "Both", sources=(tl.Sum((tl.From((BILLS_OLD,), ("Method › Mail",)), tl.From((BILLS_OLD,), ("Method › Mail",)))),))
        rows = tl.build(self.repo, (link,)).rows.filter(pl.col("link_kind") != "year")
        self.assertTrue(rows.is_empty())  # target "t" isn't a table in this data: nothing is invented
        link = tl.Link(tl.BILLS_PAID, "Twice mail", sources=link.sources)
        rows = tl.build(self.repo, (link,)).rows.filter(pl.col("row_label") == "Twice mail")
        self.assertEqual(dict(zip(rows["data_year"], rows["value"])), {2012: 80.0, 2014: 72.0, 2015: 60.0})
        self.assertTrue(rows["link_how"][0].startswith("Added up from FY2016 Table A8-6"))

    def test_revisions_list_what_a_newer_report_changed(self):
        found = tl.revisions(self.repo)
        mail = found.filter((pl.col("title_key") == tl.BILLS_PAID) & (pl.col("series") == "Mail")).sort("data_year")
        self.assertEqual(mail["data_year"].to_list(), [2014, 2015])
        self.assertEqual(mail["new_report"].to_list(), ["FY2024", "FY2024"])
        self.assertEqual(mail["old_value"].to_list(), [36.0, 30.0])
        self.assertEqual(mail["rounding"].to_list(), [False, True])  # 31 against 30 is a rounding difference; 33 against 36 isn't
        self.assertTrue(mail["linked"].all())
        self.assertTrue(tl.revisions(self.repo, since=2026).is_empty())

    def test_a_new_reports_changes_and_renamed_tables_are_flagged(self):
        result = {
            "report": {"report_id": "FY2026", "fiscal_year": 2026},
            "tables": [{"table_id": "FY2026:A-15", "table_number": "A-15", "title": "First-Class Mail Received", "title_key": tl.FCM_RECEIVED},
                       {"table_id": "FY2026:A-6", "table_number": "A-6", "title": "Bill Paid By Method", "title_key": "bill paid by method"}],
            "values": [{"table_id": "FY2026:A-15", "row_group": None, "row_label": "All Households", "column_group": None,
                        "period_year": 2024, "value": 230.0, "raw_text": "230.0"},
                       {"table_id": "FY2026:A-15", "row_group": None, "row_label": "All Households", "column_group": None,
                        "period_year": 2023, "value": 244.4, "raw_text": "244.4"}],
        }
        problems, summary = tl.import_checks(self.repo, result)
        self.assertEqual(summary["revisions"], 1)  # 2024 changed; 2023 agrees
        self.assertIn("221.7 in FY2024 Table A-15", problems[0]["message"])
        self.assertFalse(problems[0]["blocking"])  # a flag for the reviewer, not a refusal
        self.assertEqual([r["like"] for r in summary["renamed"]], [tl.BILLS_PAID])
        self.assertIn("look like an older table renamed", problems[1]["message"])


class RegistryTest(unittest.TestCase):
    def test_year_headings(self):
        self.assertEqual(tl.repair_year("2019 All Households", None, 2024), ("All Households", 2019))
        self.assertIsNone(tl.repair_year("2019 All Households", None, 2023))  # only the redesigned reports
        self.assertIsNone(tl.repair_year("2019 All Households", 2019, 2024))  # it already has a year
        self.assertIsNone(tl.repair_year("% Change 2014-2024", None, 2024))
        self.assertIsNone(tl.repair_year("2030 Plan", None, 2025))  # a year after the report isn't one it printed

    def test_rounding_allows_for_conversion(self):
        self.assertTrue(tl.within_rounding(30.0, 31.0, "30", "31"))
        self.assertFalse(tl.within_rounding(30.0, 32.0, "30", "32"))
        how = "70 billion pieces in FY2012 Table E.1 ÷ 121.1 million households (FY2012 Table 2.8) = 578 per household."
        self.assertTrue(tl.within_rounding(578.0, 584.0, "578", "584", how))   # 1.0%: the conversion's own rounding
        self.assertFalse(tl.within_rounding(578.0, 600.0, "578", "600", how))  # 3.8%: a real difference

    def test_numbers_read_as_printed(self):
        self.assertEqual([tl.fmt(v) for v in (2621.0, 32.2, 0.0, 1234.567)], ["2,621", "32.2", "0", "1,234.57"])

    def test_every_link_is_well_formed(self):
        seen = set()
        for link in tl.LINKS:
            key = (link.title_key, link.row, link.measure)
            self.assertNotIn(key, seen, f"two links fill {key}")
            seen.add(key)
            self.assertTrue(link.sources, key)
            for src in link.sources:
                for part in (src.parts if isinstance(src, tl.Sum) else (src,)):
                    self.assertIn(part.convert, tl.CONVERSIONS)
                    self.assertTrue(part.title_keys and part.rows and part.measures, key)
        with self.assertRaises(ValueError):
            tl.From(("a",), ("b",), convert="guess")

    def test_relations_reach_every_threads_cursor(self):
        db = DuckDBManager()
        db.set_relations({"hds_linked": pl.DataFrame({"x": [1, 2, 3]})})
        self.assertEqual(db.scalar("SELECT count(*) FROM hds_linked"), 3)
        seen = []
        worker = threading.Thread(target=lambda: seen.append(db.scalar("SELECT sum(x) FROM hds_linked", cache=False)))
        worker.start()
        worker.join()
        self.assertEqual(seen, [6])
        db.close()

    def test_many_threads_opening_cursors_at_once(self):
        # Several callbacks opening their cursors together used to convert the same Polars frame at once and fail with
        # "RuntimeError: Already mutably borrowed" (logs/serve_check.out, 2026-11-26). A chunked frame makes the conversion slow
        # enough to collide every time without the fix.
        frame = pl.concat([pl.DataFrame({"x": list(range(20_000)), "s": ["a"] * 20_000}) for _ in range(20)], rechunk=False)
        errors, counts = [], []
        for _trial in range(3):
            db = DuckDBManager()
            db.set_relations({"hds_linked": frame})
            barrier = threading.Barrier(12)

            def work():
                try:
                    barrier.wait()
                    counts.append(db.scalar("SELECT count(*) FROM hds_linked", cache=False))
                except Exception as exc:  # noqa: BLE001 - any failure is what this test is looking for
                    errors.append(f"{type(exc).__name__}: {exc}")

            threads = [threading.Thread(target=work) for _ in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            db.close()
        self.assertEqual(errors, [])
        self.assertEqual(counts, [400_000] * 36)
        self.assertIsInstance(DuckDBManager().relations, dict)


if __name__ == "__main__":
    unittest.main()
