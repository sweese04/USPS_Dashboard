"""Linked tables: older series carried into the newest reports' tables, in the newest reports' layout.

The FY2024 report redesigned the Household Diary Study and FY2025 (the "Household Mail Survey") changed it again: tables
were renamed, rows and columns relabelled, national totals in billions became pieces per household per year, weekly
figures became yearly ones, and some categories were merged. Left alone, every series would stop at 2023 under its old
name and start again in 2024 under a new one. This module joins them, in the newest reports' layout:

    LINKS       for each series a FY2024/FY2025 table prints (its title, row and column), every place earlier reports printed
                the same thing (`From`) and how to convert it: unchanged (renamed only), billions or millions of pieces
                nationally divided by the number of households, a weekly figure times 52, or the sum of older categories
                that the new report merged (`Sum`)
    households  the number of U.S. households each year, for those conversions: the count the reports print (the "Total
                Households" row of the internet-access table, FY2024 Table 1.4, FY2025 Table 1.3), else the Census Bureau's
                (CENSUS_HOUSEHOLDS: the years no report printed one)
    repair_year cells of the redesigned reports whose year sits in the column heading ("2019 All Households")
    build       the linked rows (one per series and year, in the target table's title, row and column, pointing at the
                older table the number was printed in) and the cells they replace, which AnalyticsRepository registers
                as `hds_linked` / `hds_link_hidden` and reads wherever years are joined up (repository.LINKED)

Nothing is written to the database: the printed tables stay exactly as printed (the Table Explorer and PDF links show
them), and the links are worked out again from whatever data version is served. Where a newer report printed a year an
older one also printed, the newer value wins, as everywhere else; `AnalyticsRepository.get_revisions` lists every such
change (the Data Quality page's Revisions tab), and the report importer flags them for new reports (`import_checks`).

Every linked value carries how it was worked out (`link_how`), what was printed (`link_value`, `link_units`) and the
household count it used (`link_hh_report`, `link_hh_table`), for the graphs' "Printed and converted" tables and sources.
`scripts/link_finder.py` suggests links for a new report by matching values; `scripts/check_links.py` checks these.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional, Union

import polars as pl

from models.repository import VALUE_MEASURE, AnalyticsRepository

# -- household counts ---------------------------------------------------------------------------------------------------

# U.S. Census Bureau, "Total Households" (Current Population Survey, Annual Social and Economic Supplement; Families and
# Living Arrangements, Table HH-1), in millions, as published by FRED (series TTLHH, thousands, retrieved 2026-11-26). The
# Household Diary Study's own household totals are these same Census counts (123.2 million in 2014, 124.6 in 2015, 128.6
# in 2019, 132.2 in 2024, 134.8 in 2025), so they fill only the years no report printed one: before 2005, 2011 and 2021.
CENSUS_HOUSEHOLDS = {
    1980: 80.776, 1981: 82.368, 1982: 83.527, 1983: 83.918, 1984: 85.290, 1985: 86.789, 1986: 88.458, 1987: 89.479,
    1988: 91.124, 1989: 92.830, 1990: 93.347, 1991: 94.312, 1992: 95.669, 1993: 96.426, 1994: 97.107, 1995: 98.990,
    1996: 99.627, 1997: 101.018, 1998: 102.528, 1999: 103.874, 2000: 104.705, 2001: 108.209, 2002: 109.297, 2003: 111.278,
    2004: 112.000, 2005: 113.343, 2006: 114.384, 2007: 116.011, 2008: 116.783, 2009: 117.181, 2010: 117.538, 2011: 119.927,
    2012: 121.084, 2013: 122.459, 2014: 123.229, 2015: 124.587, 2016: 125.819, 2017: 126.224, 2018: 127.586, 2019: 128.579,
    2020: 128.451, 2021: 129.224, 2022: 131.202, 2023: 131.434, 2024: 132.216, 2025: 134.790,
}
CENSUS_SOURCE = "U.S. Census Bureau, Current Population Survey (Table HH-1, Total Households), via FRED series TTLHH"
CENSUS_URL = "https://fred.stlouisfed.org/series/TTLHH"


@dataclass(frozen=True)
class Households:
    """How many U.S. households there were in one year, and where that number comes from."""
    year: int
    millions: float
    report_id: Optional[str] = None     # the report that printed it (None: the Census figure)
    table_id: Optional[str] = None
    table_number: Optional[str] = None
    page: Optional[int] = None

    @property
    def printed(self) -> bool:
        """Whether a Household Diary Study report printed this count (else it's the Census Bureau's)."""
        return self.report_id is not None

    @property
    def source(self) -> str:
        """"FY2013 report, Table 2.8, page 25" or the Census citation."""
        if not self.printed:
            return CENSUS_SOURCE
        return f"{self.report_id} report, Table {self.table_number}" + (f", page {self.page}" if self.page else "")

    @property
    def short(self) -> str:
        """"FY2013 Table 2.8" or "Census Bureau"."""
        return f"{self.report_id} Table {self.table_number}" if self.printed else "Census Bureau"


def households(repo: AnalyticsRepository) -> dict[int, Households]:
    """{year: Households}: the count printed by the newest report that printed one, else the Census Bureau's."""
    out: dict[int, Households] = {}
    for r in repo.get_household_counts().iter_rows(named=True):
        year = int(r["data_year"])
        if year not in out:  # newest report first
            out[year] = Households(year, float(r["value"]), r["report_id"], r["table_id"], str(r["table_number"]), r["page_start"])
    for year, millions in CENSUS_HOUSEHOLDS.items():
        out.setdefault(year, Households(year, millions))
    return dict(sorted(out.items()))


# -- years in column headings -------------------------------------------------------------------------------------------

# The redesigned reports (FY2024 on) print some trend tables with the year inside each column heading ("2019 All
# Households", "2014 Received"), so the extraction gave every value the report's own year. From this report year on, such
# cells are read as (measure, year) wherever years are joined up; the printed table itself is left as it is.
REPAIR_FROM = 2024
_YEAR_HEADING = re.compile(r"^((?:19|20)\d\d)\s+(\S.*)$")


def repair_year(column_group: Optional[str], period_year: Optional[int], fiscal_year: int) -> Optional[tuple[str, int]]:
    """(measure, year) for a cell whose column heading starts with a year, in a report from REPAIR_FROM on; else None."""
    if period_year is not None or fiscal_year < REPAIR_FROM or not column_group:
        return None
    m = _YEAR_HEADING.match(column_group.strip())
    if not m or int(m.group(1)) > fiscal_year:
        return None
    return m.group(2).strip(), int(m.group(1))


# -- the registry -------------------------------------------------------------------------------------------------------

SAME = "same"                # renamed only: the number is used as printed
HH_BILLIONS = "hh_billions"  # billions of pieces nationally -> pieces per household per year
HH_MILLIONS = "hh_millions"  # millions of pieces nationally -> pieces per household per year
WEEK = "week"                # pieces per household per week -> per year
CONVERSIONS = (SAME, HH_BILLIONS, HH_MILLIONS, WEEK)
NEEDS_HOUSEHOLDS = (HH_BILLIONS, HH_MILLIONS)


