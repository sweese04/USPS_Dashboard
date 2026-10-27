"""PDF extraction pipeline tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest
from pathlib import Path

import duckdb

from etl.load_hds import PDF_DIR, identify, load
from etl.normalize import normalize_table, parse_value, title_key, year_of
from etl.pdf_tables import ExtractedTable, extract_tables
from models.schema import ensure_schema


def make_table(rows, origins=None, indents=None, number="1.1", title="Test Table") -> ExtractedTable:
    return ExtractedTable(
        table_number=number,
        title=title,
        subtitle=["(Pieces per Household per Year)"],
        page=1,
        bbox=(0, 0, 100, 100),
        rows=rows,
        indents=indents or [0] * len(rows),
        notes=[],
        method="lines",
        origins=origins or {},
    )


def normalize(table: ExtractedTable):
    return normalize_table(table, table_id="FY2024:1.1", report_id="FY2024", fiscal_year=2024, part=1)


class ParseTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(parse_value("1,277"), (1277.0, None))
        self.assertEqual(parse_value(".4"), (0.4, None))
        self.assertEqual(parse_value("-31%"), (-31.0, "%"))
        self.assertEqual(parse_value("$1.2"), (1.2, "$"))
        self.assertEqual(parse_value("12.3*"), (12.3, None))
        for blank in ("N/A", "--", "-", "#N/A", ""):
            self.assertEqual(parse_value(blank)[0], None, blank)
        # Parenthesised text is a category label in these reports, not a negative.
        self.assertIsNone(parse_value("(0)")[0])
        self.assertIsNone(parse_value("(1 - 5)")[0])

    def test_years(self):
        self.assertEqual(year_of("2014"), 2014)
        self.assertEqual(year_of("PFY 2003"), 2003)
        self.assertEqual(year_of("FY 2024"), 2024)
        self.assertIsNone(year_of("2014-2024"))
        self.assertIsNone(year_of("12.5"))

    def test_title_key_drops_years(self):
        self.assertEqual(
            title_key("Mail Sent and Received by Households, PFY 2003"),
            title_key("Mail Sent and Received by Households, PFY 2015"),
        )
        self.assertEqual(title_key("Mail by Age and Income"), "mail by age and income")

    def test_identify_report_files(self):
        self.assertEqual(identify(Path("USPS_HDS_FY07_FINAL.pdf")), ("FY2007", 2007))
        self.assertEqual(identify(Path("2024+HOUSEHOLD+DIARY+STUDY+-+Final+6-10-25.pdf")), ("FY2024", 2024))
        self.assertEqual(identify(Path("HDS-FY-2000.pdf")), ("FY2000", 2000))
        self.assertEqual(identify(Path("USPS_HDS_FY12_Appendix_A.pdf")), ("FY2012-A", 2012))


class NormalizeTest(unittest.TestCase):
    def test_group_header_years_sections_and_indents(self):
        # 'Letter Size' spans the two year columns; 'Financial.' is a section row.
        table = make_table(
            [
                ["Industry", "Letter Size", None, "Total"],
                [None, "1987", "2015", None],
                ["Financial.", "", "", ""],
                ["Bank", "65.0", "74.2", "80"],
                ["Credit card", "59.5", "N/A", "70"],
                ["Of which: online", "1.0", "2.0", "3"],
            ],
            origins={(0, 2): (0, 1), (1, 0): (0, 0), (1, 3): (0, 3)},
            indents=[0, 0, 0, 0, 0, 1],
        )
        trow, values, issues = normalize(table)
        self.assertEqual(trow["header_rows"], 2)
        self.assertEqual(trow["units"], "Pieces per Household per Year")
        bank_1987 = next(v for v in values if v["row_label"] == "Bank" and v["col_idx"] == 1)
        self.assertEqual(bank_1987["column_label"], "Letter Size | 1987")
        self.assertEqual(bank_1987["column_group"], "Letter Size")
        self.assertEqual(bank_1987["period_year"], 1987)
        self.assertEqual(bank_1987["row_group"], "Financial")
        self.assertEqual(bank_1987["value"], 65.0)
        total = next(v for v in values if v["row_label"] == "Bank" and v["col_idx"] == 3)
        self.assertEqual(total["column_label"], "Total")
        self.assertIsNone(total["period_year"])
        na = next(v for v in values if v["row_label"] == "Credit card" and v["col_idx"] == 2)
        self.assertIsNone(na["value"])
        self.assertEqual(na["raw_text"], "N/A")
        child = next(v for v in values if v["row_label"] == "Of which: online")
        self.assertEqual(child["row_group"], "Credit card")
        self.assertEqual(issues, [])

    def test_wrapped_header_and_merged_value(self):
        # 'Pieces per' / 'Household' is one wrapped header; 6.7 spans both columns.
        table = make_table(
            [
                ["Flow", "Pieces per", "Share of"],
                ["", "Household", "total mail"],
                ["Household to Household", "18.9", "3%"],
                ["Household-to-Household", "6.7", None],
            ],
            origins={(3, 2): (3, 1)},
        )
        _, values, _ = normalize(table)
        self.assertEqual(values[0]["column_label"], "Pieces per Household")
        self.assertEqual(values[1]["unit"], "%")
        merged = next(v for v in values if v["row_label"] == "Household-to-Household")
        self.assertEqual(merged["column_label"], "Pieces per Household / Share of total mail")

    def test_side_by_side_panels_and_repeated_headers(self):
        table = make_table(
            [
                ["Income", "1987", "2015", "Employment", "1987", "2015"],
                ["< $7K", "3.8", "3.1", "Professional", "8.2", "0.0"],
                ["$65K - Over", "14.8", "12.0", "Type of Dwelling", "1987", "2015"],
                ["Age", "1987", "2015", "Single-family", "9.0", "10.4"],
                ["18 - 24", "3.3", "4.2", "Mobile home", "5.5", "5.5"],
            ]
        )
        _, values, _ = normalize(table)
        by_label = {(v["row_label"], v["period_year"]): v for v in values}
        self.assertEqual(by_label[("< $7K", 1987)]["value"], 3.8)
        self.assertEqual(by_label[("< $7K", 1987)]["row_group"], "Income")
        self.assertEqual(by_label[("Professional", 1987)]["value"], 8.2)
        self.assertEqual(by_label[("Professional", 1987)]["col_idx"], 4)
        self.assertEqual(by_label[("18 - 24", 2015)]["row_group"], "Age")
        self.assertEqual(by_label[("Mobile home", 2015)]["row_group"], "Type of Dwelling")
        self.assertNotIn(1987.0, [v["value"] for v in values])  # header rows never become data

    def test_years_as_rows(self):
        table = make_table([["Year", "Received", "Sent"], ["2014", "348.2", "20.1"], ["2024", "221.7", "12.0"]])
        _, values, _ = normalize(table)
        self.assertEqual({v["period_year"] for v in values}, {2014, 2024})


class LoadTest(unittest.TestCase):
    def result(self, n_values: int):
        table = make_table([["Row", "2024"], *[[f"r{i}", str(i)] for i in range(n_values)]])
        trow, values, _ = normalize(table)
        return {
            "report": {"report_id": "FY2024", "fiscal_year": 2024, "title": None, "source_file": "x.pdf",
                       "page_count": 1, "sha256": "0", "extracted_at": None},
            "tables": [trow],
            "values": values,
            "issues": [{"report_id": "FY2024", "page": 1, "table_number": None, "kind": "note", "detail": "x"}],
        }

    def test_reload_replaces_report(self):
        conn = duckdb.connect(":memory:")
        ensure_schema(conn)
        load(conn, self.result(3))
        load(conn, self.result(5))  # re-running a report must not duplicate it
        counts = [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("hds_reports", "hds_tables", "hds_values", "hds_issues")]
        self.assertEqual(counts, [1, 1, 5, 1])
        self.assertEqual(conn.execute("SELECT MAX(data_year) FROM v_hds_values").fetchone()[0], 2024)


REPORT_2024 = PDF_DIR / "2024+HOUSEHOLD+DIARY+STUDY+-+Final+6-10-25.pdf"


@unittest.skipUnless(REPORT_2024.exists(), "2024 report PDF not present")
class ExtractTest(unittest.TestCase):
    def test_page_with_two_tables(self):
        result = extract_tables(str(REPORT_2024), pages=[17])  # PDF page 18: Tables 2.2 and 2.3
        self.assertEqual([t.table_number for t in result.tables], ["2.2", "2.3"])
        table = result.tables[1]
        self.assertEqual(table.title, "Household Income and Mail Volume")
        self.assertEqual(table.subtitle, ["(Pieces per Household per Year)"])
        self.assertTrue(table.notes[0].startswith("Source: HDS Diary Sample"))
        _, values, _ = normalize(table)
        top = next(v for v in values if v["row_label"] == "$150,000 or More" and v["column_label"] == "Received")
        self.assertEqual(top["value"], 847.9)

    def test_shaded_appendix_grid_keeps_years_over_values(self):
        result = extract_tables(str(REPORT_2024), pages=[56])  # Table A-1, 2014-2024 trend
        _, values, _ = normalize(result.tables[0])
        cell = next(v for v in values if v["row_label"] == "Total Correspondence" and v["period_year"] == 2014)
        self.assertEqual(cell["value"], 124.7)
        self.assertEqual(len({v["period_year"] for v in values}), 11)


if __name__ == "__main__":
    unittest.main()
