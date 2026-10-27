"""Table background tests. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import unittest

from models.table_guide import describe


class SectionTest(unittest.TestCase):
    def test_modern_chapters(self):
        self.assertEqual(describe(2024, "4.5", "Bill Payment Shares by Method").section, "Chapter 4 · Transactions")
        self.assertEqual(describe(2015, "7.1", "Postal Service Received Packages").section, "Chapter 7 · Packages")
        self.assertEqual(describe(2024, "E.1", "Mail Received and Sent by Households").section, "Executive summary")
        self.assertEqual(describe(2024, "B.1", "Sample by Postal Quarter").section, "Appendix B · Survey methodology")

    def test_early_reports_use_their_own_numbering(self):
        self.assertEqual(describe(2002, "9.1", "Household Ownership of Technology Devices").section, "Chapter 9 · Technology and the internet")
        self.assertEqual(describe(2002, "10.1", "Sample by Postal Quarter").section, "Chapter 10 · Survey methodology")
        self.assertEqual(describe(2003, "3.1", "Households by Income and Education").section, "Chapter 3 · Demographics and mail volume")
        self.assertEqual(describe(2003, "9.1", "Sample by Postal Quarter").section, "Chapter 9 · Survey methodology")

    def test_appendix_sections(self):
        self.assertEqual(describe(2015, "A3-6a", "Standard Mail Content of Mailpiece").section, "Appendix A3 · Standard (Marketing) Mail in detail")
        self.assertEqual(describe(2021, "A8-6", "Shares of Bills Paid by Method").section, "Appendix A8 · Trend tables")
        self.assertEqual(describe(2024, "A-6", "Bills Paid by Method").section, "Appendix A · Trend tables · Transactions")
        self.assertEqual(describe(2024, "A-22", "Mail Received and Sent by Sampling Stratum").section, "Appendix A · Trend tables · Survey methodology")


class DetailTest(unittest.TestCase):
    def test_units_and_source(self):
        guide = describe(2015, "A2-1", "First-Class Mail Contents", "Pieces per Household per Week", "Diary Data")
        self.assertTrue(any("52" in m for m in guide.measures))
        self.assertTrue(any(m.startswith("Diary data") for m in guide.measures))

    def test_categories_from_title_and_row_groups(self):
        guide = describe(2024, "A-15", "First-Class Mail Received by Household Demographics", "Pieces per Household per Year",
                         row_groups=["By Income Group", "By Age Group", "By Highest Level of Education", "By Home Ownership"])
        names = [name for name, _ in guide.categories]
        for expected in ("Household income", "Age of head of household", "Education of head of household", "Home ownership"):
            self.assertIn(expected, names)
        self.assertNotIn("Mail class", names)  # "First-Class" in the title is not a by-class breakdown

    def test_unknown_number_falls_back_to_title(self):
        guide = describe(2024, "", "Packages Received by MSA Classification")
        self.assertEqual(guide.section, "Packages")
        self.assertTrue(guide.about)


if __name__ == "__main__":
    unittest.main()