@dataclass(frozen=True)
class From:
    """Where earlier reports printed a series: any of these titles, rows ("Group › Row") and columns, in reports before
    fiscal year `before`; within a report the earlier alias wins. `convert` turns the printed number into the new layout."""
    title_keys: tuple[str, ...]
    rows: tuple[str, ...]
    measures: tuple[str, ...] = (VALUE_MEASURE,)
    convert: str = SAME
    before: int = REPAIR_FROM

    def __post_init__(self):
        if self.convert not in CONVERSIONS:
            raise ValueError(f"Unknown conversion {self.convert!r}")


@dataclass(frozen=True)
class Sum:
    """Older categories that the new report merged into one: their sum, in the years every part was printed."""
    parts: tuple[From, ...]


Source = Union[From, Sum]


@dataclass(frozen=True)
class Link:
    """One series of a newer table (its title_key, "Group › Row" and column) and where earlier reports printed it, best
    first. For each year the newest report that printed it wins; between sources from the same report, the earlier one."""
    title_key: str
    row: str
    measure: str = VALUE_MEASURE
    sources: tuple[Source, ...] = ()
    note: str = ""


def _aliases(label: str, prefixes: Iterable[str] = ("",), suffixes: Iterable[str] = ("",)) -> tuple[str, ...]:
    return tuple(f"{p}{label}{s}" for p in prefixes for s in suffixes)


def _renames(title_key: str, measure: str, pairs: Iterable[tuple[str, str]], old_keys: tuple[str, ...], old_measures: tuple[str, ...],
             before: int = 2025) -> tuple[Link, ...]:
    """Links for rows a newer printing renamed: (new row, old row) pairs, the old ones under `old_keys` / `old_measures`."""
    return tuple(Link(title_key, new, measure, (From(old_keys, (old,), old_measures, SAME, before),)) for new, old in pairs)


# Old titles and labels (as the Topics graphs list them: models/indicators.py).
_E1 = ("mail received and sent by households", "mail sent and received by households")
_E1_24 = ("mail received and sent by households", "mail received and sent by households in")  # FY2024 E.1 / Table 1.3
_FLOW = ("Received / Sent", "Received (Billions) / Sent (Billions)")  # E.1 is in billions, though FY2013 on head it "Millions of Pieces"
# The all-mail total is printed on a row named after its year ("FY 2019 RPW Total", "PFY 2002 RPW Total*"). Within a report the
# plain label is listed first, so it wins over the footnoted ones (FY2012 printed 159.9 and, footnoted, 159.6).
_RPW = tuple(f"{p}FY {y} RPW Total{s}" for y in range(2026, 1999, -1) for p in ("", "P") for s in ("", "*", " *", "**", "***"))
_FCM = ("First-Class Mail", "First-Class:", "First Class")                                  # "First Class": FY2002-FY2003
_MM_REGULAR = ("Marketing Mail-Regular", "Marketing Mail Regular", "Standard Regular Mail", "Bulk Rate")  # "Bulk Rate": the same, before 2004
_MM_NONPROFIT = ("Marketing Mail Nonprofit", "Standard Nonprofit Mail", "Nonprofit")
_PACKAGES = ("Package & Shipping Services", "Packages & Shipping Services", "Package & Shipping Services *", "Packages & Shipping Services*",
             "Package Services**", "Packages")
_BILL_PREFIXES = ("Method › ", "", "Account › ", "Years 2000 - 2016 (Recruitment Data) › ")
_BILL_MEASURES = (VALUE_MEASURE, "Years 2000 - 2016 (Recruitment Data)")
_BILLS_OLD = ("shares of bills paid by method",)
_BILLS_VS = ("bill payment by method vs",)
_HOUSEHOLDS_OLD = ("shares of households using method of paying bills",)
_MARKET_OLD = ("household mail volume received and sent by market served", "household mail volume sent and received by market served")
_SECTOR_OLD = ("first class correspondence mail sent and received by sector",)
_SECTOR_MEASURES = ("Volume (Millions of Pieces)",)
_TRANSACTIONS_OLD = ("transactions mail sent and received", "transactions mail sent and received cont")
_INDUSTRY_OLD = ("bill and statement volumes by industry",)
_INDUSTRY_MEASURES = ("Volumes | Bills (Millions)", "Bills (Millions)")
_ADVERT_KEY = "advertising mail received by households by mail classification"  # FY2024 and FY2025 Table 5.1 (and older, in billions)
_ADVERT_WEEKLY = ("advertising mail by mail classification", "advertising mail by mail classification pieces per household per week")
_ADVERT_WEEK_MEASURES = ("Pieces per HH per Week", "Pieces | per HH per Week", "Pieces | per Household | per Week")
_ADVERT_BILLIONS = ("Volume (Billions of Pieces)",)
_PERIODICAL_TYPE_OLD = ("periodical type received",)
_PERIODICAL_TYPE_MEASURES = ("Volume (Billions)", "Volume (Billions) Volume")
_SENDER_MILLIONS = ("advertising mail by sender type pieces in millions", "first class and marketing mail advertising by sender type pieces in millions")
_SENDER_SHARES = ("first class and marketing mail advertising by sender type percent of pieces", "advertising mail by sender type percent of pieces")
_PURCHASES_OLD = ("number of purchases made over the internet over the past month percent of households",)

# Newer titles (FY2024 / FY2025 title_keys).
FLOWS_25 = "mail received and sent by households in fy2025"           # FY2025 Table 1.1 / E.1: billions
FLOWS_25_MEASURE = "Total Mail (Billions of Pieces)"
FLOWS_HH_25 = "total mail received and sent by households"             # FY2025 Table 1.3: per household (FY2024 Table 1.4)
MARKET = "household mail volume sent and received by mail market served"  # FY2024 / FY2025 E.2: per household
CORRESPONDENCE_FLOW = "household correspondence by mail flow"         # FY2024 / FY2025 Table 3.2
TRANSACTIONS = "transaction mail received and sent"                   # FY2024 / FY2025 Table 4.1
INDUSTRY_25 = "bills and statements received by households by industry"  # FY2025 Table 4.3 (FY2024 A-5 annually)
INDUSTRY_24 = ("bills and statements received",)                      # FY2024 A-5
BILL_SHARES = "bill payment shares by method"                         # FY2024 Table 4.5, FY2025 Table 4.6
BILL_SHARES_MEASURE = "Share of Bills Paid by Method"
BILLS_PAID = "bills paid by method"                                   # FY2024 A-6 (detailed methods, 2014-2024)
HOUSEHOLD_METHODS_25 = "method of paying bills by age percentage of households using each method in the last month"  # FY2025 A-10
HOUSEHOLD_METHODS = "method of paying bills"                          # FY2024 A-7
PERIODICAL_TYPE = "postal service periodical type by"                 # FY2024 / FY2025 Table 6.1
FCM_RECEIVED = "first class mail received by household demographics"  # FY2024 A-15 ("All Households" row)
FCM_SENT = "first class mail sent by household demographics"          # FY2024 A-16
MM_COMMERCIAL = "commercial marketing mail received by household demographics"  # FY2024 A-17
MM_NONPROFIT = "non profit marketing mail received by household demographics"   # FY2024 A-18
PERIODICALS_RECEIVED = "periodical mail received by household demographics"     # FY2024 A-19, FY2025 A-17
PACKAGES_RECEIVED = "packages received by household demographics"     # FY2024 A-20, FY2025 A-18
PACKAGES_SENT = "packages sent by household demographics"             # FY2024 A-21, FY2025 A-19
PACKAGE_VOLUMES = "total postal service package volumes"              # FY2024 / FY2025 Table 7.1
SENDER = "first class and marketing mail advertising by sender type"  # FY2024 A-11, FY2025 A-12
SENDER_SHARES = "share of first class and marketing mail advertising by sender type"  # FY2024 A-13, FY2025 A-13
PURCHASES = "share of households by number of purchases made over the internet over the past month"  # FY2024 A-9
ALL = "All Households"


