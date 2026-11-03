"""Plain-English background for any HDS report table (shown on the Table Explorer).

The reports reuse a small set of table families, numbered differently by era
(see understanding_tables.md, section 8). `describe` places a table in its
report section from its number and the report year, explains what that section
covers and why USPS tracks it, decodes the units, and lists the categories the
table breaks its numbers down by.

Pure functions over strings, no dashboard or database code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional


@dataclass(frozen=True)
class Topic:
    """A report section: its label, what it covers and why USPS tracks it."""
    label: str
    about: str
    why: str


@dataclass(frozen=True)
class TableGuide:
    """Everything the "About this table" panel shows."""
    section: str                                   # "Chapter 4 · Transactions"
    about: str                                     # what this part of the report covers
    why: str                                       # why USPS tracks it
    measures: list[str] = field(default_factory=list)                 # what the numbers mean
    categories: list[tuple[str, str]] = field(default_factory=list)   # (category, what it means and why it matters)


# -- topics ----------------------------------------------------------------------

TOPICS: dict[str, Topic] = {
    "summary": Topic(
        "Executive summary",
        "Headline numbers pulled from the chapters that follow: how much mail households receive and send, and how that has changed.",
        "It is the quickest read on the year. Use the chapter tables for the detail behind each number.",
    ),
    "volume": Topic(
        "Overall mail volume",
        "National mail volume broken down by mail class (First-Class, Marketing/Standard, Periodicals, Packages), usually compared with earlier years.",
        "Volume by class is the most basic measure of the postal business. Each class has its own prices, costs and trend, so its total drives USPS planning.",
    ),
    "flows": Topic(
        "Mail flows",
        "Who sends mail to whom: household to household, household to business, business to household and business to business.",
        "The study is about households. Flows show how much of all mail touches a household, and in which direction it travels.",
    ),
    "demographics": Topic(
        "Demographics and mail volume",
        "How much mail a household receives and sends depending on who lives there: income, age, education, home ownership and location.",
        "Mail use depends heavily on life stage and income. These splits explain why totals change and which groups are moving away from mail fastest.",
    ),
    "firstclass": Topic(
        "First-Class Mail",
        "First-Class Mail received and sent by households, broken down by sender sector and by what was inside.",
        "First-Class Mail is USPS's most valuable product and its fastest-shrinking one, so knowing who still sends it, and what, matters most.",
    ),
    "correspondence": Topic(
        "Correspondence",
        "Personal and business letters, cards, invitations and notes: mail sent to communicate rather than to bill or advertise.",
        "Correspondence is the mail most exposed to email, texting and social media. Greeting cards hold up better than letters.",
    ),
    "transactions": Topic(
        "Transactions",
        "Bills, statements, invoices, payments and confirmations, plus how households choose to pay their bills.",
        "Transaction mail moves online as people switch to paperless billing and online or automatic payment. Payment-method shares are an early warning for future volume.",
    ),
    "advertising": Topic(
        "Advertising",
        "Advertising mail (Marketing/Standard Mail and First-Class ads): how much arrives, which industries send it, and whether households read it or respond.",
        "Advertising is the largest share of household mail. Its volume follows marketing budgets, and reading and response rates show whether advertisers will keep mailing.",
    ),
    "periodicals": Topic(
        "Periodicals",
        "Magazines, newspapers and newsletters delivered by mail, and which households receive them.",
        "Periodicals have declined steeply as reading moved online. These tables show which titles and households still rely on print.",
    ),
    "packages": Topic(
        "Packages",
        "Packages and expedited items households receive and send: what's inside, who sent them, which carrier, and why households choose USPS.",
        "Packages are the one area that grew, driven by online shopping. They show how USPS competes with other carriers.",
    ),
    "technology": Topic(
        "Technology and the internet",
        "Household access to computers, email and the internet, and how people use them, including online shopping.",
        "Electronic alternatives are the main reason mail volume falls. Tracking adoption helps explain and anticipate that shift.",
    ),
    "sample": Topic(
        "Survey methodology",
        "How the study's sample was recruited and weighted: postal quarter, recruitment and retrieval status, strata, and weight construction.",
        "These tables describe the survey, not the mail. Use them to judge how representative the sample is; they are not mail trends to forecast.",
    ),
    "trend": Topic(
        "Trend tables",
        "Multi-year series of the study's key measures, one column per year (for example First-Class Mail received by type, bill payment methods, internet access and advertising by sender).",
        "These are the best tables for comparing years and forecasting: one table already holds a decade or more of consistent values.",
    ),
}

# Chapter numbering by report era. FY2002 and FY2003 each had their own layout;
# every report from FY2005 on uses E and chapters 1-7.
CHAPTERS_2002 = {"E": "summary", "1": "volume", "2": "flows", "3": "transactions", "4": "volume", "5": "firstclass",
                 "6": "advertising", "7": "periodicals", "8": "packages", "9": "technology", "10": "sample"}
CHAPTERS_2003 = {"E": "summary", "1": "flows", "2": "volume", "3": "demographics", "4": "firstclass", "5": "transactions",
                 "6": "advertising", "7": "periodicals", "8": "packages", "9": "sample"}
CHAPTERS = {"E": "summary", "1": "volume", "2": "demographics", "3": "correspondence", "4": "transactions",
            "5": "advertising", "6": "periodicals", "7": "packages", "B": "sample"}

# Appendix A sections in the long-format reports (FY2002-FY2023).
APPENDIX_SECTIONS: dict[str, Topic] = {
    "A1": Topic(
        "Total domestic mail",
        "All domestic mail, split into mail that originates in households and in nonhouseholds (businesses, government, organisations), often 1987 against recent years.",
        "It puts household mail in the context of the whole postal system.",
    ),
    "A2": Topic(
        "First-Class Mail in detail",
        "First-Class Mail received and sent, broken down by contents (bills, statements, payments, personal letters, greeting cards…), sender industry and household demographics.",
        "This is the detail behind First-Class Mail's decline: which contents and senders are shrinking, and for which households.",
    ),
    "A3": Topic(
        "Standard (Marketing) Mail in detail",
        "Bulk advertising mail (called Standard Mail until 2017, Marketing Mail since): the content of the mail piece, sender industry, shape, and whether it was opened, read or acted on.",
        "It shows which industries advertise by mail, in what format, and how households treat it.",
    ),
    "A4": Topic(
        "Advertising and how it is treated",
        "Pieces of advertising received per week by income, age and education, and whether households usually read, scan or ignore it, and intend to respond.",
        "Reading and response rates tell advertisers whether mail still works, which drives future advertising volume.",
    ),
    "A5": Topic(
        "Periodicals in detail",
        "Periodicals received, by type of publication and by household.",
        "It shows which kinds of publications and households still rely on print delivery.",
    ),
    "A6": Topic(
        "Packages and expedited mail in detail",
        "Packages and expedited items received and sent, by delivery company, class, sender, contents, income, region and distance.",
        "It shows USPS's share of household package traffic against other carriers, and who drives it.",
    ),
    "A7": Topic(
        "Electronic capability",
        "Household access to email and the internet, by income, education and age of the head of household.",
        "Electronic access is what lets households replace mail, so these splits show where diversion is most likely.",
    ),
    "A8": TOPICS["trend"],
}

# Words in a title that identify its topic (used for A-x appendix tables and unknown numbers).
TOPIC_WORDS = [
    ("sample", r"recruitment|retrieval|postal quarter|strat(a|um)|weight|census region|adjustment factor"),
    ("packages", r"package|expedited|parcel"),
    ("periodicals", r"periodical|magazine|newspaper|publication"),
    ("advertising", r"advertis|\bads?\b|marketing mail|standard mail|response"),
    ("transactions", r"bill|statement|payment|transaction|invoice|payee"),
    ("correspondence", r"correspondence|greeting|personal|letter|card"),
    ("technology", r"internet|e-?mail|electronic|computer|technology|online"),
    ("flows", r"originat|destinat|mail flow"),
    ("demographics", r"income|age of|education|household size|homeownership|msa|demographic"),
    ("volume", r"mail volume|mail received and sent|by class"),
]


# -- categories (dimensions a table breaks its numbers down by) -------------------

CATEGORIES = [
    ("Household income", r"income|\$\d",
     "Rows split by yearly household income (e.g. under $35,000 up to $100,000 or more). Higher-income households receive "
     "much more mail, especially advertising and financial statements, so income shows who mailers target."),
    ("Age of head of household", r"\bage\b|under 35|over 55",
     "Rows split by the age of the person heading the household. Older households still rely on mail for bills and "
     "correspondence; younger ones have moved online fastest."),
    ("Education of head of household", r"education|college|high school",
     "Rows split by the highest education of the head of household. Education tracks closely with income and internet use."),
    ("Home ownership", r"home ?ownership|\bown\b|\brent\b|dwelling",
     "Owners and renters. Owners receive more mail (mortgages, insurance, home services) and move less often."),
    ("Location", r"\bmsa\b|urban|rural|metropolitan|geographic|region",
     "Where the household is: metropolitan area type, urban or rural, or Census region. Delivery costs and local mail habits differ by place."),
    ("Household size / adults", r"household size|size of household|number of adults|\badults\b",
     "How many people or adults live in the household. More adults usually means more mail addressed to the household."),
    ("Employment", r"employment",
     "Employment status of the head of household (employed, retired, etc.). Retired households tend to use mail the most."),
    ("Internet access", r"internet|e-?mail|electronic|type of access|broadband",
     "Whether and how the household is online. Online households are the ones able to replace mail with electronic alternatives."),
    ("Mail class", r"(?<!first-)\bclass(ification)?\b",  # not the "Class" in "First-Class"
     "The kind of postage: First-Class, Marketing (Standard) Mail, Periodicals, Packages. Each class has its own prices, costs and trend."),
    ("Sender or industry", r"sender|sector|industry|merchant|financial|services|nonprofit|charitable|government|payee",
     "Who mailed it: financial firms, service providers (phone, utilities, medical), merchants, charities and political groups, "
     "government. Shows which industries still rely on mail."),
    ("Contents / mail type", r"content|by type|mail type|bills?\b|statements?|greeting",
     "What was inside the mail piece (bill, statement, payment, letter, card, advertisement…). Different contents respond to "
     "different forces, such as online billing or marketing budgets."),
    ("Payment method", r"method|automatic|paying bills|pay bills",
     "How households pay bills: by mail, online, automatic deduction, in person or by phone. A shift away from paying by "
     "mail shows up later as fewer payment envelopes."),
    ("Reading and response", r"treatment|read|scan|respon",
     "What households did with the mail: usually read, read some, scan, or usually don't read, and whether they intend to "
     "respond. A leading indicator for advertisers."),
]

DK_NOTE = ("DK/RF", "Don't know / refused: households that didn't answer that question. Usually small; leave it out when comparing groups.")


# -- units -------------------------------------------------------------------------

UNIT_NOTES = [
    (r"per household per week",
     "Average pieces per household per week, from the household mail diaries. Multiply by 52 for a rough yearly figure."),
    (r"per household per year", "Average pieces per household per year."),
    (r"percent(age)? of (total )?(mail )?pieces|percent of pieces|share",
     "Shares of mail pieces, in percent. The parts of one breakdown add up to about 100."),
    (r"percent(age)? of households", "Share of households, in percent: how many households fall into each answer or group."),
    (r"billions", "National totals, in billions of pieces."),
    (r"millions of households", "Household counts, in millions."),
    (r"millions|units in millions", "National totals, in millions of pieces."),
    (r"growth|% change|percent change", "Changes over time, in percent."),
]
SOURCE_NOTES = [
    (r"recruitment and diary", "Combines both sources: answers from the recruitment interview and the households' mail diaries."),
    (r"diary", "Diary data: households logged every piece of mail as it was received or sent."),
    (r"recruitment", "Recruitment data: answers from the interview households gave when they joined the study."),
]


# -- public API ----------------------------------------------------------------------


def describe(
    fiscal_year: int,
    table_number: str,
    title: Optional[str] = None,
    units: Optional[str] = None,
    subtitle: Optional[str] = None,
    row_groups: Iterable[str] = (),
) -> TableGuide:
    """The guide for one table, from its number, the report year, title, units and row groups."""
    title = title or ""
    section, topic = _section(fiscal_year, table_number, title)
    labels = " ".join(g for g in row_groups if g)
    return TableGuide(
        section=section,
        about=topic.about,
        why=topic.why,
        measures=_measures(" ".join(filter(None, [units, subtitle, title]))),
        categories=_categories(f"{title} {labels}", sample=topic is TOPICS["sample"]),
    )


def topic(fiscal_year: int, table_number: str, title: Optional[str] = None) -> str:
    """The table's subject in a word or two ("Advertising", "Packages"), for grouping tables by topic."""
    return _section(fiscal_year, table_number, title or "")[1].label


