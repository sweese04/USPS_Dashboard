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
    "Mail volume": "How much mail passes through American households each year, and what that mail is for. "
                   "These graphs are the big picture: every other topic is a closer look at one slice of these totals.",
    "Correspondence": "The personal mail people send one another, such as letters, greeting cards, invitations and announcements. "
                      "It is the most personal kind of mail and the kind most directly replaced by email, texting and social media.",
    "Bills & payments": "How households receive their bills and statements, and how they choose to pay them. "
                        "Bills and payments have long been one of First-Class Mail's largest uses, so the move to online and automatic payment matters a great deal to mail volume.",
    "Advertising": "Advertising mail: how much of it arrives, which classes of mail carry it, and what households actually do with it. "
                   "Advertising is the largest share of household mail by volume, so how people treat it shapes the whole mail stream.",
    "Periodicals": "Magazines, newspapers and newsletters that arrive by mail. "
                   "Periodicals are a small share of total mail, and they show clearly how reading habits have moved from print to screens.",
    "Packages": "Parcels that households receive through the Postal Service: how many arrive, which services carry them, and what is inside. "
                "Packages are the part of the mail that has grown, largely because of online shopping.",
    "Households & technology": "Internet access and online shopping at home. "
                               "These are not mail measures themselves, but they are the main forces behind the changes in every other topic, so they help explain the rest of the page.",
}

_BILL_PREFIXES = ("Method › ", "", "Account › ", "Years 2000 - 2016 (Recruitment Data) › ")
_NET_PREFIXES = ("", "Type of Access › ")
_NET_SUFFIXES = ("", " N/A N/A N/A N/A")
_E1 = ("mail received and sent by households", "mail received and sent by households in fy2025", "mail sent and received by households")
_FLOW_MEASURES = ("Received / Sent", "Received (Billions) / Sent (Billions)")
# The all-mail total is printed on a row named after its year ("FY 2019 RPW Total", "PFY 2002 RPW Total*"). Within a report the
# plain label is listed first, so it wins over the footnoted ones (FY2012 printed 159.9 and, footnoted, 159.6).
_RPW_TOTALS = tuple(f"{p}FY {y} RPW Total{s}" for y in range(2026, 1999, -1) for p in ("", "P") for s in ("", "*", " *", "**", "***"))
_SECTOR_MEASURES = ("Volume (Millions of Pieces)",)
_CORR_NET = ("correspondence mail received and sent by type of internet access",)
_ADVERT_MEASURES = ("Pieces per HH per Week", "Pieces | per HH per Week", "Pieces | per Household | per Week")
# E.1 and Table 1.5 print the same national totals in billions, but E.1 tables from FY2013 on are headed "Millions of Pieces".
_E1_UNITS_NOTE = ("These are national totals for all households together, not an average for one household. Some reports head this table "
                  "\"Millions of Pieces\", but the same figures appear under \"Billions of Pieces\" in Table 1.5 and add up to the total in billions.")