def _e1(row_aliases: tuple[str, ...], measure: str) -> From:
    """An old E.1 row (billions), divided by the number of households."""
    return From(_E1, row_aliases, (measure,), HH_BILLIONS)


LINKS: tuple[Link, ...] = (
    # -- Mail flows in billions (FY2025 Table 1.1): FY2024 E.1 / Table 1.3, and the old E.1 ------------------------------
    Link(FLOWS_25, "Total USPS Mail", FLOWS_25_MEASURE, (
        From(_E1_24, ("Total USPS Mail",), ("All Households (Billions)",), before=2025), From(_E1, _RPW, _FLOW))),
    Link(FLOWS_25, "Total Household Mail", FLOWS_25_MEASURE, (
        From(_E1_24, ("Total Household Mail",), ("All Households (Billions)",), before=2025),
        From(_E1, ("Total Mail Received and Sent by Households", "Total Mail Received and Sent by Households *"), _FLOW))),
    Link(FLOWS_25, "Household to Household", FLOWS_25_MEASURE, (
        From(_E1_24, ("Household to Household",), ("All Households (Billions)",), before=2025),
        From(_E1, ("Household to Household", "Household-to-Household"), _FLOW))),
    Link(FLOWS_25, "Non-Household to Household", FLOWS_25_MEASURE, (
        From(_E1_24, ("Non-Household to Household",), ("All Households (Billions)",), before=2025),
        From(("total domestic mail flows",), ("Non-household",), ("Received By: | Household",)))),
    Link(FLOWS_25, "Household to Non-Household", FLOWS_25_MEASURE, (
        From(_E1_24, ("Household to Non-Household",), ("All Households (Billions)",), before=2025),
        From(("total domestic mail flows",), ("Household",), ("Received By: | Non-household",)))),
    # -- Mail flows per household (FY2025 Table 1.3): FY2024 Table 1.4, and the old totals ÷ households ---------------------
    Link(FLOWS_HH_25, "Total Household Mail", VALUE_MEASURE, (
        From(("mail received and sent by households",), ("Total Household Mail",), before=2025),
        From(_E1, ("Total Mail Received and Sent by Households", "Total Mail Received and Sent by Households *"), _FLOW, HH_BILLIONS))),
    Link(FLOWS_HH_25, "Household to Household", VALUE_MEASURE, (
        From(("mail received and sent by households",), ("Household to Household",), before=2025),
        From(_E1, ("Household to Household", "Household-to-Household"), _FLOW, HH_BILLIONS))),
    Link(FLOWS_HH_25, "Non-Household to Household", VALUE_MEASURE, (
        From(("mail received and sent by households",), ("Non-Household to Household",), before=2025),
        From(("total domestic mail flows",), ("Non-household",), ("Received By: | Household",), HH_BILLIONS))),
    Link(FLOWS_HH_25, "Household to Non-Household", VALUE_MEASURE, (
        From(("mail received and sent by households",), ("Household to Non-Household",), before=2025),
        From(("total domestic mail flows",), ("Household",), ("Received By: | Non-household",), HH_BILLIONS))),
    # -- Mail by class, per household (FY2024 A-15 to A-21, FY2025 A-17 to A-19: the "All Households" row) -----------------
    Link(FCM_RECEIVED, ALL, VALUE_MEASURE, (_e1(_FCM, "Received"),)),
    Link(FCM_SENT, ALL, VALUE_MEASURE, (_e1(_FCM, "Sent"),)),
    Link(MM_COMMERCIAL, ALL, VALUE_MEASURE, (_e1(_MM_REGULAR, "Received"),)),
    Link(MM_NONPROFIT, ALL, VALUE_MEASURE, (_e1(_MM_NONPROFIT, "Received"),)),
    Link(PERIODICALS_RECEIVED, ALL, VALUE_MEASURE, (_e1(("Periodicals",), "Received"),)),
    Link(PACKAGES_RECEIVED, ALL, VALUE_MEASURE, (_e1(_PACKAGES, "Received"),)),
    Link(PACKAGES_SENT, ALL, VALUE_MEASURE, (_e1(_PACKAGES, "Sent"),)),
    Link(PACKAGE_VOLUMES, "Received", VALUE_MEASURE, (From((PACKAGES_RECEIVED,), (ALL,), before=2025), _e1(_PACKAGES, "Received"))),
    Link(PACKAGE_VOLUMES, "Sent", VALUE_MEASURE, (From((PACKAGES_SENT,), (ALL,), before=2025), _e1(_PACKAGES, "Sent"))),
    # -- Mail by purpose (E.2), per household --------------------------------------------------------------------------------
    *(Link(MARKET, row, VALUE_MEASURE, (From(_MARKET_OLD, old, convert=HH_BILLIONS),)) for row, old in (
        ("Advertising", ("Advertising", "Advertising*")), ("Transactions", ("Transactions",)), ("Correspondence", ("Correspondence",)),
        ("Packages", ("Packages",)), ("Periodicals", ("Periodicals",)), ("Other", ("Unclassified",)),
        ("Other › Total", ("Unclassified › Total", "Total")))),
    # -- Correspondence by mail flow (Table 3.2), per household ----------------------------------------------------------
    *(Link(CORRESPONDENCE_FLOW, row, VALUE_MEASURE, (From(_SECTOR_OLD, old, _SECTOR_MEASURES, HH_MILLIONS),)) for row, old in (
        ("Household to household", ("Sector › Household to household", "Sector › HH to HH")),
        ("Household to non-household", ("Sector › Household to non-household", "Sector › HH to NHH")),
        ("Non-household to household", ("Sector › Non-household to household", "Sector › NHH to HH")))),
    Link(CORRESPONDENCE_FLOW, "Total", VALUE_MEASURE, (
        From((CORRESPONDENCE_FLOW,), ("Household to non-household › Total",), before=2025),
        From(_SECTOR_OLD, ("Household to non-household › Total", "HH to NHH › Total"), _SECTOR_MEASURES, HH_MILLIONS))),
    # -- Transaction mail (Table 4.1), per household -------------------------------------------------------------------
    *(Link(TRANSACTIONS, row, VALUE_MEASURE, (From(_TRANSACTIONS_OLD, old, ("Volume (Millions of Pieces)",), HH_MILLIONS),)) for row, old in (
        ("Received › Bills", ("Business › Bills",)), ("Received › Statements", ("Business › Statements",)),
        ("Sent › Payments", ("Business › Bill Payments",)), ("Sent › Donations", ("Social/Charitable › Donations",)))),
    # -- Bills received by industry (FY2025 Table 4.3; FY2024 A-5 every year), per household --------------------------
    *(Link(INDUSTRY_25, row, VALUE_MEASURE, ((From(INDUSTRY_24, new24, before=2025),) if new24 else ())
           + (From(_INDUSTRY_OLD, old, _INDUSTRY_MEASURES, HH_MILLIONS),)) for row, new24, old in (
        ("Financial › Credit card", ("Credit Card",), ("Financial › Credit Card",)),
        ("Service › Medical", ("Medical and Other Professional",), ("Service › Medical and Other Professional",)),
        ("Financial › Insurance Company", ("Insurance Company1", "Insurance Company"), ("Financial › Insurance Company",)),
        ("Financial › Bank, S&L, Credit Union", ("Bank, S&L, Credit Union",), ("Financial › Bank, S&L, Credit Union",)),
        ("Service › Government", ("Government",), ("Service › Government",)),
        ("Financial › Real Estate/Mortgage", (), ("Financial › Real Estate/Mortgage", "Financial › Real estate/Mortgage")),
        ("Service › Utility/Phone/Internet Provider", ("Utility Company",), ("Service › Utility Company", "Service › Utility")),
        ("Total - All Industries", ("Total Bills and Statements",), ("Total - All Industries", "Other › Total - All Industries")))),
    # -- How bills are paid: the FY2025 groups (Table 4.6) ---------------------------------------------------------------
    Link(BILL_SHARES, "Mail", BILL_SHARES_MEASURE, (
        From((BILLS_PAID,), ("Mail",), before=2025), From(_BILLS_VS, ("Mail",), ("Share of Bills Paid",)),
        From(_BILLS_OLD, _aliases("Mail", _BILL_PREFIXES), _BILL_MEASURES))),
    Link(BILL_SHARES, "Electronic", BILL_SHARES_MEASURE, (
        From((BILLS_PAID,), ("Electronic (including Internet)",), before=2025),
        From(_BILLS_VS, ("Total Electronic",), ("Share of Bills Paid",)),
        Sum(tuple(From(_BILLS_OLD, _aliases(label, _BILL_PREFIXES), _BILL_MEASURES) for label in (
            "Internet using a Computer", "Internet using Mobile Phone", "Auto Deduction from Bank", "Credit Card"))),
    ), note="Electronic payments are the online methods plus automatic bank deductions and automatic credit card charges."),
    Link(BILL_SHARES, "In-Person or Telephone", BILL_SHARES_MEASURE, (
        Sum((From((BILLS_PAID,), ("In Person",), before=2025), From((BILLS_PAID,), ("Phone",), before=2025))),
        Sum((From(_BILLS_VS, ("In-person",), ("Share of Bills Paid",)), From(_BILLS_VS, ("Telephone",), ("Share of Bills Paid",)))),
        Sum((From(_BILLS_OLD, _aliases("In Person", _BILL_PREFIXES), _BILL_MEASURES),
             From(_BILLS_OLD, _aliases("Telephone", _BILL_PREFIXES), _BILL_MEASURES))))),
    # -- How bills are paid: the detailed methods (FY2024 A-6), renamed from the old table ---------------------------------
    *(Link(BILLS_PAID, new, VALUE_MEASURE, (From(_BILLS_OLD, _aliases(old, _BILL_PREFIXES), _BILL_MEASURES),)) for new, old in (
        ("Mail", "Mail"), ("Automatic Deduction or Debit Charge", "Auto Deduction from Bank"), ("Computer", "Internet using a Computer"),
        ("Mobile", "Internet using Mobile Phone"), ("Other Internet", "Internet using Other Device"), ("In Person", "In Person"),
        ("Phone", "Telephone"), ("Automatic Credit Charge", "Credit Card"))),
    # -- Households using each payment method: FY2025 A-10 (year in the heading), FY2024 A-7 ----------------------------
    Link(HOUSEHOLD_METHODS_25, "All Households › Mail", "All Households", (
        From((HOUSEHOLD_METHODS,), ("Mail",), before=2025), From(_HOUSEHOLDS_OLD, _aliases("Mail", _BILL_PREFIXES), _BILL_MEASURES))),
    Link(HOUSEHOLD_METHODS_25, "All Households › Electronic1", "All Households", (
        From((HOUSEHOLD_METHODS,), ("Electronic (including Internet)",), before=2025),)),
    *(Link(HOUSEHOLD_METHODS, new, VALUE_MEASURE, (From(_HOUSEHOLDS_OLD, _aliases(old, _BILL_PREFIXES), _BILL_MEASURES),)) for new, old in (
        ("Mail", "Mail"), ("Automatic Deduction or Debit Charge", "Auto Deduction from Bank Account"), ("Computer", "Internet using a Computer"),
        ("Mobile", "Internet using Mobile Phone"), ("Other Internet", "Internet using Other Device"), ("In Person", "In Person"),
        ("Phone", "Telephone"), ("Automatic Credit Charge", "Credit Card"))),
    # -- Advertising by mail class (Table 5.1; FY2024 A-10 every year), per household per year ---------------------------
    *(Link(_ADVERT_KEY, row, VALUE_MEASURE, ((From(("advertising by type",), a10, before=2025),) if a10 else ())
           + (From((_ADVERT_KEY,), billions, _ADVERT_BILLIONS, HH_BILLIONS),) + ((From(_ADVERT_WEEKLY, weekly, _ADVERT_WEEK_MEASURES, WEEK),) if weekly else ()))
      for row, a10, billions, weekly in (
        ("Total Advertising", ("Total Advertising",), ("Total Advertising",), ("Total Advertising",)),
        ("Marketing Mail Advertising", ("Marketing Mail Advertising",), ("Marketing Mail", "Standard Mail"), ("Marketing Mail", "Standard Mail")),
        ("Marketing Mail Advertising › Commercial", ("Marketing Mail Advertising › Regular",),
         ("Marketing Mail › Regular and ECR", "Standard Mail › Regular and ECR"), ("Marketing Mail › Regular and ECR", "Standard Mail › Regular and ECR")),
        ("Marketing Mail Advertising › Nonprofit", ("Marketing Mail Advertising › Nonprofit",),
         ("Marketing Mail › Nonprofit", "Standard Mail › Nonprofit"), ("Marketing Mail › Nonprofit", "Standard Mail › Nonprofit")),
        ("First-Class Mail Advertising", ("First-Class Mail Advertising",), ("First-Class Advertising",), ("First-Class Advertising",)),
        ("First-Class Mail Advertising › Advertising-Only", ("First-Class Mail Advertising › Advertising-Only",),
         ("First-Class Advertising › Advertising Only",), ("First-Class Advertising › Advertising Only",)),
        ("First-Class Mail Advertising › Secondary Advertising", ("First-Class Mail Advertising › Secondary Advertising",),
         ("First-Class Advertising › Secondary Advertising",), ("First-Class Advertising › Secondary Advertising",)),
        ("Other › Unaddressed Mail", ("Other › Unaddressed Mail",), ("Unaddressed Mail",), ("Unaddressed Mail",)))),
    # -- Advertising by sender (FY2025 A-12 / A-13; FY2024 A-11 / A-13 with the year in the heading). Not "Social", which
    #    FY2025 widened (its 2015 and 2020 figures are twice the older reports'), nor the merchants' share (off by up to 12%).
    *(Link(SENDER, f"First-Class Ads1 › {new}", "First-Class Ads1", (
        From((SENDER,), (f"First-Class Ads* › {old}",), ("First-Class Ads*",), before=2025),
        From(_SENDER_MILLIONS, (f"First-Class Ads 1 › {old}",), convert=HH_MILLIONS))) for new, old in (
        ("Financial", "Financial"), ("Merchants", "Merchants"), ("Services", "Services"), ("Total", "Total"))),
    *(Link(SENDER_SHARES, f"First-Class Ads1 › {new}", "First-Class Ads1", (
        From((SENDER_SHARES,), (f"First-Class Ads* › {old}",), ("First-Class Ads*",), before=2025),
        From(_SENDER_SHARES, (f"First-Class Ads 1 › {old}",)))) for new, old in (
        ("Financial", "Financial"), ("Services", "Services"))),
    # -- Periodicals by type (Table 6.1), per household -------------------------------------------------------------------
    *(Link(PERIODICAL_TYPE, row, VALUE_MEASURE, (From(_PERIODICAL_TYPE_OLD, old, _PERIODICAL_TYPE_MEASURES, HH_BILLIONS),)) for row, old in (
        ("Total Periodicals", ("Unclassified › Total Periodicals", "Total Periodicals")), ("Magazines", ("Magazines",)),
        ("Newspapers", ("Newspapers", "Newspaper")), ("Newsletters", ("Newsletters", "Newsletter")))),
    Link(PERIODICAL_TYPE, "Other", VALUE_MEASURE, (
        Sum((From((PERIODICAL_TYPE,), ("Newsletters",), before=2025), From((PERIODICAL_TYPE,), ("Unclassified",), before=2025))),)),
    # -- Online shopping (FY2024 A-9, year in the heading): the old table, up to FY2018 (later layouts can't be read) -------
    *(Link(PURCHASES, f"All Households › {new}", "All Households", (From(_PURCHASES_OLD, (f"All Households › {old}",), before=2019),))
      for new, old in (("None", "None"), ("1", "1"), ("2", "2"), ("3 - 5", "3-5"), ("6 - 10", "6-10"), ("More than 10", "More than 10"))),
    # -- FY2024 tables the FY2025 report retitled or relabelled (same numbers) -------------------------------------------
    *_renames("total household correspondence volumes", VALUE_MEASURE, (("Received", "Received"), ("Sent", "Sent"), ("Total", "Total")),
              ("total postal service correspondence volumes",), (VALUE_MEASURE,)),
    *_renames("volumes of marketing mail and first class ads by industry", VALUE_MEASURE,
              ((r, r) for r in ("Merchants", "Services", "Social", "All Other", "Financial")),
              ("volumes of marketing and first class ads by industry",), (VALUE_MEASURE,)),
    *_renames("advertising mail received by age of householder", VALUE_MEASURE, ((ALL, "55 and Over › All Households"),),
              ("advertising mail received by age of household head",), (VALUE_MEASURE,)),
    *_renames("households that received any periodicals during their survey week", VALUE_MEASURE, (
        ("Share of Households that Received any Periodicals", "Share of Households that Receive any Periodicals"),
        ("Annual Volume per Household that Received Periodicals", "Annual Volume per Household that Receives Periodicals")),
              ("households that receive periodicals",), (VALUE_MEASURE,)),
    *_renames("periodicals received by msa classification", VALUE_MEASURE, (("Large MSA", "Largest MSA"),),
              ("periodicals received by msa classification",), (VALUE_MEASURE,)),
    *_renames("packages received by msa classification", VALUE_MEASURE, (("Large MSA", "Largest MSA"), ("Other MSA", "Other MSAs"), ("Non-MSA", "Non-MSAs")),
              ("packages received by msa classification",), (VALUE_MEASURE,)),
    *_renames("household correspondence mail received by contents", VALUE_MEASURE, (
        ("Tax-related correspondence", "Tax Related"), ("Notice/announcement/invitation", "Notice/Announcement/Business Invitation"),
        ("Other Correspondence", "Other Correspondence Received")), ("household correspondence mail received by contents",), (VALUE_MEASURE,)),
    *_renames("household correspondence mail sent by contents", VALUE_MEASURE, (("Other Correspondence", "Other Correspondence Sent"),),
              ("household correspondence mail sent by contents",), (VALUE_MEASURE,)),
    Link("household correspondence mail sent by contents", "Greeting/holiday/birthday card", VALUE_MEASURE, (
        Sum((From(("household correspondence mail sent by contents",), ("Holiday/Seasons Greeting card",), before=2025),
             From(("household correspondence mail sent by contents",), ("Other Greeting card",), before=2025))),)),
    *_renames("total mail flows", "Received By: | Household", (("Household", "Household"), ("Non-Household", "Non-Household")),
              ("total domestic mail flows",), ("Received By: | Household",)),
    *_renames("total mail flows", "Received By: | Non-Household", (("Household", "Household"), ("Non-Household", "Non-Household")),
              ("total domestic mail flows",), ("Received By: | Non-Household",)),
    *(link for measure in ("Received", "Sent", "Share of total mail", "Share of households") for link in _renames(
        "age of householder and mail volume", measure, (("Under 35", "18 to 34"), ("35 to 44", "35-44"), ("45 to 54", "45-54"), ("55 to 64", "55-64")),
        ("age of household head and mail volume",), (measure,))),
    *(link for measure in ("Share of total mail", "Share of households") for link in _renames(
        "age of householder and mail volume shares", measure, (("Under 35", "18 to 34"), ("35-44", "35-44"), ("45-54", "45-54"), ("55-64", "55-64")),
        ("age of household head and mail volume shares",), (measure,))),
    *(link for measure in ("Received", "Sent", "Share of total mail", "Share of households") for link in _renames(
        "education of householder and mail volume", measure, ((r, r) for r in (
            "College Graduate", "High School Graduate", "Some College or Technical School Graduate", "Up to 12th Grade (No Diploma)")),
        ("education of household head and mail volume",), (measure,))),
    *(link for measure in ("Received", "Sent", "Share of total mail", "Share of households") for link in _renames(
        "msa classification and mail volume", measure, (("Large MSA", "Largest MSA"),), ("msa classification and mail volume",), (measure,))),
    *_renames("reasons for receiving bills and statements by mail fy2025", "Percent of Households", (
        ("Record keeping", "Record Keeping"), ("Convenience (ease of use/saves time)", "Convenience (Ease of use/Saves time)"),
        ("Security/Privacy", "Security/Privacy"), ("I have always done it this way", "I have always done it this way"),
        ("Company only sends bills by mail (or does not send them electronically)",
         "Company only sends bills or statements by mail (or does not send them online)"),
        ("I have not set things up to receive bills or statements electronically", "Have not set things up to receive bills or statements online")),
              ("reasons for receiving bills and statements by mail",), ("Percent of Households",)),
    *_renames("reasons for paying bills by mail by households that pay bills by mail fy2025", "Percent of Households", (
        ("Record keeping", "Record Keeping"), ("Convenience (ease of use/saves time)", "Convenience (Ease of use/Saves time)"),
        ("Security/Privacy", "Security/Privacy"), ("I have always done it this way", "I have always done it this way"),
        ("Biller prefers/requires payment by mail", "Biller prefers/requires payment by mail"),
        ("I have not set things up to pay electronically", "Have not set things up to pay electronically")),
              ("reasons for paying bills by mail by households that pay bills by mail",), ("Percent of Households",)),
)


