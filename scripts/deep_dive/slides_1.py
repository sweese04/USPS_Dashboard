"""Opening, Part I (the problem and the data), Part II (what it's built on) and Part III (how it was built)."""
from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx.enum.chart import XL_TICK_LABEL_POSITION
from pptx.oxml.ns import qn
from pptx.util import Pt

from . import assets
from . import style as st
from .deck import PARTS, Ctx, divider

ROOT = Path(__file__).resolve().parents[2]


def _faint_lines(ch, opacity: float) -> None:
    """Strip a chart to its lines (no axes or grid) and make them see-through: a decorative 'data horizon'."""
    ch.value_axis.visible = False
    ch.value_axis.has_major_gridlines = False
    ch.category_axis.visible = False
    for ser in ch.plots[0].series:
        clr = ser.format.line._get_or_add_ln().find(qn("a:solidFill"))[0]  # noqa: SLF001
        etree.SubElement(clr, qn("a:alpha")).set("val", str(int(opacity * 100000)))


# -- opening ---------------------------------------------------------------------------------------------------------------

def title(ctx: Ctx) -> None:
    """The title slide: the seal, the name, and a faint line of real mail volume behind it."""
    ctx.section("Opening")
    s = ctx.new("dark", footer=False)
    d = ctx.d
    total = d["topics"]["series"]["household-share-of-mail"]["lines"]["All mail (Postal Service total)"]
    pk = d["topics"]["series"]["packages-by-service"]["lines"]["All packages"]
    cats = st.years_axis([total["years"]])
    ch = st.line_chart(s, -0.2, 4.85, st.SW + 0.4, 2.1, cats, [
        {"name": "All mail", "values": st.on_axis(cats, total["years"], total["values"]), "color": st.BRASS, "width": 2.5, "label": False},
    ], labels=None, objname="Decorative mail-volume line")
    _faint_lines(ch, 0.45)
    st.picture(s, assets.emblem(), (st.SW - 1.45) / 2, 0.55, 1.45, 1.45, objname="Seal")
    st.plate(s, (st.SW - 4.3) / 2, 2.25, 4.3, 0.38, "Technical deep dive  ·  December 2026", size=10.5)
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
    st.notes(s, f"""
    Good afternoon. I'm Seth Weese from team Code Indigo, and this is ChallengeX Analytics.

    The faint gold line behind the title is real data: total US mail volume, which fell from about {total['values'][0]:.0f} billion
    pieces in {total['years'][0]} to about {total['values'][-1]:.0f} billion in {total['years'][-1]}. By the end of this talk you'll
    know where that number comes from, how we pulled it out of decades of PDF reports, how we know it's right, and what the dashboard
    does with it.

    This is the deep-dive version: what the system is built on, how it was built, the PDF pipeline, what the dashboard explains, the AI,
    how data changes are governed, and what comes next. About an hour, with a live demo near the end and questions after.
    """)


def pitch(ctx: Ctx) -> None:
    """Slide: One place to read, trust and question 40 years of household mail."""
    s = ctx.new()
    d = ctx.d
    st.header(s, "The project", "One place to read, trust and question 40 years of household mail")
    st.text(s, st.MX, 1.75, 7.3, 2.3, [
        {"runs": [("Since 1987, the Postal Service has asked American households how they use the mail. ", {}),
                  ("The answers sit in thick annual PDF reports: thousands of pages of tables.", {"font": st.BODY_BOLD, "color": st.NAVY})],
         "after": 10},
        {"runs": "ChallengeX Analytics pulls every table out of every report, checks it, joins the years together, and turns it into a "
                 "dashboard anyone can explore. Every number links back to the page it was printed on, forecasts show where mail is "
                 "heading, and an AI assistant answers questions without ever being trusted blindly."},
    ], size=15, color=st.INK, line=1.12)
    pillars = [("Extract", f"Every table from {len(d['db']['reports'])} reports: {d['db']['cells']:,} cells, raw text kept beside each number."),
               ("Explain", "Topics, trends, forecasts, a ten-year outlook and what-if scenarios, all traced to their source pages."),
               ("Govern", "Changes are proposed, reviewed and versioned; five roles; a tamper-evident activity log.")]
    for i, (head, body) in enumerate(pillars):
        x = st.MX + i * 2.5
        st.card(s, x, 4.7, 2.3, 2.1)
        st.number(s, x + 0.15, 4.85, 0.46, ["I", "II", "III"][i], size=13)
        st.text(s, x + 0.72, 4.87, 1.5, 0.45, head, size=17, color=st.NAVY, font=st.HEAD, bold=True, anchor="m")
        st.text(s, x + 0.17, 5.45, 2.0, 1.3, body, size=12, color=st.INK2, line=1.1)
    # the team, on navy enamel
    st.card(s, 8.35, 1.75, 4.38, 5.05, dark=True, opacity=0.92)
    st.picture(s, assets.emblem(), 8.6, 2.0, 0.85, 0.85)
    st.plate(s, 9.6, 2.24, 2.4, 0.36, "Code Indigo", size=11)
    rows = [("Team member", "Seth Weese"), ("Role", "Design, architecture and development"), ("Mentor", "Jay Lee"),
            ("Program", "George Mason University, Challenge X"), ("Built with", "Claude Code as an AI pair programmer")]
    y = 3.15
    for k, v in rows:
        st.text(s, 8.65, y, 3.9, 0.25, k, size=9.5, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=1.5)
        st.text(s, 8.65, y + 0.25, 3.9, 0.4, v, size=13.5, color=st.WHITE)
        y += 0.7
    st.notes(s, """
    Here's the project in one breath. The Household Diary Study is the Postal Service's long-running survey of how households send and
    receive mail. It's a goldmine for anyone planning postal operations, but the results only exist as PDF reports, so a simple
    question like "how has bill paying changed since 2000?" means opening a dozen PDFs and hoping the tables line up.

    We built three things. Extract: every table out of every report, with the original text kept beside each number. Explain: a
    dashboard that turns those tables into topics, trends, forecasts and scenarios, always showing where each number was printed.
    Govern: any change to the data is a proposal that someone else reviews, every published version is kept, and every action is logged.

    I designed, architected and built it, with Jay Lee as our mentor, using Claude Code as an AI pair programmer. I'll come back to
    what that collaboration looked like in Part III.
    """)