INDICATORS: tuple[Indicator, ...] = (
    # -- Mail volume -------------------------------------------------------------------
    Indicator(
        "mail-by-market", "Mail volume", "Household mail by purpose",
        "The total number of mail pieces that American households send and receive in a year, divided into five groups by what the mail is for.",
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
        note="\"Transactions\" means bills, statements, payments and other financial mail. \"Correspondence\" means personal, social "
             "and business letters and cards. Starting with the FY2024 report, this table is printed per household instead of in "
             "billions of pieces, which can't be joined to the earlier totals, so every line on this graph ends at 2023.",
    ),
    Indicator(
        "mail-received", "Mail volume", "Mail households receive",
        "The number of mail pieces all American households together receive in a year, in billions, broken down by the class of mail the Postal Service used to deliver it.",
        "Billions of pieces", _E1,
        (
            Line("First-Class Mail", ("First-Class Mail", "First-Class:"), ("Received",)),
            Line("Marketing Mail (commercial)", ("Marketing Mail-Regular", "Standard Regular Mail"), ("Received",)),
            Line("Marketing Mail (nonprofit)", ("Marketing Mail Nonprofit", "Standard Nonprofit Mail"), ("Received",)),
            Line("Periodicals", ("Periodicals",), ("Received",)),
            Line("Packages", ("Package & Shipping Services", "Package & Shipping Services *", "Packages & Shipping Services*",
                              "Package Services**", "Packages"), ("Received",)),
        ),
        note="The Postal Service renamed Standard Mail to Marketing Mail in 2017. The rows printed under each name are joined "
             "into a single line, so the series runs unbroken across the change. " + _E1_UNITS_NOTE,
    ),
    Indicator(
        "household-share-of-mail", "Mail volume", "How much mail involves households",
        "All the mail the Postal Service handles in a year, next to the part of it that households send or receive, in billions of pieces.",
        "Billions of pieces", _E1,
        (
            Line("All mail (Postal Service total)", _RPW_TOTALS, _FLOW_MEASURES),
            Line("Mail received or sent by households", ("Total Mail Received and Sent by Households",
                                                         "Total Mail Received and Sent by Households *"), _FLOW_MEASURES),
            Line("Household to household", ("Household to Household", "Household-to-Household"), _FLOW_MEASURES),
        ),
        note="The all-mail total is the Postal Service's own count of every piece it handled (its Revenue, Pieces and Weight "
             "report), printed in the Household Diary Study for comparison. The household total starts in 2007, the first year "
             "the reports printed it in this form. The reports loaded here don't print this table for 2011 or 2021, so those years are missing from every line.",
    ),
    # -- Correspondence ----------------------------------------------------------------
    Indicator(
        "personal-correspondence", "Correspondence", "Personal letters and cards",
        "The number of personal letters, greeting cards, invitations and announcements that households send and receive in a year, in millions of pieces.",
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
    Indicator(
        "correspondence-by-sector", "Correspondence", "Who writes to whom",
        "First-Class correspondence by who sends it and who receives it: households writing to each other, households writing "
        "to organizations, and organizations writing to households, in millions of pieces a year.",
        "Millions of pieces", ("first class correspondence mail sent and received by sector",),
        (
            Line("Organizations to households", ("Sector › Non-household to household", "Sector › NHH to HH"), _SECTOR_MEASURES),
            Line("Household to household", ("Sector › Household to household", "Sector › HH to HH"), _SECTOR_MEASURES),
            Line("Households to organizations", ("Sector › Household to non-household", "Sector › HH to NHH"), _SECTOR_MEASURES),
        ),
        note="\"Organizations\" covers businesses, government and other groups (the reports call them non-households). The "
             "organizations-to-households line jumps in 2013 and again in 2015. The reports don't explain the jumps, which look more "
             "like a change in how this mail was counted than a real surge, so compare the years on either side of them with care. "
             "The table was last printed in the FY2020 report.",
    ),
    Indicator(
        "correspondence-by-internet", "Correspondence", "Correspondence in online and offline homes",
        "Personal and business correspondence a household sends and receives in an average week, comparing households with "
        "broadband internet and households with no internet access.",
        "Pieces per household per week", _CORR_NET,
        (
            Line("Broadband homes: received", ("Broadband",), ("Received",)),
            Line("Broadband homes: sent", ("Broadband",), ("Sent",)),
            Line("No internet: received", ("None",), ("Received",)),
            Line("No internet: sent", ("None",), ("Sent",)),
        ),
        note="Households with dial-up access are left out to keep the graph readable; the reports stopped printing them after 2020. "
             "Very few households have no internet access at all in recent years (about 3 million in 2023), so that group's "
             "numbers rest on a small sample and move around more from year to year.",
    ),
    # -- Bills & payments --------------------------------------------------------------
    Indicator(
        "bills-paid-by-method", "Bills & payments", "How bills get paid",
        "Out of every bill payment households make, the percentage made by each method, such as by mail, online or by automatic bank deduction.",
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
        "The percentage of households that pay at least some of their bills with each method. A household that uses several methods is counted under each one, so the lines can add up to more than 100%.",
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
        "The number of bills and statements households receive by mail in a year, in millions, grouped by the kind of company or organization that sends them.",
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
        "The number of advertising pieces a typical household receives in an average week, broken down by the class of mail that carries them.",
        "Pieces per household per week",
        ("advertising mail by mail classification", "advertising mail by mail classification pieces per household per week"),
        (
            Line("All advertising", ("Total Advertising",), _ADVERT_MEASURES),
            Line("Marketing Mail", ("Marketing Mail", "Standard Mail"), _ADVERT_MEASURES),
            Line("First-Class advertising", ("First-Class Advertising",), _ADVERT_MEASURES),
            Line("Unaddressed", ("Unaddressed Mail",), _ADVERT_MEASURES),
        ),
        note="The Postal Service renamed Standard Mail to Marketing Mail in 2017. The rows printed under each name are joined "
             "into a single line. \"Unaddressed\" mail is advertising delivered to every address on a route without a name on it.",
    ),
    Indicator(
        "advertising-treatment", "Advertising", "What households do with advertising mail",
        "The percentage of households that describe each way of handling their advertising mail, from usually reading it to usually not reading it at all.",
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
        "The percentage of advertising pieces that households said they would, or might, respond to, shown separately for Marketing Mail and First-Class Mail.",
        "Percent of pieces", ("intended response to advertising mail by class",),
        (
            Line("Marketing Mail: will respond", ("Yes",), ("Marketing Mail", "Standard")),
            Line("Marketing Mail: might respond", ("Maybe",), ("Marketing Mail", "Standard")),
            Line("First-Class: will respond", ("Yes",), ("First-Class",)),
        ),
        percent=True,
        note="The 2002 and 2003 reports printed these shares without a percent sign. They measure the same thing as every other "
             "year, so they are included on the same line. The Postal Service renamed Standard Mail to Marketing Mail in 2017, and "
             "both names are joined into one line.",
    ),
    # -- Periodicals -------------------------------------------------------------------
    Indicator(
        "periodicals-received", "Periodicals", "Periodicals households receive",
        "The number of magazines, newspapers and newsletters all American households together receive by mail in a year, in billions of pieces.",
        "Billions of pieces", _E1,
        (Line("Periodicals", ("Periodicals",), ("Received",)),),
        note=_E1_UNITS_NOTE,
    ),
    Indicator(
        "periodicals-by-type", "Periodicals", "Magazines and newspapers by mail",
        "The number of periodicals households receive by mail in a year, in billions of pieces, in total and for magazines and "
        "newspapers separately.",
        "Billions of pieces", ("periodical type received",),
        (
            Line("All periodicals", ("Unclassified › Total Periodicals",), ("Volume (Billions)", "Volume (Billions) Volume")),
            Line("Magazines", ("Magazines",), ("Volume (Billions)", "Volume (Billions) Volume")),
            Line("Newspapers", ("Newspapers", "Newspaper"), ("Volume (Billions)", "Volume (Billions) Volume")),
        ),
        note="Newsletters and unclassified periodicals make up the rest of the total. The table was first printed in the FY2007 "
             "report, and the reports loaded here don't print it for 2011, 2016 or 2021.",
    ),
    Indicator(
        "periodicals-by-internet", "Periodicals", "Periodicals in online and offline homes",
        "The number of periodicals a household receives by mail in an average week, comparing households with broadband, with "
        "dial-up and with no internet access.",
        "Pieces per household per week", ("periodicals by type of internet access",),
        (
            Line("Broadband homes", ("Internet Access › Broadband",)),
            Line("Dial-up homes", ("Internet Access › Dial-up",)),
            Line("No internet", ("Internet Access › None",)),
        ),
        note="The dial-up line stops in 2019, when too few dial-up households remained to report on. Households with no internet "
             "are now a small group, so their figures rest on a small sample.",
    ),
    # -- Packages ----------------------------------------------------------------------
    Indicator(
        "packages-received", "Packages", "Packages households receive",
        "The number of packages all American households together receive through the Postal Service in a year, in billions.",
        "Billions of pieces", _E1,
        (Line("Packages", ("Package & Shipping Services", "Package & Shipping Services *", "Packages & Shipping Services*",
                           "Package Services**", "Packages"), ("Received",)),),
        note=_E1_UNITS_NOTE,
    ),
    Indicator(
        "packages-by-service", "Packages", "Packages received by service",
        "The number of packages households receive through the Postal Service in a year, in millions, broken down by the service that carried them.",
        "Millions of packages", ("packages received and sent via the u s postal service",),
        (
            Line("All packages", ("Unclassified › Total Packages", "Ground Parcels and Package › Total Packages", "Total Packages"),
                 ("Received | Number",)),
            Line("First-Class Mail", ("First-Class Mail",), ("Received | Number",)),
            Line("Expedited (Priority & Express)", ("Expedited",), ("Received | Number",)),
        ),
        note="The Postal Service renamed and regrouped its ground shipping products several times over the years (Package "
             "Services, Parcel Select and now Ground Advantage). Because those names never line up into one consistent series, ground "
             "packages are not drawn as a line of their own, but they are counted in the \"All packages\" line.",
    ),
    Indicator(
        "package-contents", "Packages", "What's in the packages",
        "The number of packages households receive through the Postal Service in a year, in millions, grouped by what is inside them.",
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
        note="Later reports renamed some of these categories. In particular, \"Health & medicine\" was printed as pharmaceuticals and "
             "contact lenses before the category was widened to cover all health, medical, dental and vision products, so part of "
             "its rise comes from the wider definition.",
    ),
    # -- Households & technology -------------------------------------------------------
    Indicator(
        "internet-access", "Households & technology", "Households online",
        "The percentage of households that have internet access at home, and the percentage that do not.",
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
        "internet-connection-type", "Households & technology", "How households connect",
        "The number of American households with broadband, with dial-up and with no internet access at home, in millions.",
        "Millions of households", ("households by type of internet access",),
        (
            Line("Broadband", ("Type of Internet Access › Broadband", "Internet Access › Broadband")),
            Line("Dial-up", ("Type of Internet Access › Dial-up", "Internet Access › Dial-up")),
            Line("No internet", ("Type of Internet Access › None", "Internet Access › None")),
        ),
        note="These are counts of households, not shares, so the broadband line rises partly because the number of households "
             "grew. The reports loaded here don't print this table for 2011 or 2021, and the dial-up line ends in 2022, the last year it was printed.",
    ),
    Indicator(
        "online-shopping", "Households & technology", "Households shopping online",
        "The percentage of households that bought at least one thing online during the month before they were surveyed.",
        "Percent of households",
        ("number of purchases made over the internet over the past month percent of households",),
        (Line("Made an online purchase", ("All Households › None",), complement=True),),
        percent=True,
        note="The reports print the share of households that made no online purchases, so this line is worked out as 100% "
             "minus that figure. Reports after FY2018 changed the layout of this table (the year moved into each column name), and "
             "the later values can't be read back consistently, so the line stops at 2018 rather than risk showing wrong numbers.",
    ),
)

# The longer explanation on each built-in graph's own page ("About this graph"): what it measures, why it was
# chosen, and how to read it. Keyed by indicator id; graphs built in the Graph builder have none (their question
# and note are all the explanation they carry). Plain paragraphs, shown as written.
ABOUT: dict[str, dict[str, str]] = {
    "mail-by-market": {
        "what": "Every piece of mail the study's households sent or received, scaled up to all American households and added up "
                "for the year. The total is divided into five markets according to what the mail is for: advertising, transactions "
                "(bills, statements and payments), personal and business correspondence, packages, and periodicals.",
        "why": "This is the widest view of household mail in the reports, so it is the best place to start. It shows how large each "
               "kind of mail is compared with the others, and which kinds have grown or shrunk over time. The other topics on this "
               "page each zoom in on one of these markets.",
        "read": "Each line is one market, measured in billions of pieces per year. Compare the heights of the lines to see which "
                "markets are largest, and follow their slopes to see which way each is heading. A falling line means households are "
                "handling less of that kind of mail; it does not by itself say why.",
    },
    "mail-received": {
        "what": "The total number of pieces all American households receive over a year, in billions, split by the class of mail the "
                "Postal Service used to deliver them: First-Class Mail, commercial and nonprofit Marketing Mail, Periodicals, and packages.",
        "why": "This shows what is arriving in the nation's mailboxes, class by class. Mail classes matter because each one has its "
               "own prices and rules, so this view connects what households receive to how the Postal Service itself counts mail.",
        "read": "Each line is one class of mail, in billions of pieces a year across all households. These are national totals, so "
                "they rise and fall partly because the number of households changes. A line near the top is the class households "
                "receive most. Where lines cross, one class has overtaken another as a larger part of household mail.",
    },
    "household-share-of-mail": {
        "what": "Three totals for each year, in billions of pieces: every piece of mail the Postal Service handled, the part of that "
                "mail that a household either sent or received, and the much smaller part that went from one household to another.",
        "why": "The rest of this page looks at mail from the household's side. This graph puts that in context by showing how much "
               "of the whole postal system households account for, and whether household mail is shrinking faster or slower than "
               "mail as a whole. The household-to-household line shows how little mail is now sent between private individuals.",
        "read": "Compare the gap between the top two lines: the difference is mail that never touches a household, such as "
                "business-to-business mail. If the household line falls faster than the total, households are moving away from "
                "mail faster than businesses are.",
    },
    "personal-correspondence": {
        "what": "Personal mail between people rather than businesses: holiday greeting cards, other greeting cards such as birthday "
                "and sympathy cards, personal letters, and invitations and announcements. The numbers are totals for all households, "
                "in millions of pieces per year.",
        "why": "Personal correspondence is the mail most directly replaced by email, text messages and social media, so it is a clear "
               "measure of how communication habits have changed. It also has strong seasonal and cultural patterns, such as holiday "
               "cards, that tend to hold up better than everyday letters.",
        "read": "Each line is one kind of personal mail. Compare how quickly each line falls: kinds tied to occasions, such as holiday "
                "cards and invitations, often decline more slowly than everyday personal letters.",
    },
    "correspondence-by-sector": {
        "what": "First-Class correspondence, meaning letters, cards and notes rather than bills or advertising, split by direction: "
                "mail organizations send to households, mail households send to each other, and mail households send to "
                "organizations. The numbers are national totals in millions of pieces.",
        "why": "Correspondence is not only personal. Much of it is businesses, governments and charities writing to people, such as "
               "account notices, letters from a doctor or thank-you letters. Splitting it by direction shows which kinds of "
               "letter-writing are holding up and which are disappearing.",
        "read": "Each line is one direction of travel. Compare the slopes: a line falling steeply is a kind of correspondence being "
                "replaced quickly, often by email or online accounts. Read the caveat below before comparing the "
                "organizations-to-households line across 2013 and 2015.",
    },
    "correspondence-by-internet": {
        "what": "The average number of correspondence pieces a household sends and receives each week, shown separately for "
                "households with broadband internet and households with no internet access at all.",
        "why": "If the internet replaces letters, households that are online should send fewer of them. Comparing online and "
               "offline homes is a direct way to test that idea with the study's own diary data.",
        "read": "Compare the \"sent\" lines with each other, and then the \"received\" lines. A gap between broadband and offline "
                "homes suggests the internet changes how much a household writes. Received mail depends more on who writes to "
                "the household, so it usually differs less between the two groups.",
    },
    "bills-paid-by-method": {
        "what": "Of all the bill payments households make, the percentage made each way: by mail, by automatic deduction from a bank "
                "account, online from a computer or a mobile phone, in person, by telephone, or by credit card.",
        "why": "Paying bills by mail has long been one of the most important everyday uses of First-Class Mail, because each payment "
               "usually means an envelope and a stamp. Watching how the share of payments made by mail changes is one of the clearest "
               "ways to see electronic payment replacing the mail.",
        "read": "The lines are shares of the same total, so at any year they add up to roughly 100%. When one line rises, others must "
                "fall. Look for the year where the mail line is crossed by the online or automatic lines: that is when electronic "
                "payment became more common than paying by mail.",
    },
    "households-paying-by-mail": {
        "what": "The percentage of households that pay at least some of their bills with each method. Unlike the graph of payment "
                "shares, this counts households rather than payments, and a household that uses several methods is counted under "
                "every method it uses.",
        "why": "A household can make most of its payments online and still mail a few checks. This graph shows how widely each method "
               "is used, which reveals whether paying by mail is disappearing entirely or simply being used for fewer bills. Read "
               "together with the share of payments, it shows both how many households still use the mail and how much they use it.",
        "read": "Each line is the share of households using one method, so the lines can add up to more than 100%. A mail line that "
                "stays high while the share of payments made by mail falls means households still pay some bills by mail, just fewer "
                "of them.",
    },
    "bills-by-industry": {
        "what": "The number of bills and statements households receive by mail each year, in millions, grouped by the kind of "
                "organization that sends them: credit card companies, medical and other professionals, banks and credit unions, "
                "insurance companies, government, and mortgage and real-estate companies.",
        "why": "Some industries moved their customers to paperless statements much faster than others. Splitting bills by sender "
               "shows where mailed bills are holding up and where they are disappearing, which helps explain the overall decline in "
               "transaction mail.",
        "read": "Each line is one industry, in millions of mailed bills per year. A steep fall usually marks an industry that pushed "
                "customers toward online statements. A flatter line marks senders whose customers, or rules, still favor paper.",
    },
    "advertising-received": {
        "what": "The average number of advertising pieces a household receives in a week, in total and by the class of mail that "
                "carries it: Marketing Mail, advertising sent by First-Class Mail, and unaddressed mail delivered to every address on "
                "a route.",
        "why": "Advertising is the largest part of household mail by volume, so changes in advertising drive changes in the mail stream "
               "as a whole. Measuring it per household per week matches how people actually experience it: as the pile of catalogs, "
               "flyers and offers that arrives in an ordinary week.",
        "read": "The \"All advertising\" line is the total, and the other lines are parts of it. Compare each part with the total to "
                "see which kind of mail carries most advertising, and watch whether the total moves with Marketing Mail, which is "
                "usually the largest part.",
    },
    "advertising-treatment": {
        "what": "How households say they usually handle the advertising mail they receive: whether they usually read it, read some of "
                "it, usually just scan it, or usually do not read it at all. Each line is the percentage of households giving that "
                "answer.",
        "why": "The amount of advertising mail tells only half the story. Advertisers send mail because people read it, so how "
               "households treat it is a signal of how valuable advertising mail is, and that in turn affects how much of it will be "
               "sent in future.",
        "read": "The lines are shares of all households and add up to about 100% in each year. A rising \"Usually don't read it\" "
                "line means less attention for advertising mail. Shifts between \"Usually read it\" and \"Read some\" are milder "
                "changes in engagement.",
    },
    "advertising-response": {
        "what": "The percentage of advertising pieces that households said they will respond to, or might respond to, recorded "
                "piece by piece in the study's mail diaries. Marketing Mail and First-Class advertising are shown separately.",
        "why": "Response is what advertisers pay for. Comparing Marketing Mail with First-Class advertising shows whether more "
               "personal, more expensive mail draws a better response, which is one of the reasons advertisers choose one class "
               "over the other.",
        "read": "Each line is a percentage of advertising pieces. Higher lines mean a larger share of pieces prompted, or might prompt, "
                "a response. Small year-to-year movements are normal for survey answers, so look for changes that last several years.",
    },
    "periodicals-received": {
        "what": "The total number of magazines, newspapers and newsletters all American households receive by mail in a year, in billions of pieces.",
        "why": "Periodicals were once a staple of household mail. Their decline shows how reading has moved from print to websites, "
               "apps and digital subscriptions, and it affects the publishers and printers who depend on mailed copies.",
        "read": "A single line in billions of pieces a year across all households. Follow its slope to see how fast mailed reading "
                "material is declining, and compare it with the other classes on the \"Mail households receive\" graph.",
    },
    "periodicals-by-type": {
        "what": "The total number of periodicals households receive by mail each year, in billions of pieces, along with the two "
                "largest kinds, magazines and newspapers.",
        "why": "Magazines and newspapers have followed different paths as reading moved online. Most newspapers reach homes "
               "through their own carriers rather than the mail, while magazines have long been a mainstay of mail delivery. This "
               "graph shows how each has fared by mail, and how much of the total each one makes up.",
        "read": "The top line is the total, and the other two are parts of it. Watch how fast the magazine line falls compared with "
                "the total: magazines are most of the periodicals households receive, so they drive the overall trend.",
    },
    "periodicals-by-internet": {
        "what": "The average number of periodicals a household receives each week, shown separately for households with broadband, "
                "with dial-up and with no internet access.",
        "why": "Online news and digital subscriptions are the main competition for printed periodicals. Comparing households by "
               "their internet access shows whether being online goes with receiving fewer magazines and newspapers by mail.",
        "read": "Each line is one kind of household. Where the broadband line sits below the others, online households receive "
                "fewer periodicals by mail. Bear in mind that internet access also tracks age and income, which affect reading habits too.",
    },
    "packages-received": {
        "what": "The total number of packages all American households receive through the Postal Service in a year, in billions.",
        "why": "Packages are the part of household mail that has grown rather than shrunk, mainly because of online shopping. This "
               "graph shows that growth across all households, so it can be compared directly with the decline of letters, bills "
               "and periodicals.",
        "read": "A single line in billions of packages a year across all households. A rising line means more Postal Service "
                "deliveries reaching homes. It counts only packages the Postal Service delivered, not those carried by private couriers.",
    },
    "packages-by-service": {
        "what": "The total number of packages households receive through the Postal Service each year, in millions, along with two "
                "of the services that carry them: First-Class Mail packages and expedited services such as Priority Mail and "
                "Priority Mail Express.",
        "why": "Different services mean different speeds and prices. Seeing how the mix changes shows whether households, and the "
               "businesses shipping to them, are choosing faster services or cheaper ones.",
        "read": "The \"All packages\" line is the total. The other lines are parts of it, and the gap between them and the total is "
                "made up mainly of ground packages, which are not shown separately (see the note below).",
    },
    "package-contents": {
        "what": "Packages households receive through the Postal Service each year, in millions, grouped by what they contain: food, "
                "clothing and shoes, health and medical products, books, electronics, and checkbooks.",
        "why": "What people have delivered shows how shopping habits are changing. Categories such as clothing and health products "
               "reflect the growth of online shopping, while checkbooks reflect the decline of paying by check.",
        "read": "Each line is one kind of contents, in millions of packages per year. Rising lines are categories people increasingly "
                "buy by delivery. Compare checkbooks with the bill-payment graphs to see the same change from two angles.",
    },
    "internet-access": {
        "what": "The percentage of households with internet access at home, and the percentage without it.",
        "why": "Home internet is the foundation for nearly every change on this page: online bill payment, email in place of "
               "letters, digital reading and online shopping all depend on it. This graph sets the background against which the mail "
               "trends make sense.",
        "read": "The two lines are opposites and add up to about 100%. The year when the \"With internet access\" line crosses 50% "
                "marks when most households had gone online, which is a useful reference point for the other graphs.",
    },
    "internet-connection-type": {
        "what": "The number of households, in millions, with each kind of home internet connection: broadband, dial-up, or none.",
        "why": "Not all internet access is equal. Dial-up was too slow for most of the online services that replace mail, such as "
               "online banking, streaming and video calls, so the switch to broadband marks when households could really move "
               "their everyday business online.",
        "read": "Follow the broadband line rising as the dial-up and no-internet lines fall. The point where dial-up all but "
                "disappears is a useful reference when reading the bill-payment and correspondence graphs.",
    },
    "online-shopping": {
        "what": "The percentage of households that bought at least one thing online during the month before they took part in the "
                "survey.",
        "why": "Online shopping is the main driver of package growth, and it also brings advertising, receipts and returns through "
               "the mail. This graph links the rise of e-commerce to the package graphs elsewhere on the page.",
        "read": "A single line, as a percentage of households. A rising line means online shopping is reaching more homes. Because "
                "it covers only one month, it measures how common online shopping is, not how much each household buys.",
    },
}

BY_ID = {ind.id: ind for ind in INDICATORS}
REMOVED = "removed"  # key marking a tombstone row in hds_indicators (see `tombstone`)
SEED_CHANGE = "v1"  # the change id version 1 stores the built-in graphs under (models/publishing.start_history)
EMPTY_SCHEMA = {"data_year": pl.Int32, "line": pl.Utf8, "value": pl.Float64, "report_id": pl.Utf8, "table_number": pl.Utf8}


def about(indicator: Indicator) -> dict[str, str]:
    """The longer "About this graph" text for a built-in graph (what, why, read), or {} for builder-made graphs."""
    return ABOUT.get(indicator.id, {}) if indicator.id in BY_ID else {}


def get(indicator_id: Optional[str]) -> Optional[Indicator]:
    """A seed definition by id (the published catalog may differ: see `find`)."""
    return BY_ID.get(indicator_id or "")


def catalog(repo: AnalyticsRepository) -> tuple[Indicator, ...]:
    """The published graphs, in Topics order; the seed definitions if none are published yet."""
    rows = repo.get_indicator_definitions()
    if not rows:
        return INDICATORS
    out, seen = [], set()
    for definition, change_id in rows:
        try:
            data = json.loads(definition)
            if data.get(REMOVED):  # a built-in graph a reviewer removed: remembered so it isn't added back below
                seen.add(data.get("id"))
                continue
            published = Indicator.from_dict(data)
        except (TypeError, ValueError, AttributeError):  # a definition this version of the code can't read; skip it
            continue
        seen.add(published.id)
        # A built-in graph nobody has edited since version 1 follows the code, so rewording a seed
        # definition (its question or note) reaches existing installs without a change request.
        out.append(BY_ID[published.id] if change_id == SEED_CHANGE and published.id in BY_ID else published)
    # Built-in graphs added to the code after the data's history started (version 1 never stored them) appear too,
    # each after the last graph of its topic, until a reviewer edits or removes them through a change request.
    for indicator in INDICATORS:
        if indicator.id not in seen:
            at = max((n for n, i in enumerate(out) if i.topic == indicator.topic), default=len(out) - 1) + 1
            out.insert(at, indicator)
    return tuple(out)


def tombstone(indicator_id: str) -> dict:
    """What hds_indicators keeps for a removed built-in graph, so `catalog` doesn't add it back from the code."""
    return {"id": indicator_id, REMOVED: True}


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