# -- building the linked rows -------------------------------------------------------------------------------------------

LINK_COLUMNS = {
    "table_id": pl.Utf8, "report_id": pl.Utf8, "fiscal_year": pl.Int32, "row_idx": pl.Int32, "col_idx": pl.Int32, "row_group": pl.Utf8,
    "row_label": pl.Utf8, "row_level": pl.Int32, "column_label": pl.Utf8, "column_group": pl.Utf8, "period_year": pl.Int32,
    "raw_text": pl.Utf8, "value": pl.Float64, "unit": pl.Utf8, "change_id": pl.Utf8, "data_year": pl.Int32, "table_number": pl.Utf8,
    "title": pl.Utf8, "units": pl.Utf8, "title_key": pl.Utf8,
    "link_kind": pl.Utf8,       # SAME, HH_BILLIONS, HH_MILLIONS, WEEK, "sum" or "year"
    "link_how": pl.Utf8,        # one plain sentence: how the value was carried over
    "link_value": pl.Float64,   # the number as printed (for a sum: the first part)
    "link_units": pl.Utf8,      # the printed table's units
    "link_from": pl.Utf8,       # the printed table's title and row
    "link_hh_report": pl.Utf8, "link_hh_table": pl.Utf8,   # the household count used (report, table id), if any
}
HIDDEN_COLUMNS = {"table_id": pl.Utf8, "row_idx": pl.Int32, "col_idx": pl.Int32}
ROW_BASE = 100_000  # linked rows' row_idx starts here (printed rows are numbered from 0), so they sort after printed ones


