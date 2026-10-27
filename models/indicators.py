"""Curated indicators for the Topics pages: the long-running series, stitched and named in plain English.

The raw tables keep every number as printed (the analyst pages read those). An
indicator picks one meaning out of them, say "share of bills paid by mail", and
lists every place that meaning was printed: the table titles it ran under, the
column names and the row names, which drift between editions ("Standard Mail"
became "Marketing Mail" in 2017; FY2025 retitled E.1 "...in FY2025"). Each year
takes the newest report's value, the same rule as Compare Across Years.

Pure definitions plus one loader; the SQL is `AnalyticsRepository.get_stitched_series`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import polars as pl

from models.repository import VALUE_MEASURE, AnalyticsRepository, HdsFilters

SEP = " › "


def aliases(label: str, prefixes: tuple[str, ...] = ("",), suffixes: tuple[str, ...] = ("",)) -> tuple[str, ...]:
    """Every prefix + label + suffix combination: the row names one line was printed under."""
    return tuple(f"{p}{label}{s}" for p in prefixes for s in suffixes)


@dataclass(frozen=True)
class Line:
    name: str
    rows: tuple[str, ...]
    measures: tuple[str, ...] = (VALUE_MEASURE,)
    complement: bool = False  # show 100 minus the printed share ("made a purchase" from "made none")


@dataclass(frozen=True)
class Indicator:
    id: str
    topic: str
    title: str
    question: str                   # one plain sentence: what the chart answers
    unit: str                       # axis title
    title_keys: tuple[str, ...]
    lines: tuple[Line, ...]
    percent: bool = False
    note: str = ""                  # caveat shown on the indicator's page
    measures: tuple[str, ...] = field(default=(VALUE_MEASURE,))


# Topics in reading order, with a one-line summary.
TOPICS = {
    "Mail volume": "How much mail moves through America's households, and what kind.",
    "Correspondence": "Letters, cards and invitations people send each other.",
    "Bills & payments": "How households receive bills and choose to pay them.",
    "Advertising": "Marketing mail: how much arrives and what households do with it.",
    "Periodicals": "Magazines, newspapers and newsletters delivered by mail.",
    "Packages": "Parcels households receive through the Postal Service.",
    "Households & technology": "Internet access and online shopping, the forces reshaping mail.",
}

_BILL_PREFIXES = ("Method › ", "", "Account › ", "Years 2000 - 2016 (Recruitment Data) › ")
_NET_PREFIXES = ("", "Type of Access › ")
_NET_SUFFIXES = ("", " N/A N/A N/A N/A")
_E1 = ("mail received and sent by households", "mail received and sent by households in fy2025", "mail sent and received by households")
_ADVERT_MEASURES = ("Pieces per HH per Week", "Pieces | per HH per Week", "Pieces | per Household | per Week")

INDICATORS: tuple[Indicator, ...] = (
    # -- Mail volume -------------------------------------------------------------------
    Indicator(
        "mail-by-market", "Mail volume", "Household mail by purpose",
        "How many pieces households send and receive each year, split by what the mail is for.",
        "Billions of pieces",
        # Not the FY2024+ retitling ("...by mail market served"): it prints pieces per household and % changes instead.
        ("household mail volume received and sent by market served", "household mail volume sent and received by market served"),
        (
            Line("Advertising", ("Advertising", "Advertising*")),
            Line("Transactions", ("Transactions",)),
            Line("Correspondence", ("Correspondence",)),
            Line("Packages", ("Packages",)),
            Line("Periodicals", ("Periodicals",)),
        ),
        note="Transactions are bills, statements and payments; correspondence is personal, social and business letters and cards. "
             "From FY2024 the reports print this table per household instead of in billions, so the line ends at 2023.",
    ),
    Indicator(
        "mail-received", "Mail volume", "Mail each household receives",
        "Pieces of mail an average household receives in a year, by class of mail.",
        "Pieces per household per year", _E1,
        (
            Line("First-Class Mail", ("First-Class Mail", "First-Class:"), ("Received",)),
            Line("Marketing Mail (commercial)", ("Marketing Mail-Regular", "Standard Regular Mail"), ("Received",)),
            Line("Marketing Mail (nonprofit)", ("Marketing Mail Nonprofit", "Standard Nonprofit Mail"), ("Received",)),
            Line("Periodicals", ("Periodicals",), ("Received",)),
            Line("Packages", ("Package & Shipping Services", "Package & Shipping Services *", "Packages & Shipping Services*",
                              "Package Services**", "Packages"), ("Received",)),
        ),
        note="Standard Mail was renamed Marketing Mail in 2017; the two names are joined into one line.",
    ),
    # -- Correspondence ----------------------------------------------------------------
    Indicator(
        "personal-correspondence", "Correspondence", "Personal letters and cards",
        "Millions of pieces of personal correspondence households send and receive each year.",
        "Millions of pieces", ("personal correspondence sent and received",),
        tuple(
            Line(name, aliases(label, ("Correspondence Type › ",)), ("Volume (Millions of Pieces)",))
            for name, label in (
                ("Holiday greeting cards", "Holiday Greeting Cards"),
                ("Other greeting cards", "Non-Holiday Greeting Cards"),
                ("Personal letters", "Personal Letters"),
            )
        )
        + (Line("Invitations & announcements", ("Correspondence Type › Invitations / Announcements",
                                                "Correspondence Type › Invitations/Announcements"), ("Volume (Millions of Pieces)",)),),
    ),
    # -- Bills & payments --------------------------------------------------------------
    Indicator(
        "bills-paid-by-method", "Bills & payments", "How bills get paid",
        "Share of all household bill payments made each way.",
        "Percent of bill payments", ("shares of bills paid by method",),
        tuple(
            Line(name, aliases(label, _BILL_PREFIXES), (VALUE_MEASURE, "Years 2000 - 2016 (Recruitment Data)"))
            for name, label in (
                ("Mail", "Mail"), ("Automatic bank deduction", "Auto Deduction from Bank"),
                ("Online (computer)", "Internet using a Computer"), ("Online (mobile phone)", "Internet using Mobile Phone"),
                ("In person", "In Person"), ("Telephone", "Telephone"), ("Credit card", "Credit Card"),
            )
        ),
        percent=True,
    ),
    Indicator(
        "households-paying-by-mail", "Bills & payments", "Households using each payment method",
        "Share of households that pay at least some bills each way (a household can use several).",
        "Percent of households", ("shares of households using method of paying bills",),
        tuple(
            Line(name, aliases(label, _BILL_PREFIXES), (VALUE_MEASURE, "Years 2000 - 2016 (Recruitment Data)"))
            for name, label in (
                ("Mail", "Mail"), ("Automatic bank deduction", "Auto Deduction from Bank Account"),
                ("Online (computer)", "Internet using a Computer"), ("In person", "In Person"), ("Telephone", "Telephone"),
            )
        ),
        percent=True,
    ),
    Indicator(
        "bills-by-industry", "Bills & payments", "Bills received by industry",
        "Millions of bills households receive by mail each year, by who sends them.",
        "Millions of bills", ("bill and statement volumes by industry",),
        tuple(
            Line(name, rows, ("Volumes | Bills (Millions)", "Bills (Millions)"))
            for name, rows in (
                ("Credit cards", ("Financial › Credit Card",)),
                ("Medical & professional", ("Service › Medical and Other Professional",)),
                ("Banks & credit unions", ("Financial › Bank, S&L, Credit Union",)),
                ("Insurance", ("Financial › Insurance Company",)),
                ("Government", ("Service › Government",)),
                ("Mortgage & real estate", ("Financial › Real Estate/Mortgage", "Financial › Real estate/Mortgage")),
            )
        ),
    ),
    # -- Advertising -------------------------------------------------------------------
    Indicator(
        "advertising-received", "Advertising", "Advertising mail per household",
        "Pieces of advertising an average household receives each week, by class of mail.",
        "Pieces per household per week",
        ("advertising mail by mail classification", "advertising mail by mail classification pieces per household per week"),
        (
            Line("All advertising", ("Total Advertising",), _ADVERT_MEASURES),
            Line("Marketing Mail", ("Marketing Mail", "Standard Mail"), _ADVERT_MEASURES),
            Line("First-Class advertising", ("First-Class Advertising",), _ADVERT_MEASURES),
            Line("Unaddressed", ("Unaddressed Mail",), _ADVERT_MEASURES),
        ),
        note="Standard Mail was renamed Marketing Mail in 2017; the two names are joined into one line.",
    ),
    Indicator(
        "advertising-treatment", "Advertising", "What households do with advertising mail",
        "Share of households by how they usually treat the advertising mail they get.",
        "Percent of households",
        # Not the FY2023 retitling: its shares don't line up with the rest of the series (41% "usually read").
        ("treatment of advertising material by household income percent of households",),
        tuple(
            Line(name, (row,), (VALUE_MEASURE, "Treatment Of Advertising Material By Household Income | Percent of Households | Years 2000 - 2016 (Recruitment Data)"))
            for name, row in (
                ("Usually read it", "Usually Read - Total"), ("Read some", "Read Some - Total"),
                ("Usually scan it", "Usually Scan - Total"), ("Usually don't read it", "Usually Don't Read - Total"),
            )
        ),
        percent=True,
    ),
    Indicator(
        "advertising-response", "Advertising", "Intent to respond to advertising",
        "Share of advertising pieces the household says it will respond to.",
        "Percent of pieces", ("intended response to advertising mail by class",),
        (
            Line("Marketing Mail: will respond", ("Yes",), ("Marketing Mail", "Standard")),
            Line("Marketing Mail: might respond", ("Maybe",), ("Marketing Mail", "Standard")),
            Line("First-Class: will respond", ("Yes",), ("First-Class",)),
        ),
        percent=True,
        note="The 2002 and 2003 editions printed these shares without a % sign; they are the same measure.",
    ),
    # -- Periodicals -------------------------------------------------------------------
    Indicator(
        "periodicals-received", "Periodicals", "Periodicals each household receives",
        "Magazines, newspapers and newsletters an average household receives by mail in a year.",
        "Pieces per household per year", _E1,
        (Line("Periodicals", ("Periodicals",), ("Received",)),),
    ),
    # -- Packages ----------------------------------------------------------------------
    Indicator(
        "packages-received", "Packages", "Packages each household receives",
        "Postal Service packages an average household receives in a year.",
        "Pieces per household per year", _E1,
        (Line("Packages", ("Package & Shipping Services", "Package & Shipping Services *", "Packages & Shipping Services*",
                           "Package Services**", "Packages"), ("Received",)),),
    ),
    Indicator(
        "packages-by-service", "Packages", "Packages received by service",
        "Millions of Postal Service packages households receive each year, by service.",
        "Millions of packages", ("packages received and sent via the u s postal service",),
        (
            Line("All packages", ("Unclassified › Total Packages", "Ground Parcels and Package › Total Packages", "Total Packages"),
                 ("Received | Number",)),
            Line("First-Class Mail", ("First-Class Mail",), ("Received | Number",)),
            Line("Expedited (Priority & Express)", ("Expedited",), ("Received | Number",)),
        ),
        note="USPS renamed and regrouped its ground products several times (Package Services, Parcel Select, Ground Advantage), "
             "so ground packages aren't shown on their own; they're included in all packages.",
    ),
    Indicator(
        "package-contents", "Packages", "What's in the packages",
        "Millions of Postal Service packages households receive each year, by what they contain.",
        "Millions of packages",
        ("contents of postal service sent and received packages", "contents of postal service sent and received packages cont"),
        tuple(
            Line(name, rows, ("Volume (Millions of Pieces) | Received", "Received | Number"))
            for name, rows in (
                ("Food", ("Food Products",)), ("Clothing & shoes", ("Clothing/Footwear/Shoes", "Clothing")),
                ("Health & medicine", ("Health/Medical/Dental/Vision products", "Pharmaceuticals/Contacts")),
                ("Books", ("Book(s)", "Books")), ("Electronics", ("Electronic equipment",)), ("Checkbooks", ("Checkbooks",)),
            )
        ),
        note="Later editions renamed some categories; \"health & medicine\" was pharmaceuticals and contacts before it was widened.",
    ),
    # -- Households & technology -------------------------------------------------------
    Indicator(
        "internet-access", "Households & technology", "Households online",
        "Share of households with internet access at home, and without it.",
        "Percent of households", ("share of households by internet access type",),
        (
            Line("With internet access", aliases("Total Internet Access", _NET_PREFIXES, _NET_SUFFIXES),
                 (VALUE_MEASURE, "Years 2000 - 2016 (Recruitment Data)")),
            Line("No internet access", aliases("None", _NET_PREFIXES, _NET_SUFFIXES),
                 (VALUE_MEASURE, "Years 2000 - 2016 (Recruitment Data)")),
        ),
        percent=True,
    ),
    Indicator(
        "online-shopping", "Households & technology", "Households shopping online",
        "Share of households that made at least one purchase over the internet in the past month.",
        "Percent of households",
        ("number of purchases made over the internet over the past month percent of households",),
        (Line("Made an online purchase", ("All Households › None",), complement=True),),
        percent=True,
        note="Worked out as 100% minus the printed share of households that made no online purchases. "
             "Editions after FY2018 changed this table's layout (the year moved into each column name) and its later "
             "values don't read back consistently, so the series stops at 2018.",
    ),
)

BY_ID = {ind.id: ind for ind in INDICATORS}


def get(indicator_id: Optional[str]) -> Optional[Indicator]:
    return BY_ID.get(indicator_id or "")


def load(repo: AnalyticsRepository, ind: Indicator, filters: HdsFilters = HdsFilters()) -> pl.DataFrame:
    """Long frame: data_year, line, value, report_id, table_number (one row per line and year)."""
    parts = []
    for line in ind.lines:
        df = repo.get_stitched_series(list(ind.title_keys), list(line.measures), list(line.rows), filters)
        if df.is_empty():
            continue
        if line.complement:
            df = df.with_columns((100 - pl.col("value")).alias("value"))
        parts.append(df.select("data_year", pl.lit(line.name).alias("line"), "value", "report_id", "table_number"))
    if not parts:
        return pl.DataFrame(schema={"data_year": pl.Int32, "line": pl.Utf8, "value": pl.Float64, "report_id": pl.Utf8, "table_number": pl.Utf8})
    return pl.concat(parts, how="vertical_relaxed")
