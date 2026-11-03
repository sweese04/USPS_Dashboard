"""Curated indicators for the Topics pages: the long-running series, stitched and named in plain English.

The raw tables keep every number as printed (the analyst pages read those). An
indicator picks one meaning out of them, say "share of bills paid by mail", and
lists every place that meaning was printed: the table titles it ran under, the
column names and the row names, which drift between editions ("Standard Mail"
became "Marketing Mail" in 2017; FY2025 retitled E.1 "...in FY2025"). Each year
takes the newest report's value, the same rule as Compare Across Years.

The definitions below are the seed: version 1 of the published data stores them
in `hds_indicators`, and from then on the Topics pages read that table
(`catalog`), so graphs people build in the Graph builder and reviewers approve
appear next to these. A line can also come from its own tables (`title_keys`), or
combine other lines of the graph (`op` over `of`: sum, difference, ratio, share).

Definitions plus one loader; the SQL is `AnalyticsRepository.get_stitched_series`.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Optional

import polars as pl

from models.repository import VALUE_MEASURE, AnalyticsRepository, HdsFilters

SEP = " › "


def aliases(label: str, prefixes: tuple[str, ...] = ("",), suffixes: tuple[str, ...] = ("",)) -> tuple[str, ...]:
    """Every prefix + label + suffix combination: the row names one line was printed under."""
    return tuple(f"{p}{label}{s}" for p in prefixes for s in suffixes)


OPS = {
    "sum": "Sum of",
    "difference": "First minus the rest of",
    "ratio": "First divided by the second of",
    "share": "First as a % of the second of",
}


@dataclass(frozen=True)
class Line:
    """One line of a graph: where it's read from (rows, measures, tables), or how it combines other lines."""
    name: str
    rows: tuple[str, ...] = ()
    measures: tuple[str, ...] = (VALUE_MEASURE,)
    complement: bool = False  # show 100 minus the printed share ("made a purchase" from "made none")
    title_keys: tuple[str, ...] = ()  # this line's own tables; empty: the indicator's
    op: str = ""                      # combine other lines (OPS) instead of reading rows
    of: tuple[str, ...] = ()          # the lines `op` combines, by name
    hidden: bool = False              # an input to a combined line, not drawn itself


@dataclass(frozen=True)
class Indicator:
    """A Topics graph: what it answers, where its numbers come from, and how it's shown. Stored as JSON (to_dict)."""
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
    display: str = "chart"          # how the Topics card shows it: "chart" or "table"
    author: str = ""                # who built it in the Graph builder ("" for the seed graphs)

    @property
    def shown_lines(self) -> tuple[Line, ...]:
        """Lines that are drawn (hidden ones only feed combined lines)."""
        return tuple(line for line in self.lines if not line.hidden)

    def to_dict(self) -> dict[str, Any]:
        """The definition as plain JSON-able data (what hds_indicators stores)."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Indicator":
        """A definition back from JSON. Raises TypeError for unknown fields."""
        lines = tuple(Line(**{k: tuple(v) if isinstance(v, list) else v for k, v in line.items()}) for line in data.get("lines", ()))
        fields = {k: tuple(v) if isinstance(v, list) else v for k, v in data.items() if k != "lines"}
        return cls(**fields, lines=lines)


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
EMPTY_SCHEMA = {"data_year": pl.Int32, "line": pl.Utf8, "value": pl.Float64, "report_id": pl.Utf8, "table_number": pl.Utf8}


def get(indicator_id: Optional[str]) -> Optional[Indicator]:
    """A seed definition by id (the published catalog may differ: see `find`)."""
    return BY_ID.get(indicator_id or "")


def catalog(repo: AnalyticsRepository) -> tuple[Indicator, ...]:
    """The published graphs, in Topics order; the seed definitions if none are published yet."""
    rows = repo.get_indicator_definitions()
    if not rows:
        return INDICATORS
    out = []
    for definition in rows:
        try:
            out.append(Indicator.from_dict(json.loads(definition)))
        except (TypeError, ValueError):  # a definition this version of the code can't read; skip it
            continue
    return tuple(out)


def find(repo: AnalyticsRepository, indicator_id: Optional[str]) -> Optional[Indicator]:
    """A published graph by id, or None."""
    return next((i for i in catalog(repo) if i.id == indicator_id), None)


def load(repo: AnalyticsRepository, ind: Indicator, filters: HdsFilters = HdsFilters()) -> pl.DataFrame:
    """Long frame: data_year, line, value, report_id, table_number (one row per shown line and year)."""
    frames: dict[str, pl.DataFrame] = {}
    for line in ind.lines:
        if line.op:
            df = _combine(line, frames)
        else:
            df = repo.get_stitched_series(list(line.title_keys or ind.title_keys), list(line.measures), list(line.rows), filters)
            if not df.is_empty():
                if line.complement:
                    df = df.with_columns((100 - pl.col("value")).alias("value"))
                df = df.select("data_year", pl.lit(line.name).alias("line"), "value", "report_id", "table_number")
        if df is not None and not df.is_empty():
            frames[line.name] = df
    parts = [frames[line.name] for line in ind.lines if not line.hidden and line.name in frames]
    if not parts:
        return pl.DataFrame(schema=EMPTY_SCHEMA)
    return pl.concat(parts, how="vertical_relaxed")


def _combine(line: Line, frames: dict[str, pl.DataFrame]) -> Optional[pl.DataFrame]:
    """`line.op` over the years every input line has; sources are the first input's."""
    inputs = [frames[name] for name in line.of if name in frames]
    if len(inputs) < (1 if line.op == "sum" else 2) or len(inputs) < len(line.of):
        return None
    joined = inputs[0].select("data_year", "report_id", "table_number", pl.col("value").alias("v0"))
    for i, df in enumerate(inputs[1:], start=1):
        joined = joined.join(df.select("data_year", pl.col("value").alias(f"v{i}")), on="data_year", how="inner")
    cols = [pl.col(f"v{i}") for i in range(len(inputs))]
    if line.op == "sum":
        value = pl.sum_horizontal(cols)
    elif line.op == "difference":
        value = cols[0] - pl.sum_horizontal(cols[1:])
    elif line.op == "ratio":
        value = pl.when(cols[1] != 0).then(cols[0] / cols[1])
    elif line.op == "share":
        value = pl.when(cols[1] != 0).then(100 * cols[0] / cols[1])
    else:
        return None
    return (joined.with_columns(value.alias("value")).drop_nulls("value")
            .select("data_year", pl.lit(line.name).alias("line"), "value", "report_id", "table_number").sort("data_year"))


def with_id(ind: Indicator, taken: set[str]) -> Indicator:
    """`ind` with an id made from its title that isn't in `taken`."""
    base = re.sub(r"[^a-z0-9]+", "-", ind.title.lower()).strip("-")[:48] or "graph"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return replace(ind, id=candidate)