@dataclass
class Build:
    """The linked rows for one data version, the cells they replace, and what each link found."""
    rows: pl.DataFrame
    hidden: pl.DataFrame
    households: dict[int, Households] = field(default_factory=dict)
    found: dict[int, list[int]] = field(default_factory=dict)  # LINKS index -> years linked
    repaired: int = 0                                         # cells whose year was read from the heading

    @property
    def empty(self) -> bool:
        """Whether nothing was linked (mock data, or a database without the newer reports)."""
        return self.rows.is_empty()


def empty_build() -> Build:
    """No links (the relations still exist, so the linked queries run)."""
    return Build(pl.DataFrame(schema=LINK_COLUMNS), pl.DataFrame(schema=HIDDEN_COLUMNS))


def fmt(value: Optional[float]) -> str:
    """A number as the reports print it: thousands separated, at most two decimals, no trailing zeros."""
    if value is None:
        return ""
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _pick(cells: pl.DataFrame, src: From) -> dict[int, dict]:
    """{year: the chosen printed cell} for one source: the newest report first, then the earlier alias."""
    if cells.is_empty():
        return {}
    df = cells.filter(pl.col("title_key").is_in(src.title_keys) & pl.col("series").is_in(src.rows)
                      & pl.col("measure").is_in(src.measures) & (pl.col("fiscal_year") < src.before))
    if df.is_empty():
        return {}
    order = {"series": {r: i for i, r in enumerate(src.rows)}, "measure": {m: i for i, m in enumerate(src.measures)},
             "title_key": {k: i for i, k in enumerate(src.title_keys)}}
    df = df.with_columns(*(pl.col(c).replace_strict(m, return_dtype=pl.Int32).alias(f"_{c}") for c, m in order.items()))
    df = df.sort(["data_year", "fiscal_year", "_series", "_measure", "_title_key", "table_id"],
                 descending=[False, True, False, False, False, False])
    return {r["data_year"]: r for r in df.unique("data_year", keep="first", maintain_order=True).iter_rows(named=True)}


