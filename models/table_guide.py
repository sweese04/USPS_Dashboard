"""Plain-English background for any HDS report table (shown on Trends' As printed tab).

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
        "The executive summary gathers the headline numbers from the chapters that follow it: how much mail households receive "
        "and send in total, how that mail divides between the main classes, and how those totals have changed since earlier years.",
        "It is the quickest way to understand the year as a whole. Each number here is worked out in more detail in a chapter "
        "table, so use the summary to get your bearings and the chapter tables when you need the full breakdown.",
    ),
    "volume": Topic(
        "Overall mail volume",
        "These tables show national mail volume broken down by mail class: First-Class Mail, Marketing Mail (called Standard Mail "
        "before 2017), Periodicals and packages. They are usually printed alongside earlier years so the change is easy to see.",
        "Volume by class is the most basic measure of the postal business. Each class has its own prices, costs and long-term "
        "direction, so the total for each one feeds directly into how the Postal Service plans its staffing, equipment and prices.",
    ),
    "flows": Topic(
        "Mail flows",
        "These tables describe who sends mail to whom: from one household to another, from households to businesses, from "
        "businesses to households, and from one business to another.",
        "The Household Diary Study is about households, so these flows show how much of all the mail in the country passes through "
        "a household at some point, and in which direction it travels. They put household mail in the context of the whole system.",
    ),
    "demographics": Topic(
        "Demographics and mail volume",
        "These tables show how much mail a household receives and sends depending on who lives there, broken down by income, age, "
        "education, home ownership and where the household is located.",
        "How much mail a household uses depends heavily on its life stage and income. Splitting the totals this way helps explain "
        "why national figures change, and shows which groups of households are moving away from the mail fastest.",
    ),
    "firstclass": Topic(
        "First-Class Mail",
        "These tables cover the First-Class Mail that households receive and send, broken down by the kind of organization that sent "
        "it and by what was inside, such as bills, statements, payments and personal letters.",
        "First-Class Mail is the Postal Service's most valuable product and also its fastest-shrinking one. Knowing who still sends "
        "it, and what they send, is central to understanding the Postal Service's finances.",
    ),
    "correspondence": Topic(
        "Correspondence",
        "These tables cover personal and business letters, greeting cards, invitations and notes: mail sent to communicate, rather "
        "than to send a bill or to advertise.",
        "Correspondence is the kind of mail most exposed to email, text messages and social media, so it shows clearly how "
        "communication habits change. Greeting cards and invitations tend to hold up better than everyday letters.",
    ),
    "transactions": Topic(
        "Transactions",
        "These tables cover bills, statements, invoices, payments and confirmations, along with how households choose to pay their "
        "bills: by mail, online, by automatic deduction, in person or by phone.",
        "Transaction mail moves online as people switch to paperless billing and to online or automatic payment. The share of bills "
        "paid by mail is an early warning for future mail volume, because each payment moved online is one fewer envelope.",
    ),
    "advertising": Topic(
        "Advertising",
        "These tables cover advertising mail, sent as Marketing Mail (formerly Standard Mail) or as First-Class Mail: how much arrives, "
        "which industries send it, and whether households read it or plan to respond.",
        "Advertising is the largest share of household mail. Its volume rises and falls with marketing budgets, and reading and "
        "response rates show whether advertisers are likely to keep choosing the mail over other ways of reaching customers.",
    ),
    "periodicals": Topic(
        "Periodicals",
        "These tables cover magazines, newspapers and newsletters delivered by mail, and which kinds of households receive them.",
        "Periodicals have declined steeply as reading has moved to websites and apps. These tables show which kinds of publications, "
        "and which households, still rely on print copies delivered by mail.",
    ),
    "packages": Topic(
        "Packages",
        "These tables cover the packages and expedited items that households receive and send: what is inside, who sent them, which "
        "delivery company carried them, and why households choose the Postal Service when they ship.",
        "Packages are the one part of household mail that has grown, driven mainly by online shopping. These tables show how the "
        "Postal Service competes with private carriers for that growing business.",
    ),
    "technology": Topic(
        "Technology and the internet",
        "These tables cover household access to computers, email and the internet, and how people use them, including for paying "
        "bills and shopping online.",
        "Electronic alternatives are the main reason mail volume falls. Tracking how quickly households adopt them helps explain past "
        "changes in the mail and anticipate the ones still to come.",
    ),
    "sample": Topic(
        "Survey methodology",
        "These tables describe how the study's sample of households was recruited and weighted: the postal quarter, recruitment and "
        "diary return rates, sampling strata, and how the weights that scale the sample up to the whole country were built.",
        "These tables describe the survey itself rather than the mail. Use them to judge how representative the sample is and how "
        "much confidence to place in the other tables; they are not mail trends and shouldn't be forecast.",
    ),
    "trend": Topic(
        "Trend tables",
        "These tables print the study's key measures over many years, with one column per year. Examples include First-Class Mail "
        "received by type, bill payment methods, internet access and advertising by sender.",
        "These are the best tables for comparing years and for forecasting, because a single table already holds a decade or more of "
        "values measured in the same way.",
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
        "These tables cover all domestic mail, split into mail that starts in households and mail that starts elsewhere (businesses, "
        "government and other organizations), often comparing the 1987 baseline with recent years.",
        "They put household mail in the context of the whole postal system, showing how large a part of all mail households account for.",
    ),
    "A2": Topic(
        "First-Class Mail in detail",
        "These tables break First-Class Mail received and sent down by contents (bills, statements, payments, personal letters, "
        "greeting cards and more), by the industry that sent it, and by household characteristics.",
        "This is the detail behind First-Class Mail's decline: which contents and which senders are shrinking, and for which kinds of households.",
    ),
    "A3": Topic(
        "Standard (Marketing) Mail in detail",
        "These tables cover bulk advertising mail, called Standard Mail until 2017 and Marketing Mail since: what the mail piece "
        "contained, which industry sent it, its shape, and whether it was opened, read or acted on.",
        "They show which industries advertise by mail, in what format, and how households treat what they receive.",
    ),
    "A4": Topic(
        "Advertising and how it is treated",
        "These tables show how many advertising pieces households receive each week by income, age and education, whether households "
        "usually read, scan or ignore advertising, and whether they intend to respond.",
        "Reading and response rates tell advertisers whether mail still works for them, and that decides how much advertising mail is sent in future.",
    ),
    "A5": Topic(
        "Periodicals in detail",
        "These tables show the periodicals households receive, broken down by the type of publication and by the kind of household.",
        "They show which kinds of publications, and which households, still rely on print delivery.",
    ),
    "A6": Topic(
        "Packages and expedited mail in detail",
        "These tables break packages and expedited items received and sent down by delivery company, mail class, sender, contents, "
        "household income, region and distance travelled.",
        "They show the Postal Service's share of household package traffic compared with other carriers, and which households drive it.",
    ),
    "A7": Topic(
        "Electronic capability",
        "These tables show household access to email and the internet, broken down by income, education and the age of the head of household.",
        "Electronic access is what allows households to replace mail, so these breakdowns show where that replacement is most likely to happen next.",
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
     "The rows are split by yearly household income, for example from under $35,000 up to $100,000 or more. Higher-income "
     "households receive much more mail, especially advertising and financial statements, so income shows who mailers are trying to reach."),
    ("Age of head of household", r"\bage\b|under 35|over 55",
     "The rows are split by the age of the person who heads the household. Older households still rely on the mail for bills and "
     "correspondence, while younger households have moved online the fastest."),
    ("Education of head of household", r"education|college|high school",
     "The rows are split by the highest level of education of the head of household. Education tracks closely with income and with "
     "internet use, so it often moves in step with those breakdowns."),
    ("Home ownership", r"home ?ownership|\bown\b|\brent\b|dwelling",
     "The rows compare homeowners with renters. Owners receive more mail, such as mortgage statements, insurance and home services "
     "advertising, and they move less often, so mailers can reach them more reliably."),
    ("Location", r"\bmsa\b|urban|rural|metropolitan|geographic|region",
     "The rows are split by where the household is: the type of metropolitan area, urban or rural, or Census region. Delivery costs "
     "and local mail habits both differ from place to place."),
    ("Household size / adults", r"household size|size of household|number of adults|\badults\b",
     "The rows are split by how many people, or how many adults, live in the household. More adults usually means more mail "
     "addressed to the household, because each adult has their own bills, accounts and correspondence."),
    ("Employment", r"employment",
     "The rows are split by the employment status of the head of household, such as employed or retired. Retired households tend "
     "to use the mail the most."),
    ("Internet access", r"internet|e-?mail|electronic|type of access|broadband",
     "The rows are split by whether, and how, the household is online. Online households are the ones able to replace mail with "
     "email, online bill payment and other electronic alternatives."),
    ("Mail class", r"(?<!first-)\bclass(ification)?\b",  # not the "Class" in "First-Class"
     "The rows are split by the kind of postage used: First-Class Mail, Marketing Mail (formerly Standard Mail), Periodicals or "
     "packages. Each class has its own prices, costs and long-term trend."),
    ("Sender or industry", r"sender|sector|industry|merchant|financial|services|nonprofit|charitable|government|payee",
     "The rows are split by who mailed it: financial firms, service providers such as phone, utility and medical companies, "
     "merchants, charities and political groups, or government. This shows which industries still rely on the mail."),
    ("Contents / mail type", r"content|by type|mail type|bills?\b|statements?|greeting",
     "The rows are split by what was inside the mail piece, such as a bill, statement, payment, letter, card or advertisement. "
     "Different contents respond to different forces: bills to online billing, for example, and advertising to marketing budgets."),
    ("Payment method", r"method|automatic|paying bills|pay bills",
     "The rows are split by how households pay their bills: by mail, online, by automatic deduction, in person or by phone. A shift "
     "away from paying by mail shows up later as fewer payment envelopes in the mail stream."),
    ("Reading and response", r"treatment|read|scan|respon",
     "The rows are split by what households did with the mail: usually read it, read some, scanned it or usually didn't read it, "
     "and whether they intended to respond. These answers are an early signal for advertisers of whether mail still works."),
]

DK_NOTE = ("DK/RF", "\"Don't know\" or \"refused\": households that didn't answer that question. This group is usually small, and it "
                    "is best left out when comparing the other groups with each other.")


# -- units -------------------------------------------------------------------------

UNIT_NOTES = [
    (r"per household per week",
     "The numbers are average pieces per household per week, taken from the households' mail diaries. Multiply by 52 for a rough yearly figure."),
    (r"per household per year", "The numbers are average pieces per household per year."),
    (r"percent(age)? of (total )?(mail )?pieces|percent of pieces|share",
     "The numbers are shares of mail pieces, in percent. The parts of one breakdown add up to about 100."),
    (r"percent(age)? of households", "The numbers are shares of households, in percent: how many households, out of every hundred, fall into each answer or group."),
    (r"billions", "The numbers are national totals for all households, in billions of pieces."),
    (r"millions of households", "The numbers are counts of households, in millions."),
    (r"millions|units in millions", "The numbers are national totals for all households, in millions of pieces."),
    (r"growth|% change|percent change", "The numbers are changes over time, in percent."),
]
SOURCE_NOTES = [
    (r"recruitment and diary", "The table combines both of the study's sources: answers from the recruitment interview and the households' mail diaries."),
    (r"diary", "Diary data: households in the study logged every piece of mail as they received or sent it, so these numbers count actual pieces rather than people's estimates."),
    (r"recruitment", "Recruitment data: answers from the interview households gave when they joined the study, so these numbers reflect what people reported about their habits."),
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
    return "Report table", Topic("Report table", "A table from the Household Diary Study report. Its number and title don't match any of "
                                                   "the report sections the dashboard recognizes, so no background is available for it.", "")


def _trend_flavoured(topic: Topic) -> Topic:
    """A topic explained as an appendix trend table: same subject, plus why the yearly columns matter."""
    return Topic(topic.label, topic.about + " This table is laid out with one column per year.", topic.why + " " + TOPICS["trend"].why)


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