def _section(fiscal_year: int, number: str, title: str) -> tuple[str, Topic]:
    number = (number or "").strip()
    appendix = re.match(r"^(A\d)-", number)
    if appendix and appendix.group(1) in APPENDIX_SECTIONS:
        key = appendix.group(1)
        return f"Appendix {key} · {APPENDIX_SECTIONS[key].label}", APPENDIX_SECTIONS[key]
    if re.match(r"^A-\d", number):
        # FY2024+ single appendix: multi-year trend and demographic tables on every topic.
        key = _topic_from_title(title)
        if not key or key == "volume":
            return "Appendix A · Trend tables", TOPICS["trend"]
        return f"Appendix A · Trend tables · {TOPICS[key].label}", _trend_flavoured(TOPICS[key])
    chapter = re.match(r"^([A-Z]|\d+)[.]", number)
    key = chapter.group(1) if chapter else ""
    chapters = CHAPTERS_2002 if fiscal_year <= 2002 else CHAPTERS_2003 if fiscal_year == 2003 else CHAPTERS
    if key in chapters:
        topic = TOPICS[chapters[key]]
        prefix = {"E": "Executive summary", "B": "Appendix B"}.get(key, f"Chapter {key}")
        return (prefix if key == "E" else f"{prefix} · {topic.label}"), topic
    guessed = _topic_from_title(title)
    if guessed:
        return TOPICS[guessed].label, TOPICS[guessed]
    return "Report table", Topic("Report table", "A table from the Household Diary Study report.", "")


def _trend_flavoured(topic: Topic) -> Topic:
    """A topic explained as an appendix trend table: same subject, plus why the yearly columns matter."""
    return Topic(topic.label, topic.about + " Laid out with one column per year.", topic.why + " " + TOPICS["trend"].why)


def _topic_from_title(title: str) -> Optional[str]:
    text = title.lower()
    return next((key for key, pattern in TOPIC_WORDS if re.search(pattern, text)), None)


def _measures(text: str) -> list[str]:
    text = text.lower()
    notes = [note for pattern, note in UNIT_NOTES if re.search(pattern, text)][:2]
    source = next((note for pattern, note in SOURCE_NOTES if re.search(pattern, text)), None)
    return notes + ([source] if source else [])


def _categories(text: str, *, sample: bool) -> list[tuple[str, str]]:
    lowered = text.lower()
    found = [(name, why) for name, pattern, why in CATEGORIES if re.search(pattern, lowered)]
    if sample:
        found = [c for c in found if c[0] not in ("Contents / mail type", "Reading and response")]
    if re.search(r"\bdk/rf\b|don.t know", lowered):
        found.append(DK_NOTE)
    return found