def _convert(src: From, cell: dict, hh: dict[int, Households]) -> Optional[tuple[float, str, Optional[Households]]]:
    """(value in the new layout, how it was worked out, the household count used) for one printed cell; None if it can't be."""
    value, year = float(cell["value"]), int(cell["data_year"])
    where = f"{cell['report_id']} Table {cell['table_number']}"
    if src.convert == SAME:
        return value, f"Printed as {fmt(value)} in {where} (“{cell['series']}”).", None
    if src.convert == WEEK:
        out = round(value * 52, 1)
        return out, f"{fmt(value)} a week in {where} × 52 weeks = {fmt(out)} a year.", None
    count = hh.get(year)
    if count is None or not count.millions:
        return None
    if src.convert == HH_BILLIONS:
        out = round(value * 1000 / count.millions, 1)
        return out, (f"{fmt(value)} billion pieces in {where} ÷ {fmt(count.millions)} million households ({count.short}) "
                     f"= {fmt(out)} per household."), count
    out = round(value / count.millions, 1)
    return out, (f"{fmt(value)} million pieces in {where} ÷ {fmt(count.millions)} million households ({count.short}) "
                 f"= {fmt(out)} per household."), count


def _source_points(cells: pl.DataFrame, src: Source, hh: dict[int, Households]) -> dict[int, dict]:
    """{year: point} for one source: value (new layout), how, the printed cell (`cell`), the household count, and the kind."""
    if isinstance(src, From):
        out = {}
        for year, cell in _pick(cells, src).items():
            converted = _convert(src, cell, hh)
            if converted:
                out[year] = {"value": converted[0], "how": converted[1], "cell": cell, "hh": converted[2], "kind": src.convert,
                             "fiscal_year": cell["fiscal_year"]}
        return out
    parts = [_source_points(cells, p, hh) for p in src.parts]
    years = set.intersection(*(set(p) for p in parts)) if parts else set()
    out = {}
    for year in sorted(years):
        points = [p[year] for p in parts]
        total = round(sum(p["value"] for p in points), 1)
        terms = " + ".join(f"{fmt(p['value'])} (“{p['cell']['series']}”)" for p in points)
        out[year] = {"value": total, "how": f"Added up from {points[0]['cell']['report_id']} Table {points[0]['cell']['table_number']}: "
                     f"{terms} = {fmt(total)}.", "cell": points[0]["cell"], "hh": None, "kind": "sum",
                     "fiscal_year": max(p["fiscal_year"] for p in points)}
    return out


