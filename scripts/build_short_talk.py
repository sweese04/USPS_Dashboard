"""Build "ChallengeX - 15 Minute Presentation.pptx": a ~12-minute talk on the PDF pipeline and the dashboard, in the deep dive's look.

    python scripts/build_short_talk.py              # numbers from screenshots/deck/deck_data.json, as build_deep_dive.py
    python scripts/build_short_talk.py --refresh    # work the numbers out again from the live data, git and the logs
    python -m scripts.deep_dive.render "ChallengeX - 15 Minute Presentation.pptx" screenshots/deck/render_15min

Two parts, no dividers: I. the PDF pipeline, II. the dashboard. Eight slides are the deep dive's own (scripts/deep_dive/), relabelled
through style.KICKERS and given shorter notes; five are new here (title, overview, proof, home, Topics & Trends, close).
Every slide's notes start with its time and the running total: about 12 minutes, leaving 3 for questions.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.deep_dive import assets, data  # noqa: E402
from scripts.deep_dive import slides_1 as s1  # noqa: E402
from scripts.deep_dive import slides_2 as s2  # noqa: E402
from scripts.deep_dive import style as st  # noqa: E402
from scripts.deep_dive.deck import Ctx  # noqa: E402

OUT = ROOT / "ChallengeX - 15 Minute Presentation.pptx"
PDF_PAGE = ROOT / "screenshots" / "deck" / "pdf_fy2023_p82.png"   # the printed table the talk follows: FY2023, Table A8-6
PDF_CROP = (97, 133, 1783, 885)                                     # the table's box on that page, in the PNG's pixels

# The deep dive's part labels, renamed for a talk in two parts.
st.DECK_NAME = "The dashboard & the PDF pipeline"
st.KICKERS.update({
    "I · The problem": "The problem", "IV · The PDF pipeline": "I · The PDF pipeline", "IV · Clean-up & linking": "I · Joining the years",
    "V · Sources": "II · Sources", "V · Forecasting": "II · Forecasting", "IV · The pipeline today": "I + II · The next report",
})


def pdf_page() -> Path:
    """FY2023 report, PDF page 82 (Table A8-6, shares of bills paid by method) as a PNG, rendered once from pdf/."""
    if not PDF_PAGE.exists():
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(ROOT / "pdf" / "FY+2023+Household+Diary+Study.pdf"))
        pdf[81].render(scale=2.5).to_pil().save(PDF_PAGE)
        pdf.close()
    return PDF_PAGE


# -- new slides ------------------------------------------------------------------------------------------------------------

def title(ctx: Ctx) -> None:
    """The title slide: the seal, the name, and a faint line of real mail volume behind it."""
    s = ctx.new("dark", footer=False)
    d = ctx.d
    total = d["topics"]["series"]["household-share-of-mail"]["lines"]["All mail (Postal Service total)"]
    cats = st.years_axis([total["years"]])
    ch = st.line_chart(s, -0.2, 4.85, st.SW + 0.4, 2.1, cats, [
        {"name": "All mail", "values": st.on_axis(cats, total["years"], total["values"]), "color": st.BRASS, "width": 2.5, "label": False},
    ], labels=None, objname="Decorative mail-volume line")
    s1._faint_lines(ch, 0.45)  # noqa: SLF001 - the deep dive's own title treatment
    st.picture(s, assets.emblem(), (st.SW - 1.45) / 2, 0.55, 1.45, 1.45, objname="Seal")
    st.plate(s, (st.SW - 5.0) / 2, 2.25, 5.0, 0.38, "Dashboard & PDF pipeline  ·  December 2026", size=10.5)
    st.text(s, 0.5, 2.78, st.SW - 1.0, 1.0, [[("ChallengeX Analytics", {"spacing": 1.5})]], size=54, color=st.WHITE, font=st.HEAD,
            align="c", anchor="m", objname="Title")
    st.text(s, 0.5, 3.8, st.SW - 1.0, 0.6, "Four decades of household mail, made explorable", size=24, color=st.ENGRAVED, font=st.HEAD,
            italic=True, align="c")
    st.rule(s, (st.SW - 2.2) / 2, 4.55, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 4.68, st.SW - 1.0, 0.4,
            f"The USPS Household Diary Study  ·  {len(d['db']['reports'])} annual reports  ·  {d['db']['cells']:,} printed numbers  ·  "
            f"{d['db']['year_lo']}–{d['db']['year_hi']}", size=13.5, color=st.MUTED_ON_DARK, align="c")
    st.text(s, 0.5, 6.55, st.SW - 1.0, 0.4,
            [[("Code Indigo", {"font": st.BODY_BOLD, "color": st.ENGRAVED}), ("   ·   Seth Weese   ·   Mentor: Jay Lee   ·   "
              "George Mason University, Challenge X", {})]], size=13, color=st.MUTED_ON_DARK, align="c")


def overview(ctx: Ctx) -> None:
    """Slide: the printed table and the same numbers in the dashboard, with the two parts of the talk under them."""
    s = ctx.new()
    d = ctx.d
    db, ins, t = d["db"], d["insights"], d["topics"]
    st.header(s, "Overview", "From a printed page to a dashboard you can check")
    top, h = 2.12, 3.0
    pw = h * PDF_CROP[2] / PDF_CROP[3]
    dw = h * 1440 / 890
    dx = st.SW - st.MX - dw
    st.text(s, st.MX, 1.72, pw, 0.3, [[("As printed  ·  ", {"font": st.BODY_BOLD, "color": st.BRONZE_INK, "italic": False}),
                                       ("FY2023 report, Table A8-6, PDF page 82", {})]], size=11, color=st.INK3, italic=True)
    st.screenshot(s, str(pdf_page()), PDF_CROP, st.MX, top, pw, objname="The printed table: FY2023, Table A8-6, page 82")
    st.text(s, dx, 1.72, dw, 0.3, [[("In the dashboard  ·  ", {"font": st.BODY_BOLD, "color": st.BRONZE_INK, "italic": False}),
                                    ("Topics → How bills get paid", {})]], size=11, color=st.INK3, italic=True)
    st.screenshot(s, "topic_bills.png", (0, 0, 1440, 890), dx, top, dw, objname="The same numbers in Topics: How bills get paid")
    gap_mid = (st.MX + pw + dx) / 2
    for k in range(2):
        st.chevron(s, gap_mid - 0.38 + k * 0.32, top + h / 2 - 0.3, 0.42, 0.6, fill=st.BRASS, opacity=0.55 + 0.45 * k)
    parts = [(st.MX, pw, "Part I  ·  The PDF pipeline", [(f"{db['pages']:,}", "PDF pages read"), (f"{db['tables']:,}", "tables found"),
                                                          (f"{db['cells']:,}", "cells, each with its printed text")]),
             (dx, dw, "Part II  ·  The dashboard", [(f"{t['graphs']}", "curated Topics graphs"), (f"{ins['series']:,}", "series scored"),
                                                    ("1 click", "from a number to its page")])]
    y = 5.42
    for x, w, label, stats in parts:
        st.card(s, x, y, w, 1.42)
        st.plate(s, x + 0.18, y + 0.15, 2.75, 0.3, label, size=9)
        st.text(s, x + w - 1.6, y + 0.15, 1.42, 0.3, "about 5 min", size=10, color=st.INK3, italic=True, align="r", anchor="m")
        cw = (w - 0.36) / len(stats)
        for i, (v, lab) in enumerate(stats):
            st.text(s, x + 0.18 + i * cw, y + 0.52, cw - 0.1, 0.45, v, size=22, color=st.NAVY, font=st.HEAD, bold=True, anchor="m")
            st.text(s, x + 0.18 + i * cw, y + 0.97, cw - 0.1, 0.4, lab, size=10.5, color=st.INK2, line=1.0)


def proof(ctx: Ctx) -> None:
    """Slide: one row per printed cell, kept with its raw text; cells printed twice agree 94.3% of the time; issues logged."""
    s = ctx.new()
    c, db = ctx.d["checks"], ctx.d["db"]
    st.header(s, "I · Proving it", "Every cell keeps its printed text, and the data checks itself")
    # left: the data model
    st.card(s, st.MX, 1.8, 6.55, 5.0)
    st.text(s, st.MX + 0.22, 1.93, 6.1, 0.35, f"One row per printed cell  (4 of {db['cells']:,})", size=14, color=st.NAVY, font=st.BODY_BOLD)
    rows = [["Report", "Table", "Row", "Year", "Raw text", "Value", "Unit"]]
    for r in c["sample"]:
        rows.append([r["report_id"], r["table_number"], r["row_label"].replace("Internet using ", ""), str(r["period_year"]),
                     r["raw_text"], f"{r['value']:g}", r["unit"] or ""])
    st.table(s, st.MX + 0.22, 2.4, 6.1, 1.85, rows, col_w=(0.95, 0.72, 1.33, 0.68, 0.92, 0.75, 0.75), size=11, row_h=0.37,
             objname="hds_values sample")
    ideas = [("Raw text beside the number", "'47%' is stored as printed, next to 47 and its unit: every parse can be checked."),
             ("Data year ≠ report year", "The FY2023 report prints 2010–2023; each value carries the year it describes."),
             ("Every edition kept", "A restated year has one row per edition; pages show the newest and flag the change.")]
    y = 4.5
    for head, body in ideas:
        st.circle(s, st.MX + 0.25, y + 0.09, 0.16, fill=st.BRASS)
        st.text(s, st.MX + 0.55, y, 5.8, 0.3, head, size=13, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, st.MX + 0.55, y + 0.3, 5.8, 0.36, body, size=11.5, color=st.INK2, line=1.0)
        y += 0.74
    # right: the self-check and the issues log
    x0, w0 = 7.35, st.SW - st.MX - 7.35
    st.card(s, x0, 1.8, w0, 5.0)
    st.doughnut(s, x0 + 0.12, 1.92, 2.5, [c["agree"], c["pairs"] - c["agree"]], [st.NAVY, st.BRASS_LIGHT], hole=70,
                cats=["Agree", "Differ"], objname="Agreement doughnut")
    st.text(s, x0 + 0.12, 2.83, 2.5, 0.45, f"{c['agree_pct']}%", size=22, color=st.NAVY, font=st.HEAD, bold=True, align="c", anchor="m")
    st.text(s, x0 + 0.12, 3.25, 2.5, 0.3, "agree", size=11, color=st.INK3, align="c")
    st.text(s, x0 + 2.8, 2.05, w0 - 3.0, 2.4, [
        {"runs": [(f"{c['agree']:,}", {"font": st.HEAD, "bold": True, "size": 22, "color": st.NAVY})], "after": 2},
        {"runs": f"of {c['pairs']:,} pairs of the same cell, printed in two editions, match exactly.", "after": 8},
        {"runs": "The rest are USPS restatements, such as FY2018 revising a 2001 share from 32% to 34%.", "size": 10.5,
         "color": st.INK3, "italic": True},
    ], size=11.5, color=st.INK2, line=1.05)
    st.rule(s, x0 + 0.22, 4.55, w0 - 0.44, color=st.LINE_STRONG, width=0.75)
    issues = db["issues"]
    st.text(s, x0 + 0.22, 4.68, w0 - 0.44, 0.35, f"{sum(issues.values()):,} issues, logged in the open, never guessed", size=13,
            color=st.NAVY, font=st.BODY_BOLD)
    shown = [(issues.get("continuation", 0), "continued tables joined"), (issues.get("uncaptioned_grid", 0), "grids with no caption"),
             (issues.get("cell", 0), "cells we couldn't read")]
    cw = (w0 - 0.44) / 3
    for i, (v, lab) in enumerate(shown):
        st.text(s, x0 + 0.22 + i * cw, 5.12, cw - 0.1, 0.45, f"{v:,}", size=22, color=st.RED if i == 2 else st.BRASS, font=st.HEAD,
                bold=True, anchor="m")
        st.text(s, x0 + 0.22 + i * cw, 5.58, cw - 0.1, 0.45, lab, size=10.5, color=st.INK2, line=1.0)
    st.text(s, x0 + 0.22, 6.18, w0 - 0.44, 0.5, "All on the Data Quality page. Scanned reports (FY2000, FY2001) wait for OCR.", size=10.5,
            color=st.INK3, italic=True, line=1.02)


def home(ctx: Ctx) -> None:
    """Slide: the Dashboard home page (My dashboard tab) and what each of its tabs is for."""
    s = ctx.new()
    t = ctx.d["topics"]
    st.header(s, "II · The dashboard", "The Dashboard: headline numbers, and a board of your own")
    st.screenshot(s, "mine.png", (0, 0, 1440, 900), st.MX, 1.75, 7.9, objname="Screenshot: the Dashboard, My dashboard tab")
    tabs = [("Outlook", "The default: every series' ten-year projection, ranked, with a number-checked AI summary."),
            ("Topics", f"{t['graphs']} curated graphs in {len(t['per_topic'])} topics: the quick read."),
            ("My dashboard", "Shown here: tiles, charts, risers and fallers, and 'What changed'. Each person arranges their own."),
            ("What if", "Describe a future in plain words; see every series' path under it."),
            ("About", "How each tab works, step by step, as on every page.")]
    y = 1.75
    for i, (head, body) in enumerate(tabs):
        st.number(s, 8.85, y + 0.03, 0.42, i + 1, size=13, tone="enamel" if head == "My dashboard" else "brass")
        st.text(s, 9.38, y, 3.4, 0.35, head, size=15, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, 9.38, y + 0.36, 3.35, 0.75, body, size=11.5, color=st.INK2, line=1.03)
        y += 1.02 if len(body) > 55 else 0.84


def topics_trends(ctx: Ctx) -> None:
    """Slide: Topics (the quick read, for everyone) beside Trends → Insights (every series scored, for analysts)."""
    s = ctx.new()
    t, ins = ctx.d["topics"], ctx.d["insights"]
    st.header(s, "II · Topics & Trends", f"Topics for a quick read; Trends for all {ins['series']:,} series")
    w = (st.SW - 2 * st.MX - 0.3) / 2
    cols = [("topics.png", "Topics  ·  for everyone",
             f"{t['graphs']} curated graphs in {len(t['per_topic'])} topics. Each follows one measure through every edition, joined across "
             "renamings (Standard Mail became Marketing Mail), with a caveat where the definition changes."),
            ("insights.png", "Trends  ·  for analysts",
             f"Insights scores every row of every table on its move, its surprise against the forecast, its outlook and that outlook's "
             f"revision: about {ins['seconds']:.0f} s per data version. Every table can also be read exactly as printed.")]
    for i, (shot, head, body) in enumerate(cols):
        x = st.MX + i * (w + 0.3)
        h = st.screenshot(s, shot, (0, 0, 1440, 900), x, 1.8, w)
        st.text(s, x, 1.8 + h + 0.2, w, 0.4, head, size=17, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x, 1.8 + h + 0.62, w, 0.95, body, size=12, color=st.INK2, line=1.07)


def close(ctx: Ctx) -> None:
    """The closing slide: questions, the project's numbers, and the credits."""
    s = ctx.new("dark", footer=False)
    d = ctx.d
    st.picture(s, assets.emblem(), (st.SW - 1.3) / 2, 0.9, 1.3, 1.3, objname="Seal")
    st.text(s, 0.5, 2.45, st.SW - 1.0, 1.1, "Questions?", size=60, color=st.WHITE, font=st.HEAD, align="c", anchor="m", objname="Title")
    st.rule(s, (st.SW - 2.2) / 2, 3.7, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 3.9, st.SW - 1.0, 0.6, "Four decades of household mail, made explorable", size=22, color=st.ENGRAVED, font=st.HEAD,
            italic=True, align="c")
    facts = [(f"{len(d['db']['reports'])}", "annual reports"), (f"{d['db']['cells']:,}", "printed numbers"),
             (f"{d['checks']['agree_pct']}%", "agree across editions"), (f"{d['checks']['links']}", "links across the redesign"),
             (f"{d['topics']['graphs']}", "Topics graphs"), (f"{d['insights']['series']:,}", "series scored")]
    w = 2.0
    x0 = (st.SW - len(facts) * w) / 2
    for i, (v, label) in enumerate(facts):
        st.text(s, x0 + i * w, 4.85, w, 0.55, v, size=26, color=st.ENGRAVED, font=st.HEAD, bold=True, align="c", anchor="m")
        st.text(s, x0 + i * w, 5.4, w, 0.3, label, size=11, color=st.MUTED_ON_DARK, align="c")
    st.text(s, 0.5, 6.55, st.SW - 1.0, 0.4, [[("Code Indigo", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
                                               ("   ·   github.com/sweese04/USPS_Dashboard   ·   Mentor: Jay Lee   ·   "
                                                "George Mason University, Challenge X", {})]], size=12.5, color=st.MUTED_ON_DARK, align="c")


# -- speaker notes (each slide's time is added in front) -------------------------------------------------------------------

def _n_title(d: dict) -> str:
    total = d["topics"]["series"]["household-share-of-mail"]["lines"]["All mail (Postal Service total)"]
    return f"""
    Good afternoon. I'm Seth Weese from team Code Indigo, and this is ChallengeX Analytics.

    The faint gold line behind the title is real data: total US mail volume, from about {total['values'][0]:.0f} billion pieces in
    {total['years'][0]} to about {total['values'][-1]:.0f} billion in {total['years'][-1]}. In the next twelve minutes: how we got numbers
    like that out of {len(d['db']['reports'])} annual PDF reports, and the dashboard that makes them explorable.
    """


def _n_problem(d: dict) -> str:
    return f"""
    The Postal Service has asked American households how they use the mail every year since 1987: the Household Diary Study. But the
    answers only exist as thick PDF reports, {d['db']['pages']:,} pages in the set we have.

    On the left is a real example: First-Class bills households received in the year 2000. The FY2010 report printed 12,618 million,
    FY2016 printed 13,287 million, and FY2018 12,465 million. Same year, same measure, three numbers, because USPS restates the past.

    On the right, the five problems that creates. It's only PDFs: tables drawn as text and lines. Later editions restate earlier
    years. Things get renamed: Standard Mail became Marketing Mail. FY2024 redesigned the tables, from pieces per household per week to
    billions of pieces. And tables break: split across pages, or printed side by side.

    Our rule: keep every edition's value, show the newest, and say when it was revised.
    """


def _n_overview(d: dict) -> str:
    db = d["db"]
    return f"""
    Here's the whole project on one slide. On the left, a real page: Table A8-6 in the FY2023 report, shares of bills paid by method,
    exactly as printed. On the right, its Mail and Electronic figures in the dashboard, joined with every other edition into one line
    each from 2000 to 2025.

    The talk has two halves. Part one is the pipeline that gets from left to right: {db['pages']:,} pages read, {db['tables']:,} tables
    found, {db['cells']:,} cells, each kept with the text it was printed as. Part two is the dashboard: what people see, and how any
    number gets back to its printed page in one click.
    """


def _n_pipeline(d: dict) -> str:
    db = d["db"]
    return f"""
    The pipeline runs in seven steps; follow the arrows.

    One: a quick pre-scan finds every table caption and every sideways page. Two: pdfplumber traces the ruled lines that draw each table.
    Three: each grid is matched to the caption above it, only within its own column, because the older reports print two tables side by
    side. Four: clean-up of shaded rows, merged cells, and tables continued onto the next page.

    Five: normalize. Multi-level headers are flattened, year columns become the year a value describes, and section rows become groups.
    Six: parse. "1,277" becomes 1277, "11%" becomes 11 percent, and the original text is always kept next to the number. Seven: load it
    all into DuckDB in one step, with every problem logged rather than guessed.

    The result: {db['tables']:,} tables and {db['cells']:,} cells.
    """


def _n_hardcases(d: dict) -> str:
    return f"""
    Most pages behave. The time went into the ones that don't.

    Landscape tables on sideways pages come out sideways unless you read the page's rotation and turn the grid back. Some editions draw
    table lines that miss each other by a hundred-thousandth of a point: invisible to the eye, but the cells never close, so we snap them
    together. Two tables side by side under two captions: a caption may only claim the grid beneath it. Shaded rows leave zero-width
    phantom columns, which are merged back. Tables that continue across pages are joined: {d['db']['issues'].get('continuation', 0)} of
    them, each logged. And titles with years in them change every edition, so each title becomes a key that follows one table for twenty
    years.
    """


def _n_proof(d: dict) -> str:
    c, issues = d["checks"], d["db"]["issues"]
    return f"""
    Two decisions make the data trustworthy. On the left: every printed cell becomes one row, with its report, table, row, the year it
    describes, and the raw text exactly as printed beside the parsed number. These four rows are the Mail and mobile-phone figures from
    the page on the overview slide. Because the raw text is kept, every parsing mistake can be found and every number checked.

    On the right: with no answer key, how do we know the extraction is right? The reports reprint earlier years, so many cells are printed
    more than once. Of {c['pairs']:,} pairs of the same cell printed in two editions, {c['agree']:,} match exactly: {c['agree_pct']}
    percent. Spot checks of the rest found real USPS restatements, not extraction errors.

    And whatever we couldn't read is logged in the open: {sum(issues.values()):,} issues on the Data Quality page, only
    {issues.get('cell', 0)} of them unreadable cells. Nothing is filled in by guesswork.
    """


def _n_linking(d: dict) -> str:
    return f"""
    Two clean-up jobs made the long trends possible. On the left: tables printed in pieces, side by side or stacked across a page break,
    came out as separate tables. Version 2 of the data merged 585 of them, through the same review as any other change, and all
    {d['db']['cells']:,} cells came through unchanged.

    On the right: the FY2024 redesign switched to billions of pieces, new names and merged categories, which would break every trend.
    {d['checks']['links']} explicit links carry the older series into the new layout: weekly per-household figures times 52 times
    households, renamed rows carried over, merged categories summed. They're worked out in memory, never written over the printed data,
    and every carried value still points at its page.

    (Running long? Skip this slide, and mention the FY2024 redesign in one sentence on the Topics slide.)
    """


def _n_home(d: dict) -> str:
    return f"""
    Part two: the dashboard. This is the home page, the Dashboard, on its My dashboard tab. Along the top, headline tiles: all mail
    received, First-Class Mail, packages, bills paid electronically and by mail, households online, each with its change and a
    sparkline. Below them, charts of Topics graphs, the top insights, and "What changed": sentences worked out in code from the numbers.

    Each person customises it: add, move, resize or remove cards, and the layout is saved to their own account.

    The other tabs: Outlook, the default, with every series' ten-year projection and an AI summary whose numbers are checked;
    Topics, the {d['topics']['graphs']} curated graphs; What if, where you describe a future and see every series under it; and About,
    which explains each tab step by step.
    """


def _n_topics_trends(d: dict) -> str:
    t, ins = d["topics"], d["insights"]
    return f"""
    Two ways into the data. Topics, on the left, is for everyone: {t['graphs']} curated graphs in {len(t['per_topic'])} topics, from mail
    volume to bills, packages and households online. Each follows one measure through every edition, joined across renamings, with a
    caveat where the definition changes, so nobody mistakes a renaming for a real jump.

    Trends, on the right, is for analysts. Its Insights tab scores every row of every table, {ins['series']:,} series, like a market's
    movers: how much each moved, how far its latest value landed from its forecast, where it's heading, and how much that outlook changed
    since the last data version. The scan runs in the background, about {ins['seconds']:.0f} seconds each time the data changes. Other
    Trends tabs show any table over time with forecasts, and every table exactly as printed.
    """


def _n_traceable(d: dict) -> str:
    return """
    This is what ties the two halves together. Every view of table data, whether a chart, a table, a card or an AI answer, says where its
    numbers were printed: which report, which table, which page. One click opens that exact page in the dashboard's own PDF viewer, in
    the same tab, and Back returns you.

    This is page 82 of the FY2023 report again, the table from the start of the talk. Anyone can check any number with their own eyes,
    and that's only possible because the pipeline kept the page for every cell.
    """


def _n_forecast(d: dict) -> str:
    f = d["forecast"]
    sc = f["scores"]
    return f"""
    Looking ahead, honestly. There are five simple formulas: a straight line, compound growth, a damped trend, a recent average and the
    last value. Each series picks its own by a back-test: hide its last few years, fit every formula on the rest, and keep whichever
    predicted the hidden years best.

    For the share of bills paid by mail, hiding the last {f['holdout']} years, compound growth missed by about
    {sc['compound']['mae']:.1f} points on average, the damped trend {sc['damped']['mae']:.1f}, and the straight line
    {sc['linear']['mae']:.1f}, which would run below zero. So compound growth wins: about {f['f_values'][0]:.0f} percent next year,
    falling to about {f['f_values'][-1]:.0f} percent by {f['f_years'][-1]}. The shaded band is the 80 percent likely range, widening the
    further out it goes.

    Every forecast page shows this working, and the Outlook tab runs it for every series.
    """


def _n_next_report(d: dict) -> str:
    return """
    Finally, what happens when the next annual report arrives. The pipeline isn't a script that ran once; it runs inside the dashboard.
    Anyone can publish the PDF to the Report Library. "Extract its tables" runs the same extraction code, stores the result with a
    fingerprint, and turns it into a draft change request. A reviewer who isn't the author approves it, and a new data version goes live
    on every page.

    And so that new reports read cleanly, there's a report template, in Word and Excel, and "Check a PDF": a dry run of the extraction
    that explains any problem in plain language before anything is submitted.
    """


def _n_close(d: dict) -> str:
    return f"""
    That's ChallengeX Analytics: {len(d['db']['reports'])} annual reports pulled out of their PDFs, checked against themselves, joined
    across a redesign, and explorable down to the printed page. Thank you to Jay Lee, our mentor, and to the Challenge X program.

    I'm happy to take questions, or to show anything live in the dashboard.
    """


# -- the running order ---------------------------------------------------------------------------------------------------------

# (section to start, slide, seconds, notes)
ORDER = [
    ("Opening", title, 20, _n_title),
    (None, s1.problem, 70, _n_problem),
    (None, overview, 50, _n_overview),
    ("I. The PDF pipeline", s2.pipeline, 80, _n_pipeline),
    (None, s2.hardcases, 60, _n_hardcases),
    (None, proof, 70, _n_proof),
    (None, s2.linking, 50, _n_linking),
    ("II. The dashboard", home, 60, _n_home),
    (None, topics_trends, 70, _n_topics_trends),
    (None, s2.traceable, 50, _n_traceable),
    (None, s2.forecast, 70, _n_forecast),
    ("Close", s2.lives_on, 50, _n_next_report),
    (None, close, 20, _n_close),
]


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def _reflow(text: str) -> str:
    """Notes as flowing paragraphs (the source wraps them; presenter view should not), separated by blank lines."""
    paras = [" ".join(line.strip() for line in block.splitlines() if line.strip()) for block in text.strip().split("\n\n")]
    return "\n\n".join(p for p in paras if p)


def build(out: Path = OUT, refresh: bool = False) -> Path:
    """Build the deck and save it; every slide's notes are replaced by this talk's, headed by its time and the running total."""
    prs = st.new_deck()
    ctx = Ctx(prs, data.load(refresh))
    elapsed = 0
    for section, fn, seconds, notes in ORDER:
        if section:
            ctx.section(section)
        fn(ctx)
        elapsed += seconds
        st.notes(prs.slides[-1], f"About {_clock(seconds)} on this slide  ·  {_clock(elapsed)} in at the end of it\n\n"
                 + _reflow(notes(ctx.d)))
    ctx.write_sections()
    prs.core_properties.title = "ChallengeX Analytics: the dashboard and the PDF pipeline (15 minutes)"
    prs.core_properties.author = "Code Indigo"
    prs.core_properties.subject = "The USPS Household Diary Study dashboard: how the PDF pipeline works and what the dashboard shows"
    prs.save(out)
    print(f"Wrote {out} ({ctx.n} slides, about {_clock(elapsed)} of talking)")
    return out


if __name__ == "__main__":
    build(refresh="--refresh" in sys.argv)