def agenda(ctx: Ctx) -> None:
    """Slide: Eight parts, like a wall of post-office boxes."""
    s = ctx.new()
    st.header(s, "Agenda", "Eight parts, like a wall of post-office boxes")
    blurbs = {"I": "What the Diary Study is, and why it was locked away", "II": "The stack and the architecture",
              "III": "Timeline, design, way of working, tests", "IV": "From PDF pages to 332,000 checked numbers",
              "V": "What the data says and how the pages show it", "VI": "Seven AI features and how they're kept honest",
              "VII": "Reviews, versions, roles, security", "VIII": "Lessons, limits, the future, a live demo"}
    w, h, gx, gy = 2.86, 2.25, 0.23, 0.25
    for i, (num, name, mins) in enumerate(PARTS):
        x, y = st.MX + (i % 4) * (w + gx), 1.75 + (i // 4) * (h + gy)
        st.picture(s, assets.plate(w, h, tone="bronze", screws=False), x, y, w, h, objname=f"Box {num}")
        st.box(s, x + 0.16, y + 0.62, w - 0.32, h - 0.8, fill=st.NAVY_DEEP, opacity=0.55, line=st.BRASS, line_w=0.6, radius=0.05)
        st.number(s, x + 0.16, y + 0.13, 0.4, num, size=11 if len(num) < 3 else 8.5)
        st.text(s, x + 0.65, y + 0.12, w - 0.8, 0.42, f"Box {i + 1:02d}", size=9, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True,
                spacing=2, anchor="m")
        st.text(s, x + 0.3, y + 0.7, w - 0.6, 0.62, name, size=15.5, color=st.WHITE, font=st.HEAD, bold=True, line=1.0)
        st.text(s, x + 0.3, y + 1.36, w - 0.6, 0.5, blurbs[num], size=10.5, color=st.MUTED_ON_DARK, line=1.03)
        st.text(s, x + 0.3, y + h - 0.42, w - 0.6, 0.25, f"~{mins} min", size=9.5, color=st.ENGRAVED, italic=True)
    st.notes(s, """
    The talk is in eight parts, and I've drawn them as a wall of post-office boxes, because the whole dashboard is styled as a 1930s
    post-office lobby: marble, bronze, brass plates.

    Part one is the problem and the data. Part two, what it's built on. Part three, how it was built. Part four is the PDF pipeline,
    the hardest engineering. Part five is the biggest: what the dashboard explains and what the data actually says. Part six is the AI,
    and how we keep it honest. Part seven is governance and security. Part eight wraps up with lessons, honest limits, future plans and
    the live demo.
    """)


# -- Part I ----------------------------------------------------------------------------------------------------------------

def part1(ctx: Ctx) -> None:
    """Part I's divider: The problem & the data."""
    divider(ctx, "I", "The problem & the data", "A national survey with 40 years of answers, published only as PDF tables that "
            "don't always agree with each other.", ["What the Household Diary Study is", "Why it was locked away",
                                                   "The study by the numbers"], """
    Part one: the problem. Before any code, it helps to know what the Household Diary Study is and why it was so hard to use.
    """)


def hds(ctx: Ctx) -> None:
    """Slide: The Household Diary Study: America's mail, one household at a time."""
    s = ctx.new()
    d = ctx.d
    st.header(s, "I · The data", "The Household Diary Study: America's mail, one household at a time",
              "USPS has run it every year since 1987. Published, aggregate data: no individual household records.")
    steps = [("Recruit", "A national sample of households is interviewed: who lives there, income, internet use, how they pay bills."),
             ("Keep a diary", "For a set period, each household logs every piece of mail it sends and receives."),
             ("Weight", "USPS weights the sample so the results represent all American households."),
             ("Publish", "Each year's findings are printed as an annual report: chapters of tables, then appendices.")]
    w, gap = 2.75, 0.38
    for i, (head, body) in enumerate(steps):
        x = st.MX + i * (w + gap)
        st.flow_box(s, x, 2.2, w, 1.6, head, body, n=i + 1, title_size=15, body_size=12.5)
        if i < 3:
            st.arrow(s, x + w + 0.04, 3.0, x + w + gap - 0.04, 3.0, width=2)
    # the editions: one box per fiscal year
    st.text(s, st.MX, 4.2, 8, 0.35, "The editions in this project, one box per fiscal year", size=13, color=st.NAVY, font=st.BODY_BOLD)
    have = {r["report_id"] for r in d["db"]["reports"]}
    years = list(range(2000, 2026))
    bw = (st.SW - 2 * st.MX - 0.04 * (len(years) - 1)) / len(years)
    for i, yv in enumerate(years):
        x = st.MX + i * (bw + 0.04)
        rid = f"FY{yv}"
        loaded = rid in have
        held = yv in (2000, 2001)
        fill = st.NAVY if loaded else (st.BRASS_LIGHT if held else None)
        if rid == "FY2012" and "FY2012-A" in have:  # two reports that year
            st.box(s, x, 4.65, bw / 2 - 0.015, 0.75, fill=st.NAVY, radius=0.03)
            st.box(s, x + bw / 2 + 0.015, 4.65, bw / 2 - 0.015, 0.75, fill=st.NAVY2, radius=0.03)
        else:
            st.box(s, x, 4.65, bw, 0.75, fill=fill, line=None if loaded else (st.BRASS if held else st.LINE_STRONG), line_w=0.9,
                   radius=0.04)
        st.text(s, x - 0.1, 5.46, bw + 0.2, 0.25, f"'{yv % 100:02d}", size=9.5, color=st.INK3, align="c")
    legend = [(st.NAVY, None, f"Extracted ({len(have)} reports, incl. two for FY2012)"),
              (st.BRASS_LIGHT, st.BRASS, "Held back: scanned images, would need OCR (FY2000, FY2001)"),
              (None, st.LINE_STRONG, "Not in the set (FY2004, FY2011)")]
    x = st.MX
    for (fill, line, label), lw in zip(legend, (3.9, 5.2, 2.9)):
        st.box(s, x, 6.0, 0.24, 0.24, fill=fill, line=line, radius=0.03)
        st.text(s, x + 0.32, 5.96, lw - 0.4, 0.32, label, size=11, color=st.INK2, anchor="m")
        x += lw
    st.notes(s, f"""
    The Household Diary Study works in four steps. A national sample of households is recruited and interviewed. Then each household
    keeps a diary: every piece of mail in and out gets logged. USPS weights the sample so it represents all American households, and
    publishes the results each year as an annual report full of tables.

    The strip at the bottom is every fiscal year from 2000 to 2025. Navy means we extracted it: {len(have)} reports, including two
    separate reports for fiscal 2012. FY2000 and FY2001 are held back on purpose: those PDFs are scanned images, so reading them
    needs OCR, which is on the future list. FY2004 and FY2011 aren't in the set we have.

    One important point for trust: this is published, aggregate data. There are no individual households in it, so privacy concerns
    are about who uses the dashboard, not about the survey itself.
    """)


def problem(ctx: Ctx) -> None:
    """Slide: the problem: the numbers are locked in PDF pages, and editions disagree."""
    s = ctx.new()
    st.header(s, "I · The problem", f"Locked in {ctx.d['db']['pages']:,} PDF pages, and the pages disagree")
    # three printed "pages", fanned like papers on a counter
    pages = [("FY2010 report", "12,618", -3.0, 0.0), ("FY2016 report", "13,287", 1.0, 0.3), ("FY2018 report", "12,465", 3.5, 0.6)]
    for i, (rep, val, rot, dy) in enumerate(pages):
        x, y = st.MX + 0.1 + i * 1.95, 2.05 + dy
        pg = st.box(s, x, y, 2.35, 2.45, fill=st.WHITE, line=st.LINE_STRONG, line_w=0.75, radius=0.02)
        pg.rotation = rot
        st.shadow(pg, blur=10, dist=4, opacity=0.25)
        tb = st.text(s, x + 0.17, y + 0.17, 2.0, 2.7, [
            {"runs": [(rep, {"font": st.BODY_BOLD, "color": st.INK3, "size": 10, "caps": True, "spacing": 1.2})], "after": 6},
            {"runs": "First-Class bills received, 2000", "size": 12, "color": st.INK2, "after": 2},
            {"runs": [(val, {"font": st.HEAD, "bold": True, "size": 30, "color": st.RED if i else st.NAVY})], "after": 0},
            {"runs": "million pieces", "size": 11, "color": st.INK3}], size=12)
        tb.rotation = rot
    st.text(s, st.MX, 5.45, 5.6, 0.85, [[("Same year, same measure, three different numbers. ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                         ("USPS restates the past; the dashboard keeps every edition's value and shows the newest.", {})]],
            size=13, color=st.INK2, line=1.1)
    issues = [("Only PDFs", "Tables are drawn as text and lines on a page. There is no spreadsheet or database to download."),
              ("Restated years", "Later editions revise earlier years' numbers, sometimes by 5% or more."),
              ("Renamed things", "Standard Mail became Marketing Mail; a table's title changes from one edition to the next."),
              ("Redesigns", "FY2024 switched from pieces per household per week to billions of pieces; FY2025 retitled tables."),
              ("Broken tables", "One table split across pages or printed side by side with another.")]
    y = 1.9
    for i, (head, body) in enumerate(issues):
        st.number(s, 6.95, y + 0.05, 0.42, i + 1, size=13)
        st.text(s, 7.5, y, 5.25, 0.35, head, size=14.5, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 7.5, y + 0.34, 5.25, 0.6, body, size=12, color=st.INK2, line=1.05)
        y += 0.98
    st.notes(s, """
    Here's why this was hard. The left side is a real example. The number of First-Class bills households received in the year 2000
    was printed as 12,618 million in the FY2010 report, 13,287 million in FY2016, and 12,465 million in FY2018. Same year, same
    measure, three numbers, because USPS restates past years as its methods improve.

    On the right are the five problems we had to solve. One: it's only PDFs, so the tables are just text and lines drawn on a page.
    Two: restated years, which I just showed. Three: things get renamed: Standard Mail became Marketing Mail, and the same table has a
    different title in different editions. Four: redesigns. FY2024 changed units completely, from pieces per household per week to
    billions of pieces, which breaks any naive time series. And five: tables are physically broken, continued across pages or printed
    next to other tables.

    Our rule for disagreements: keep every edition's value, show the newest, and flag that it was revised.
    """)


def numbers(ctx: Ctx) -> None:
    """Slide: By the numbers: the whole study, extracted."""
    s = ctx.new()
    db = ctx.d["db"]
    st.header(s, "I · The data", "By the numbers: the whole study, extracted")
    stats = [(f"{len(db['reports'])}", "annual reports"), (f"{db['pages']:,}", "PDF pages read"), (f"{db['tables']:,}", "tables"),
             (f"{db['cells']:,}", "printed cells"), (f"{db['numbers']:,}", "numbers parsed"), (f"{db['year_lo']}–{db['year_hi']}", "years covered")]
    w = (st.SW - 2 * st.MX - 5 * 0.18) / 6
    for i, (v, label) in enumerate(stats):
        x = st.MX + i * (w + 0.18)
        st.card(s, x, 1.75, w, 1.35)
        st.text(s, x, 1.85, w, 0.7, v, size=30 if len(v) < 8 else 25, color=st.NAVY, font=st.HEAD, bold=True, align="c", anchor="m")
        st.text(s, x, 2.58, w, 0.35, label, size=11.5, color=st.INK2, align="c")
    reps = db["reports"]
    st.text(s, st.MX, 3.35, 8, 0.35, "Tables extracted from each report", size=13, color=st.NAVY, font=st.BODY_BOLD)
    cats = [r["report_id"].replace("FY20", "’").replace("-A", "A") for r in reps]
    colors = [st.NAVY if r["tables"] >= 200 else st.BLUE for r in reps]
    st.bar_chart(s, st.MX - 0.1, 3.65, 8.6, 3.2, cats, [r["tables"] for r in reps], horizontal=False, colors=colors, gap=35, size=10,
                 objname="Tables per report", cat_size=9)
    st.card(s, 8.95, 3.45, 3.78, 3.35)
    st.text(s, 9.15, 3.6, 3.4, 3.1, [
        {"runs": [(f"{db['titles']}", {"font": st.HEAD, "bold": True, "size": 30, "color": st.NAVY})], "after": 0},
        {"runs": "distinct tables, followed across editions by a normalised title", "size": 12, "color": st.INK2, "after": 10},
        {"runs": [(f"{db['titles_multi']}", {"font": st.HEAD, "bold": True, "size": 30, "color": st.BRASS})], "after": 0},
        {"runs": "of them printed in two or more reports: the long trends", "size": 12, "color": st.INK2, "after": 10},
        {"runs": "The early reports print 250+ tables each; from FY2016 the reports got shorter (about 100).", "size": 11,
         "color": st.INK3, "italic": True},
    ], size=12)
    st.notes(s, f"""
    Here's the scale. {len(db['reports'])} annual reports, {db['pages']:,} PDF pages, {db['tables']:,} tables, {db['cells']:,} printed
    cells, of which {db['numbers']:,} are numbers (the rest are labels, dashes, footnote marks). The data covers {db['year_lo']} to
    {db['year_hi']}, because each report also reprints earlier years.

    The chart shows tables per report. The early-2000s editions print around 250 tables each; from FY2016 the reports become much
    shorter. FY2021's PDF is mostly charts, so only a handful of its tables are real ruled tables.

    The number I care about most is on the right: {db['titles']} distinct tables, and {db['titles_multi']} of them appear in two or more
    reports. Those are the long time series, and joining them correctly is most of the work.
    """)


# -- Part II ---------------------------------------------------------------------------------------------------------------

def part2(ctx: Ctx) -> None:
    """Part II's divider: What it's built on."""
    divider(ctx, "II", "What it's built on", "A small, local, all-Python stack: no database server, nothing loaded from another "
            "site, and an AI that can run on the same laptop.", ["The technology stack, and why", "How a request flows",
                                                                 "The codebase and its rules"], """
    Part two: what it's built on. I'll go through the stack, then follow one request through the system, then show how the code is
    organised.
    """)


def stack(ctx: Ctx) -> None:
    """Slide: A small, local, all-Python stack: no database server to run."""
    s = ctx.new()
    st.header(s, "II · Built on", "A small, local, all-Python stack: no database server to run")
    layers = [
        ("Interface", st.NAVY, [("Dash 2.18", "pages and callbacks in Python"), ("Plotly", "every chart, one theme"),
                                ("PDF.js 4.10", "in-page PDF viewer, self-hosted"), ("CSS + JS assets", "the lobby look, no CDN")]),
        ("Server", st.NAVY2, [("Flask", "routes, sign-in, headers"), ("waitress 3", "8 threads; runs on Windows"),
                              ("Server-side sessions", "nothing secret in the browser"), ("Job pool", "AI and scans in the background")]),
        ("Data", st.VERDIGRIS, [("DuckDB 1.1", "columnar, in-process, read-only"), ("Polars + Arrow", "fast frames, zero-copy"),
                                ("SQLite × 3", "users, activity log, workspace"), ("numpy", "the forecasting formulas")]),
        ("Ingest & AI", st.BRONZE, [("pdfplumber", "ruled-line table finding"), ("pypdfium2", "captions, page rotation"),
                                    ("Ollama · Claude", "local or enterprise models"), ("headless Chrome", "PDF reports, screenshots")]),
    ]
    y = 1.8
    for name, colour, chips in layers:
        st.box(s, st.MX, y, 1.55, 1.05, fill=colour, radius=0.06)
        st.text(s, st.MX, y, 1.55, 1.05, name, size=14, color=st.WHITE, font=st.BODY_BOLD, align="c", anchor="m")
        for j, (tech, why) in enumerate(chips):
            x = st.MX + 1.7 + j * 1.98
            st.card(s, x, y, 1.88, 1.05, lift=False)
            st.text(s, x + 0.1, y + 0.1, 1.7, 0.35, tech, size=13, color=st.NAVY, font=st.BODY_BOLD)
            st.text(s, x + 0.1, y + 0.45, 1.7, 0.55, why, size=10.5, color=st.INK2, line=1.0)
        y += 1.2
    st.card(s, 10.3, 1.8, 2.43, 4.65, dark=True, opacity=0.92)
    st.text(s, 10.45, 1.95, 2.15, 0.35, "Why this shape", size=11, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=1.5)
    st.text(s, 10.45, 2.35, 2.15, 4.0, [
        {"runs": "Runs on one laptop: start.bat and go", "bullet": True, "after": 7},
        {"runs": "No data leaves the building: nothing loads from another site", "bullet": True, "after": 7},
        {"runs": "AI can be fully local (Ollama) or an enterprise model", "bullet": True, "after": 7},
        {"runs": "One language, Python, from PDF to page", "bullet": True, "after": 7},
        {"runs": "DuckDB answers a dashboard's questions in milliseconds", "bullet": True},
    ], size=12, color=st.WHITE, line=1.05)
    st.notes(s, """
    The stack is deliberately small. Top layer, the interface: Dash, which lets us write the whole web app in Python, with Plotly for
    every chart, PDF.js for the in-page PDF viewer, and our own CSS and JavaScript for the lobby look. Nothing loads from another
    website, not even fonts.

    The server is Flask under waitress, with eight threads. We picked waitress because it runs on Windows, which is where this is
    deployed. Sessions are kept on the server, and slow work like AI and data scans goes to a background job pool.

    The data layer is DuckDB, an in-process columnar database, opened read-only, with Polars and Arrow for data frames, and three
    small SQLite databases for users, the activity log and the workspace. numpy does the forecasting maths.

    Ingestion uses pdfplumber and pypdfium2 to read the PDFs. The AI can be a local model through Ollama or an enterprise model like
    Claude. Headless Chrome prints our PDF reports.

    The point of the right-hand box: it all runs on one laptop, with one language, and no data leaves the building unless you choose
    a cloud AI model.
    """)


def architecture(ctx: Ctx) -> None:
    """Slide: Every request passes five checkpoints before it touches data."""
    s = ctx.new()
    st.header(s, "II · Architecture", "Every request passes five checkpoints before it touches data")
    st.card(s, st.MX, 2.05, 1.35, 1.6, dark=True, opacity=0.92)
    st.text(s, st.MX, 2.05, 1.35, 1.6, [{"runs": "Browser", "size": 15, "font": st.BODY_BOLD, "color": st.WHITE},
                                         {"runs": "untrusted: every input checked again", "size": 9.5, "color": st.MUTED_ON_DARK}],
            align="c", anchor="m", margin=0.08)
    steps = [("Security gate", "Refuse cross-site requests; size limit"), ("Sign-in", "Server-side session, idle 60 min"),
             ("Data sync", "Follow CURRENT to the live version"), ("Permission gate", "Page and every callback; logged"),
             ("Page / callback", "The page's code runs")]
    w, gap, x0 = 1.82, 0.27, 2.3
    for i, (head, body) in enumerate(steps):
        x = x0 + i * (w + gap)
        st.flow_box(s, x, 2.05, w, 1.6, head, body, n=i + 1, title_size=12.5, body_size=10.5,
                    fill=st.NAVY if i == 4 else None)
        st.arrow(s, x - gap + 0.02 if i else st.MX + 1.37, 2.85, x - 0.03, 2.85, width=2)
    # down into the data
    last_x = x0 + 4 * (w + gap)
    st.arrow(s, last_x + w / 2, 3.67, last_x + w / 2, 4.17, width=2)
    st.flow_box(s, last_x - 0.35, 4.2, w + 0.35, 1.0, "Repository", "All SQL in one module; values bound with ?", title_size=12.5,
                body_size=10)
    st.arrow(s, last_x - 0.37, 4.7, last_x - 0.85, 4.7, width=2)
    st.flow_box(s, last_x - 2.95, 4.2, 2.08, 1.0, "DuckDB vNNNN", "Opened read-only; switched on publish", title_size=12.5, body_size=10,
                fill=st.VERDIGRIS, line=st.VERDIGRIS)
    # the response path
    st.flow_box(s, 2.3, 4.2, 3.9, 1.0, "6  Headers on the way out", "Content Security Policy hashed to the page's own scripts; no "
                "inline code; frames refused", title_size=12.5, body_size=10)
    st.arrow(s, last_x - 2.97, 4.7, 6.23, 4.7, width=2, dash=None)
    st.arrow(s, 2.28, 4.7, st.MX + 0.67, 4.7, width=2, elbow=False)
    st.arrow(s, st.MX + 0.67, 4.68, st.MX + 0.67, 3.68, width=2)
    # the stores beside it all
    stores = [("Users & sessions", "SQLite, scrypt"), ("Activity log", "SQLite, HMAC-chained"), ("Workspace", "requests, layouts, files"),
              ("Job pool", "2 workers: AI, scans"), ("AI provider", "Ollama, OpenAI-compatible, Claude"), ("Report PDFs", "found by recorded name")]
    st.text(s, st.MX, 5.5, 6, 0.3, "Beside the request path", size=10.5, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=1.5)
    sw = (st.SW - 2 * st.MX - 5 * 0.15) / 6
    for i, (head, body) in enumerate(stores):
        x = st.MX + i * (sw + 0.15)
        st.box(s, x, 5.85, sw, 0.85, fill=st.WHITE, opacity=0.6, line=st.LINE_STRONG, line_w=0.75, radius=0.05, dash=None)
        st.text(s, x + 0.1, 5.9, sw - 0.2, 0.32, head, size=11.5, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, x + 0.1, 6.22, sw - 0.2, 0.45, body, size=10, color=st.INK2)
    st.notes(s, """
    This is the path of every single request. From the browser, which we treat as untrusted, it goes through five checkpoints.

    One, the security gate refuses cross-site requests and anything too large. Two, sign-in: the session lives on the server, and
    expires after 60 idle minutes. Three, data sync: if a reviewer has just published a new data version, the server switches to it,
    checking at most every two seconds. Four, the permission gate: every page and every callback declares a permission, and it's
    checked on the server and written to the activity log. Only then, five, does the page's own code run.

    Pages never talk to the database directly. They go through the repository, the one module that holds all SQL, which always binds
    values instead of pasting them into queries. The database itself is a DuckDB file, opened read-only.

    On the way out, step six adds security headers, including a content security policy built from hashes of the page's own scripts, so
    injected code can't run.

    Along the bottom are the supporting stores: users and sessions, the tamper-evident activity log, the workspace, the background job
    pool, the AI provider, and the original report PDFs.
    """)


def codebase(ctx: Ctx) -> None:
    """Slide: lines of Python by part, and the layers and rules that keep it in order."""
    s = ctx.new()
    g = ctx.d["git"]
    py_total = sum(v for k, v in g["lines"].items() if not k.startswith(("assets", "docs")))
    st.header(s, "II · The code", f"About {py_total / 1000:.0f},000 lines of Python, in layers with strict rules")
    names = {"dashboard": "Dashboard views & shell", "models": "Models (logic, all SQL)", "tests": "Tests", "dashboard/pages": "Pages (16)",
             "docs (Markdown)": "Docs (Markdown)", "scripts": "Dev scripts", "assets (JS + CSS)": "Browser assets (JS + CSS)", "ai": "AI",
             "auth": "Accounts & activity log", "etl": "PDF extraction", "utils": "Database & jobs"}
    items = [(names[k], v) for k, v in g["lines"].items() if k in names]
    colors = [st.BRASS if "Docs" in n or "Tests" in n else (st.INK3 if "assets" in n or "scripts" in n.lower() else st.NAVY) for n, _ in items]
    st.text(s, st.MX, 1.7, 6.3, 0.35, "Lines of code by part (tracked files)", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.bar_chart(s, st.MX - 0.05, 2.0, 6.6, 4.85, [n for n, _ in items], [v for _, v in items], colors=colors, gap=38, size=11,
                 objname="Lines by part")
    # layers
    x0 = 7.45
    layers = [("Pages", "dashboard/pages/*.py: one file per page, declares PATH and PERMISSION", st.NAVY),
              ("Shared views", "indicator_view, charts, theme, components, reports", st.NAVY2),
              ("Models", "repository.py holds all SQL; forecast, insights, changes, links", st.VERDIGRIS),
              ("Database", "utils/db.py: one DuckDB connection, a cursor per thread, a query cache", st.BRONZE)]
    y = 1.75
    for name, body, colour in layers:
        st.box(s, x0, y, 5.28, 0.72, fill=colour, radius=0.06)
        st.text(s, x0 + 0.15, y + 0.06, 1.5, 0.6, name, size=13, color=st.WHITE, font=st.BODY_BOLD, anchor="m")
        st.text(s, x0 + 1.6, y + 0.06, 3.6, 0.6, body, size=10.5, color="E6E9F2", anchor="m")
        if name != "Database":
            st.arrow(s, x0 + 0.6, y + 0.73, x0 + 0.6, y + 0.86, color=st.BRASS, width=1.5)
        y += 0.88
    st.card(s, x0, 5.35, 5.28, 1.5)
    st.text(s, x0 + 0.15, 5.42, 5.0, 1.4, [
        {"runs": "Pages never touch DuckDB; values are always bound, never pasted into SQL", "bullet": True, "after": 3},
        {"runs": "Every page, callback and module documented (a script checks)", "bullet": True, "after": 3},
        {"runs": "A new page is one file plus one line in PAGES: plug and play", "bullet": True, "after": 3},
        {"runs": "Ask for permissions, never compare role names", "bullet": True},
    ], size=11.5, color=st.INK, line=1.02)
    st.notes(s, f"""
    The codebase is about {py_total:,} lines of Python, plus roughly {g['lines'].get('docs (Markdown)', 0):,} lines of documentation
    and {g['lines'].get('assets (JS + CSS)', 0):,} lines of browser JavaScript and CSS. Notice the tests: about
    {g['lines'].get('tests', 0):,} lines, almost as much as the models.

    The code is in strict layers. Pages, one file each, only lay out the screen and react to clicks. Shared views build charts and
    reports. Models hold the logic, and one module, the repository, holds every SQL query. At the bottom, the database layer gives each
    thread its own cursor and caches query results.

    The rules at the bottom are written down in the project's CLAUDE.md, so they hold whether I or the AI writes the code: pages never
    touch the database, values are always bound, every function is documented, and adding a page is one file plus one line.
    """)


# -- Part III --------------------------------------------------------------------------------------------------------------

def part3(ctx: Ctx) -> None:
    """Part III's divider: How it was built."""
    divider(ctx, "III", "How it was built", "Six weeks, one developer, an AI pair programmer, and the rules written down so both "
            "follow them.", ["The timeline", "The design, from midnight to marble", "The way of working", "Testing and quality"], """
    Part three: how it was built. The timeline, how the look evolved, how I worked with an AI pair programmer, and how it's tested.
    """)


def timeline(ctx: Ctx) -> None:
    """Slide: Six weeks from first extraction to a governed, AI-assisted dashboard."""
    s = ctx.new()
    st.header(s, "III · Timeline", "Six weeks from first extraction to a governed, AI-assisted dashboard")
    miles = [("Oct 17", "Day one", "Every report extracted into DuckDB; first dashboard; forecasts; midnight theme"),
             ("Oct 19–22", "Speed & Topics", "Glass redesigns; idle frames 17–21 ms → 4.2 ms; Topics graphs; PDF reports, AI write-ups"),
             ("Oct 27", "Governance", "Accounts and roles, change requests, data versions, AI assistant; post-office lobby; first commit"),
             ("Oct 28", "Audit", "Tamper-evident activity log; security audit against CWE Top 25 and ATT&CK"),
             ("Nov 3", "Your own space", "Google sign-in, My files, assistant safeguards"),
             ("Nov 6", "First final deck", "Topics unit fixes; demo guide"),
             ("Nov 23", "Trust", "Privacy notice and browser hardening; sources and the PDF viewer; Report Library"),
             ("Nov 24", "Clean data", "585 split tables merged (v2); graph galleries; assistant 3/9 → 10/10"),
             ("Nov 25", "One home", "Trends merged; the Dashboard becomes the home page; AI round two"),
             ("Nov 26", "Looking ahead", "Linked tables, insights, custom dashboards, Outlook, What if")]
    axis_y = 4.32
    cw = 2.1
    x0, x1 = st.MX + cw / 2, st.SW - st.MX - cw / 2
    st.box(s, x0 - 0.3, axis_y - 0.035, x1 - x0 + 0.6, 0.07, fill=st.BRASS, radius=0)
    step = (x1 - x0) / (len(miles) - 1)
    for i, (date, head, body) in enumerate(miles):
        x = x0 + i * step
        st.circle(s, x - 0.13, axis_y - 0.13, 0.26, fill=st.NAVY, line=st.BRASS, line_w=2)
        up = i % 2 == 0
        cx = x - cw / 2
        cy = 1.85 if up else 4.72
        st.card(s, cx, cy, cw, 2.0)
        st.box(s, x - 0.01, (cy + 2.0) if up else (axis_y + 0.13), 0.02, (axis_y - 0.13 - cy - 2.0) if up else (cy - axis_y - 0.13),
               fill=st.BRASS, radius=0)
        st.text(s, cx + 0.12, cy + 0.08, cw - 0.24, 0.3, date, size=10, color=st.BRASS, font=st.BODY_BOLD, caps=True, spacing=1.2)
        st.text(s, cx + 0.12, cy + 0.36, cw - 0.24, 0.35, head, size=14, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, cx + 0.12, cy + 0.74, cw - 0.24, 1.22, body, size=10.5, color=st.INK2, line=1.03)
    st.notes(s, """
    The whole build took about six weeks. On day one, October 17th, every report was extracted into DuckDB, with a first dashboard,
    forecasts, and a dark "midnight" theme. That week I also redesigned the look several times and did a speed pass, taking idle
    frame times from about 20 milliseconds to 4.2, and built the Topics graphs, PDF reports and the first AI write-ups.

    October 27th was the big governance day: accounts and roles, change requests, data versions, the AI assistant, and the
    post-office lobby design. That's also when the code went into git. The next day added the tamper-evident activity log and a full
    security audit.

    November brought Google sign-in and personal file storage, then a hardening pass for privacy, source links into the PDFs, and the
    Report Library. November 24th merged 585 split tables into version 2 of the data and took the assistant from 3 out of 9 to 10 out
    of 10 on its test set. The last two days built the Dashboard home page: linked tables across redesigns, market-style insights,
    personal dashboards, the ten-year Outlook and What-if scenarios.
    """)


def design(ctx: Ctx) -> None:
    """Slide: The look went from a dark dashboard to a 1930s post-office lobby."""
    s = ctx.new()
    st.header(s, "III · Design", "The look went from a dark dashboard to a 1930s post-office lobby")
    eras = [(ROOT / "overview.png", (0, 0, 1440, 900), "Oct 17", "Midnight", "A conventional dark analytics theme. Clear, but it could be "
             "any dashboard."),
            (ROOT / "Gemini_Generated_Image_roxf71roxf71roxf.jpg", None, "Oct 19–22", "Spatial glass", "Concept art for floating glass "
             "panels: striking, but hard to read."),
            (ROOT / "Gemini_Generated_Image_cs6x2ics6x2ics6x.jpg", None, "Oct 22–27", "Museum concepts", "Marble, bronze and display "
             "cases: the idea that stuck."),
            ("mine.png", (0, 0, 1440, 900), "Oct 27 →", "Post-office lobby", "Marble, brass plates, navy enamel; readable charts "
             "on glass cards.")]
    w, gap = 2.82, 0.28
    for i, (src, crop, date, head, body) in enumerate(eras):
        x = st.MX + i * (w + gap)
        if crop is None:
            iw, ih = assets.size_of(str(src))
            ch = int(iw * 900 / 1440)
            crop = (0, max((ih - ch) // 2, 0), iw, ch)
        st.screenshot(s, str(src), crop, x, 1.85, w)
        st.text(s, x, 3.75, w, 0.3, date, size=10, color=st.BRASS, font=st.BODY_BOLD, caps=True, spacing=1.2)
        st.text(s, x, 4.03, w, 0.4, head, size=16, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x, 4.43, w, 0.75, body, size=11, color=st.INK2, line=1.05)
        if i < 3:
            st.arrow(s, x + w + 0.03, 2.72, x + w + gap - 0.03, 2.72, width=2)
    st.text(s, st.MX, 5.35, 6, 0.3, "The lobby's palette and type", size=12, color=st.NAVY, font=st.BODY_BOLD)
    sw = [(st.NAVY, "Postal navy", st.WHITE), (st.BRASS, "Brass", st.WHITE), (st.ENGRAVED, "Engraved gold", st.BRONZE),
          (st.SURFACE, "Carrara marble", st.INK), (st.BRONZE, "Bronze", st.WHITE), (st.VERDIGRIS, "Verdigris", st.WHITE),
          (st.BLUE, "Postal blue", st.WHITE)]
    for i, (c, label, ink) in enumerate(sw):
        x = st.MX + i * 1.12
        st.box(s, x, 5.7, 1.02, 0.95, fill=c, line=st.LINE_STRONG, line_w=0.5, radius=0.05)
        st.text(s, x + 0.06, 5.72, 0.92, 0.9, label, size=9.5, color=ink, font=st.BODY_BOLD, anchor="b", margin=0.03)
    st.card(s, 8.6, 5.35, 4.13, 1.35)
    st.text(s, 8.75, 5.42, 3.9, 1.25, [
        {"runs": [("Cinzel", {"font": st.BODY_BOLD, "color": st.NAVY}), (" for engraved headings, ", {}),
                  ("Libre Franklin", {"font": st.BODY_BOLD, "color": st.NAVY}), (" for text: both self-hosted.", {})], "after": 4},
        {"runs": "Chart colours checked for colour-blind readers; an original seal, not the USPS logo.", "color": st.INK2},
    ], size=11.5, color=st.INK2, line=1.05)
    st.notes(s, """
    The look changed a lot, and on purpose. On October 17th it was a conventional dark analytics theme: clear, but it could have been
    any dashboard. Over the next few days I explored concept art for floating glass panels. They looked striking, but charts on
    transparent glass are hard to read.

    The idea that stuck came from museum concepts: marble, bronze and display cases. From October 27th the dashboard became a 1930s
    post-office lobby: white Carrara marble walls, brass nameplates, navy enamel, and the charts on frosted glass cards so they stay
    readable. This presentation uses the same textures.

    Two details: the chart colours were checked so colour-blind readers can tell the lines apart, and the seal is our own design, not
    the USPS logo, because this isn't an official USPS product. The fonts are self-hosted, so the dashboard never contacts Google Fonts.
    """)


def work(ctx: Ctx) -> None:
    """Slide: One developer, an AI pair programmer, and the rules written down."""
    s = ctx.new()
    g = ctx.d["git"]
    st.header(s, "III · Way of working", "One developer, an AI pair programmer, and the rules written down")
    # the loop
    cx, cy, r = 3.35, 4.25, 1.55
    nodes = [("Direct", "I set the goal and the rules: CLAUDE.md, living docs", 0, -1),
             ("Build", "Claude Code writes it in small steps I review", 1, 0),
             ("Verify", "451 tests, headless-Chrome screenshots, timings, AI test set", 0, 1),
             ("Record", "Coding log, change log and docs updated in the same change", -1, 0)]
    st.circle(s, cx - r, cy - r, 2 * r, fill=None, line=st.BRASS, line_w=2.5)
    st.picture(s, assets.emblem(), cx - 0.55, cy - 0.55, 1.1, 1.1)
    for head, body, dx, dy in nodes:
        bx, by = cx + dx * r - 1.15, cy + dy * r - 0.5
        st.box(s, bx, by, 2.3, 1.0, fill=st.NAVY, line=st.BRASS, line_w=1.2, radius=0.08)
        st.text(s, bx + 0.1, by + 0.05, 2.1, 0.32, head, size=13.5, color=st.ENGRAVED, font=st.HEAD, bold=True, align="c")
        st.text(s, bx + 0.1, by + 0.37, 2.1, 0.6, body, size=9.5, color=st.WHITE, align="c", line=1.0)
    # the growth chart
    growth = g["growth"]
    st.text(s, 6.75, 1.75, 6, 0.35, "Python lines in git, Oct 27 → Nov 26", size=13, color=st.NAVY, font=st.BODY_BOLD)
    cats = [d[5:].replace("-", "/") for d, _ in growth]
    ch = st.line_chart(s, 6.6, 2.05, 6.2, 2.75, cats, [{"name": "Python lines", "values": [v for _, v in growth], "color": st.NAVY,
                                                        "width": 3, "short": "lines"}], y_fmt="#,##0", size=10.5, y_min=0,
                       label_fmt=lambda v: f"{v:,.0f}", objname="Code growth")
    ch.value_axis.major_unit = 10000
    stats = [(f"{g['n_commits']}", "commits since the first, on Oct 27 (ten days of work were already done)"),
             ("4.2 ms", "idle frame time after the speed pass (was 17–21 ms): measure, then fix"),
             ("6,100+", "lines of living documentation: security model, AI guide, development guide")]
    for i, (v, label) in enumerate(stats):
        x = 6.75 + i * 2.02
        st.card(s, x, 5.1, 1.9, 1.6)
        st.text(s, x + 0.1, 5.12, 1.7, 0.55, v, size=24, color=st.BRASS, font=st.HEAD, bold=True)
        st.text(s, x + 0.1, 5.68, 1.7, 1.15, label, size=10, color=st.INK2, line=1.02)
    st.notes(s, f"""
    How was it built? One developer and an AI pair programmer, Claude Code, in a loop. I direct: I set the goal and write down the
    rules in a file called CLAUDE.md, the project's guide, which says things like "all SQL goes through the repository" and "every
    security change updates the security model document". The AI builds in small steps that I review. Then we verify: tests,
    screenshots taken with headless Chrome, timings, and for the AI features, a test set. And we record: the coding log, the change
    log and the docs are updated in the same change, so they never drift far.

    The chart is the Python code in git growing from about {growth[0][1]:,} lines at the first commit to about {growth[-1][1]:,}.
    The first commit already held ten days of work, which is why it starts high.

    The habit that mattered most was measuring before fixing. The speed pass is the example: we measured idle frames at 17 to 21
    milliseconds, found the cause, and got them to 4.2.
    """)


def testing(ctx: Ctx) -> None:
    """Slide: the test suite, tests per area, and the other automatic checks."""
    s = ctx.new()
    g = ctx.d["git"]
    st.header(s, "III · Quality", f"{g['tests']} automated tests guard every change")
    per = []
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        n = f.read_text(encoding="utf-8").count("    def test_")
        per.append((f.stem.replace("test_", "").replace("_", " "), n))
    per.sort(key=lambda kv: -kv[1])
    top = per[:12]
    st.card(s, st.MX, 1.75, 3.4, 5.05, dark=True, opacity=0.92)
    st.text(s, st.MX + 0.2, 1.9, 3.0, 1.0, f"{g['tests']}", size=64, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
    st.text(s, st.MX + 0.2, 2.95, 3.0, 0.4, f"tests in {g['test_files']} files", size=15, color=st.WHITE)
    st.text(s, st.MX + 0.2, 3.45, 3.0, 3.2, [
        {"runs": "All passing on Dec 3, 2026, in about 2.5 minutes", "bullet": True, "after": 6},
        {"runs": "Each test builds the real app on synthetic data with throwaway accounts", "bullet": True, "after": 6},
        {"runs": "Callbacks fired over HTTP, as a browser would, to prove refusals", "bullet": True, "after": 6},
        {"runs": "Every bug fixed this week came with a test that failed first", "bullet": True},
    ], size=12, color=st.WHITE, line=1.05)
    st.text(s, 4.3, 1.75, 4.3, 0.35, "Tests per area (top 12)", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.bar_chart(s, 4.2, 2.05, 4.5, 4.8, [n for n, _ in top], [v for _, v in top], color=st.NAVY2, gap=40, size=10.5,
                 objname="Tests per area")
    checks = [("Security policy in a real browser", "Headless Chrome opens every page and fails on any blocked script"),
              ("Every tab of every page", "A script opens each tab per role and checks it renders"),
              ("Docstrings", "A script lists public code without documentation"),
              ("AI test set", "10 real tasks scored on numbers, tools and words"),
              ("Security audit", "Oct 28: mapped to CWE Top 25 and MITRE ATT&CK")]
    y = 1.75
    for head, body in checks:
        st.card(s, 8.95, y, 3.78, 0.93, lift=False)
        st.text(s, 9.1, y + 0.07, 3.5, 0.32, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 9.1, y + 0.4, 3.5, 0.5, body, size=10.5, color=st.INK2, line=1.0)
        y += 1.03
    st.notes(s, f"""
    Quality is enforced by {g['tests']} automated tests in {g['test_files']} files. They all passed this morning, in about two and a
    half minutes. Each test builds the real application on synthetic data with throwaway accounts, and fires callbacks over HTTP the
    way a browser would. That matters for security: we test that a viewer calling an analyst's callback directly gets refused, not just
    that the button is hidden.

    The chart shows where the tests are concentrated: authentication and permissions, the change-request workflow, the assistant and
    its safeguards, linked tables and so on.

    On the right are the checks beyond unit tests: a headless-Chrome run that fails if the content security policy blocks anything,
    a script that opens every tab of every page for each role, a docstring check, the AI test set, and the October 28th security audit.
    And a rule I kept this week: each bug I fixed came with a test that failed before the fix.
    """)


SLIDES = [title, pitch, agenda, part1, hds, problem, numbers, part2, stack, architecture, codebase, part3, timeline, design, work, testing]