def _split(row: str) -> tuple[Optional[str], str]:
    group, sep, label = row.partition(" › ")
    return (group, label) if sep else (None, row)


def build(repo: AnalyticsRepository, links: tuple[Link, ...] = LINKS) -> Build:
    """The linked rows and hidden cells for the data `repo` serves (see the module docstring)."""
    out = empty_build()
    hh = households(repo)
    out.households = hh
    records, hidden = [], []
    # Years read back out of the redesigned reports' column headings.
    for r in repo.get_heading_year_cells(REPAIR_FROM).iter_rows(named=True):
        repaired = repair_year(r["column_group"], r["period_year"], r["fiscal_year"])
        if not repaired:
            continue
        measure, year = repaired
        hidden.append({"table_id": r["table_id"], "row_idx": r["row_idx"], "col_idx": r["col_idx"]})
        records.append({**{k: r.get(k) for k in LINK_COLUMNS if k in r}, "column_group": measure, "period_year": year, "data_year": year,
                        "link_kind": "year", "link_how": f"Printed in {r['report_id']} Table {r['table_number']} under the heading "
                        f"“{r['column_group']}”: the year is read from the heading.", "link_value": r["value"], "link_units": r["units"],
                        "link_from": f"{r['title']} — {r['row_label']}"})
    out.repaired = len(hidden)
    # Older series carried into the newer tables.
    keys = sorted({k for link in links for src in link.sources for f in (src.parts if isinstance(src, Sum) else (src,)) for k in f.title_keys})
    cells = repo.get_link_cells(keys, max(REPAIR_FROM + 1, 2026))
    if not cells.is_empty():
        repaired_measures = [repair_year(g, p, fy) for g, p, fy in zip(cells["measure"], cells["period_year"], cells["fiscal_year"])]
        cells = cells.with_columns(
            pl.Series("measure", [m[0] if m else g for m, g in zip(repaired_measures, cells["measure"])], dtype=pl.Utf8),
            pl.Series("data_year", [m[1] if m else y for m, y in zip(repaired_measures, cells["data_year"])], dtype=pl.Int32))
    titles = {r["title_key"]: r for r in repo.get_newest_titles(sorted({link.title_key for link in links})).iter_rows(named=True)}
    for n, link in enumerate(links):
        target = titles.get(link.title_key)
        if target is None:  # the newer table isn't in this data (mock data, an older database)
            continue
        chosen: dict[int, dict] = {}
        for rank, src in enumerate(link.sources):
            for year, point in _source_points(cells, src, hh).items():
                best = chosen.get(year)
                if best is None or point["fiscal_year"] > best["fiscal_year"]:
                    chosen[year] = point
        group, label = _split(link.row)
        out.found[n] = sorted(chosen)
        for year, p in sorted(chosen.items()):
            cell, count = p["cell"], p["hh"]
            records.append({
                "table_id": cell["table_id"], "report_id": cell["report_id"], "fiscal_year": cell["fiscal_year"], "row_idx": ROW_BASE + n,
                "col_idx": year, "row_group": group, "row_label": label, "row_level": None, "column_label": str(year),
                "column_group": None if link.measure == VALUE_MEASURE else link.measure, "period_year": year,
                "raw_text": fmt(p["value"]), "value": p["value"], "unit": None, "change_id": None, "data_year": year,
                "table_number": cell["table_number"], "title": target["title"], "units": target["units"], "title_key": link.title_key,
                "link_kind": p["kind"], "link_how": p["how"], "link_value": float(cell["value"]), "link_units": cell.get("units"),
                "link_from": f"{cell['title_key']} — {cell['series']}",
                "link_hh_report": count.report_id if count else None, "link_hh_table": count.table_id if count else None,
            })
    if records:
        out.rows = pl.DataFrame(records, schema=LINK_COLUMNS, strict=False)
    if hidden:
        out.hidden = pl.DataFrame(hidden, schema=HIDDEN_COLUMNS, strict=False)
    return out


# -- the plain-language explanation shown beside linked numbers (Topics graphs, Dashboard, Trends) -----------------------

WARNING = ("Some of these numbers were carried over from older tables: the FY2024 and FY2025 reports renamed many tables and "
           "now print most figures per household per year, so earlier years were matched to the new tables and, where needed, "
           "converted. This was done automatically and the converted figures may not match exactly what the reports would have "
           "printed.")

EXPLAINED = (
    ("Why some numbers were converted",
     "The FY2024 report redesigned the Household Diary Study, and FY2025 (renamed the Household Mail Survey) changed it again. "
     "Tables were renamed, rows and columns relabelled, and most volumes are now printed per household per year instead of as "
     "national totals in billions of pieces, or per household per week. Without joining them up, every series would stop in 2023 "
     "under its old name and start again in 2024 under a new one."),
    ("How the older years were matched",
     "For each series the newest reports print, the dashboard lists where earlier reports printed the same thing. A renamed "
     "table, row or column is used as printed. Where the new report merged categories (for example \"Electronic\" bill payments), "
     "the older categories are added up. Each match was checked against the years both reports printed, and kept only where "
     "they agree."),
    ("How totals were turned into per-household figures",
     "A national total is divided by the number of U.S. households that year: billions of pieces × 1,000 ÷ millions of "
     "households gives pieces per household. The household count is the one the reports themselves print: the \"Total "
     "Households\" row of the table on households by type of internet access (the sum of its broadband, dial-up, other and "
     "no-access groups) for 2005 to 2023, and the U.S. household totals in FY2024 Table 1.4 and FY2025 Table 1.3. For years no "
     "report printed one (before 2005, 2011 and 2021), the U.S. Census Bureau's count is used (Current Population Survey, "
     "Table HH-1); the reports' own counts are these same Census figures. A weekly figure is multiplied by 52."),
    ("When two reports disagree",
     "Reports reprint earlier years, sometimes with different numbers. The newest report's number is always used, and every "
     "year where a newer report changed an older number is listed on the Data Quality page's Revisions tab. FY2025, a new "
     "survey, restated 2015 and 2020 for many series, often by several percent."),
    ("Checking a number",
     "Every carried-over number keeps a link to the table and page it was printed on, and the \"Printed and converted\" "
     "tables show the printed number beside the value used and how it was worked out. The printed tables themselves (the "
     "As printed tab on Trends, and the PDFs) are never changed."),
)


def targets(links: tuple[Link, ...] = LINKS) -> set[str]:
    """The newer tables' title_keys that older series are carried into."""
    return {link.title_key for link in links}


# -- revisions: where a newer report changed an older report's number ---------------------------------------------------

def _decimals(text: Optional[str]) -> int:
    m = re.search(r"\.(\d+)", text or "")
    return len(m.group(1)) if m else 0


def revisions(repo: AnalyticsRepository, since: Optional[int] = None) -> pl.DataFrame:
    """Every value a newer report changed (`AnalyticsRepository.get_revisions`), with `change` (newer minus older), `pct` (as
    a percentage of the older), `rounding` (True when the gap is no bigger than rounding: `within_rounding`) and `linked` (either value was
    carried over from an older table, so its title or units differ from what that report printed)."""
    df = repo.get_revisions(since)
    if df.is_empty():
        return df.with_columns(pl.lit(None, pl.Float64).alias("change"), pl.lit(None, pl.Float64).alias("pct"),
                               pl.lit(None, pl.Boolean).alias("rounding"), pl.lit(None, pl.Boolean).alias("linked"))
    rounding = [within_rounding(o, n, orr, nr, oh or nh) for o, n, orr, nr, oh, nh in
                zip(df["old_value"], df["new_value"], df["old_raw"], df["new_raw"], df["old_how"], df["new_how"])]
    return df.with_columns(
        (pl.col("new_value") - pl.col("old_value")).alias("change"),
        pl.when(pl.col("old_value") != 0).then((pl.col("new_value") - pl.col("old_value")) / pl.col("old_value").abs() * 100).alias("pct"),
        pl.Series("rounding", rounding, dtype=pl.Boolean),
        (pl.col("new_how").is_not_null() | pl.col("old_how").is_not_null()).alias("linked"),
    )


CONVERTED_TOLERANCE = 1.5  # percent: a converted value rests on two rounded numbers (the total, the household count)


def within_rounding(old: float, new: float, old_raw: Optional[str], new_raw: Optional[str], how: Optional[str] = None) -> bool:
    """Whether two printings of a number differ by no more than rounding: one step of the less precise printing (19 against
    20, 3.4 against 3.5), or, when one was converted (divided by households or × 52), CONVERTED_TOLERANCE percent."""
    if abs(old - new) <= 10.0 ** -min(_decimals(old_raw), _decimals(new_raw)) * 1.0001:
        return True
    converted = bool(how) and ("million households" in how or "× 52" in how)
    return converted and old != 0 and abs(new - old) / abs(old) * 100 <= CONVERTED_TOLERANCE


# -- checking a newly extracted report (models/report_import.py) -----------------------------------------------------------

RENAME_SIMILARITY = 0.72  # how alike two normalised titles must be to suggest a newly titled table is an old one renamed
EXAMPLES = 6              # revisions quoted in the reviewer's message


def import_checks(repo: AnalyticsRepository, result: dict) -> tuple[list[dict], dict]:
    """Flags for a report the extractor just read (`report_import.extract` output), before anyone approves it:

    - revisions: years the new report prints that earlier reports (or linked tables) also printed, with a different number
      beyond rounding. Its numbers will replace the older ones everywhere, so the reviewer is told how many and shown examples.
    - possible renames: tables whose title no published table has, but which closely resemble one, and aren't linked here,
      so their history would stop at the old title's last year until someone adds a link to LINKS.

    Returns (problems as {"message", "blocking": False} for the change request, a summary dict for the request's operation).
    """
    import difflib

    report = result.get("report") or {}
    fiscal_year = int(report.get("fiscal_year") or 0)
    tables = {t["table_id"]: t for t in result.get("tables") or []}
    keys = sorted({t.get("title_key") for t in tables.values() if t.get("title_key")})
    points = repo.get_latest_points(keys, fiscal_year) if keys and fiscal_year else pl.DataFrame()
    known = {(r["title_key"], r["series"], r["measure"], r["data_year"]): r for r in points.iter_rows(named=True)} if not points.is_empty() else {}
    found = []
    for v in result.get("values") or []:
        t = tables.get(v.get("table_id"))
        if v.get("value") is None or not t or not t.get("title_key") or not v.get("row_label"):
            continue
        measure, year = v.get("column_group") or VALUE_MEASURE, v.get("period_year") or fiscal_year
        repaired = repair_year(v.get("column_group"), v.get("period_year"), fiscal_year)
        if repaired:
            measure, year = repaired
        series = v["row_label"] if not v.get("row_group") else f"{v['row_group']} › {v['row_label']}"
        old = known.get((t["title_key"], series, measure, year))
        if old is None or old["value"] == v["value"]:
            continue
        if within_rounding(old["value"], v["value"], old["raw_text"], v.get("raw_text"), old.get("link_how")):
            continue
        found.append((t, series, measure, year, v["value"], old))
    problems = []
    if found:
        examples = "; ".join(f"Table {t['table_number']} {series} ({measure}) {year}: {fmt(new)} here, {fmt(old['value'])} in "
                             f"{old['report_id']} Table {old['table_number']}" for t, series, measure, year, new, old in found[:EXAMPLES])
        problems.append({"message": f"This report prints a different number for {len(found):,} year(s) that earlier reports also printed "
                                    f"(for example: {examples}). Once approved, its numbers replace the older ones everywhere; "
                                    "every change will be listed on Data Quality → Revisions. Check the largest against both PDFs.",
                         "blocking": False})
    catalog = repo.get_title_catalog()
    published = dict(zip(catalog["title_key"].to_list(), catalog["last_year"].to_list())) if not catalog.is_empty() else {}
    linked = targets() | {k for link in LINKS for src in link.sources for f in (src.parts if isinstance(src, Sum) else (src,)) for k in f.title_keys}
    renamed = []
    for t in tables.values():
        key = t.get("title_key")
        if not key or key in published or key in linked:
            continue
        match = difflib.get_close_matches(key, list(published), n=1, cutoff=RENAME_SIMILARITY)
        if match:
            renamed.append({"table_number": t["table_number"], "title": t.get("title") or key, "like": match[0], "last": published[match[0]]})
    if renamed:
        listed = "; ".join(f"Table {r['table_number']} “{r['title']}” looks like “{r['like']}” (last printed FY{r['last']})" for r in renamed[:EXAMPLES])
        problems.append({"message": f"{len(renamed)} table(s) have a title no published table has, but look like an older table renamed: "
                                    f"{listed}. Unless a link is added (models/table_links.py), their years won't join the older "
                                    "table's history.", "blocking": False})
    return problems, {"revisions": len(found), "renamed": renamed}


def kind_label(how: Optional[str]) -> str:
    """A few words for how a value was carried over (from its `link_how` sentence), for narrow tables: "" when printed as is."""
    text = how or ""
    if not text:
        return ""
    if "million households" in text:
        return "Converted: ÷ households"
    if "× 52" in text:
        return "Converted: weekly × 52"
    if text.startswith("Added up"):
        return "Older categories added up"
    if "heading" in text:
        return "Year read from heading"
    return "Renamed table or row"
