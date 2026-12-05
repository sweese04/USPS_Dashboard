"""Build "ChallengeX - 15 Minute Presentation v2.pptx": a ~11½-minute talk that gives the PDF pipeline one slide and spends the rest
on the dashboard, in the deep dive's look.

    python scripts/build_short_talk_v2.py              # numbers from screenshots/deck/deck_data.json, as build_deep_dive.py
    python scripts/build_short_talk_v2.py --refresh    # work the numbers out again from the live data, git and the logs
    python -m scripts.deep_dive.render "ChallengeX - 15 Minute Presentation v2.pptx" screenshots/deck/render_15min_v2

The first version (scripts/build_short_talk.py) spent about five minutes on how the pipeline works. Here the pipeline is one message:
any report PDF goes in and, after a review, the database and every page of the dashboard are updated. One slide of what the joined
data shows leads into the dashboard: eleven slides reused from the Dashboard Tour (scripts/build_dashboard_tour.py) and the deep dive
(scripts/deep_dive/). New here: the title, the problem, the pipeline on one slide, and the close. Every slide's notes start with its
time and the running total: about 11½ minutes of talking, leaving three or more for questions.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import build_dashboard_tour as tour  # noqa: E402  (its slides; importing it sets st.DECK_NAME, set again below)
from scripts.deep_dive import assets, data  # noqa: E402
from scripts.deep_dive import slides_1 as s1  # noqa: E402
from scripts.deep_dive import slides_2 as s2  # noqa: E402
from scripts.deep_dive import style as st  # noqa: E402
from scripts.deep_dive.deck import Ctx  # noqa: E402

OUT = ROOT / "ChallengeX - 15 Minute Presentation v2.pptx"
PDF_PAGE = ROOT / "screenshots" / "deck" / "pdf_fy2023_p82.png"   # FY2023 report, PDF page 82: Table A8-6, bills paid by method
PDF_CROP = (97, 100, 1800, 1065)                                    # the table and its notes, in the PNG's pixels (x, y, w, h)
HOME_CROP = (0, 0, 1440, 852)                                       # the Dashboard's tiles and first charts, same shape as PDF_CROP

st.DECK_NAME = "The dashboard"
st.KICKERS.update({"V · What the data shows": "What the data shows", "V · Sources": "Checking a number"})


def pdf_page() -> Path:
    """FY2023 report, PDF page 82 as a PNG, rendered once from pdf/ (scripts/build_short_talk.py makes the same file)."""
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
    st.plate(s, (st.SW - 5.0) / 2, 2.25, 5.0, 0.38, "The dashboard  ·  December 2026", size=10.5)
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


def problem(ctx: Ctx) -> None:
    """Slide: forty years of answers exist only as PDF pages; three problems that causes for anyone using them; the goal."""
    s = ctx.new()
    db = ctx.d["db"]
    st.header(s, "The problem", f"Forty years of answers, locked in {db['pages']:,} PDF pages")
    # three printed "pages", fanned like papers on a counter (the deep dive's problem slide)
    pages = [("FY2010 report", "12,618", -3.0, 0.0), ("FY2016 report", "13,287", 1.0, 0.3), ("FY2018 report", "12,465", 3.5, 0.6)]
    for i, (rep, val, rot, dy) in enumerate(pages):
        x, y = st.MX + 0.1 + i * 1.95, 2.05 + dy
        pg = st.box(s, x, y, 2.35, 2.45, fill=st.WHITE, line=st.LINE_STRONG, line_w=0.75, radius=0.02, objname=f"Printed page: {rep}")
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
    x0 = 7.0
    w0 = st.SW - st.MX - x0
    items = [("Only PDFs", f"{len(db['reports'])} annual reports and no spreadsheet or database: every number sits on a printed page."),
             ("No easy way to follow a trend", "Tables are renamed and redesigned between editions, so one 40-year line means opening "
                                               "every edition and stitching it together by hand."),
             ("Hard to know what to trust", "Later editions restate earlier years, like the three numbers on the left. Which one is "
                                            "right, and where was it printed?")]
    y = 1.9
    for i, (head, body) in enumerate(items):
        st.number(s, x0, y + 0.03, 0.42, i + 1, size=13)
        st.text(s, x0 + 0.58, y, w0 - 0.58, 0.35, head, size=15, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, x0 + 0.58, y + 0.37, w0 - 0.58, 0.68, body, size=12.5, color=st.INK2, line=1.05)
        y += 1.12
    st.card(s, x0, 5.35, w0, 1.45, dark=True, opacity=0.92)
    st.text(s, x0 + 0.25, 5.5, w0 - 0.5, 0.3, "Our goal", size=10, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=2)
    st.text(s, x0 + 0.25, 5.84, w0 - 0.5, 0.9, "One dashboard where anyone can explore every number, follow it across forty years, and "
            "check it against the page it was printed on.", size=13.5, color=st.WHITE, line=1.07)


def pipeline(ctx: Ctx) -> None:
    """Slide: the pipeline as one idea: a report PDF in, three steps, every page of the dashboard out; what it has read so far, and
    what happens when next year's report arrives."""
    s = ctx.new()
    db = ctx.d["db"]
    st.header(s, "The pipeline", "Any report in, and the whole dashboard is updated")
    w_pic, gap = 3.9, 0.45
    x_mid = st.MX + w_pic + gap
    w_mid = st.SW - 2 * st.MX - 2 * (w_pic + gap)
    x_out = st.SW - st.MX - w_pic
    top = 2.12
    st.text(s, st.MX, 1.74, w_pic, 0.3, [[("In  ·  ", {"font": st.BODY_BOLD, "color": st.BRONZE_INK, "italic": False}),
                                          ("a report PDF, exactly as printed", {})]], size=11, color=st.INK3, italic=True)
    h = st.screenshot(s, str(pdf_page()), PDF_CROP, st.MX, top, w_pic, objname="In: a report PDF, FY2023 Table A8-6, page 82")
    st.text(s, x_out, 1.74, w_pic, 0.3, [[("Out  ·  ", {"font": st.BODY_BOLD, "color": st.BRONZE_INK, "italic": False}),
                                         ("every page of the dashboard", {})]], size=11, color=st.INK3, italic=True)
    st.screenshot(s, "mine.png", HOME_CROP, x_out, top, w_pic, objname="Out: the dashboard's home page")
    for gx in (st.MX + w_pic, x_mid + w_mid):
        for k in range(2):
            st.chevron(s, gx + 0.06 + k * 0.17, top + h / 2 - 0.22, 0.24, 0.44, fill=st.BRASS, opacity=0.55 + 0.45 * k)
    # the pipeline itself: one dark card, three steps
    st.card(s, x_mid, top, w_mid, h, dark=True, opacity=0.94, objname="The pipeline")
    st.text(s, x_mid + 0.22, top + 0.16, w_mid - 0.4, 0.3, "The pipeline", size=10, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True,
            spacing=2)
    steps = [("Reads every table", "every number, with its page"), ("A reviewer approves", "nothing changes until then"),
             ("A new data version", "every page switches over")]
    row = (h - 0.55) / 3
    for i, (head, body) in enumerate(steps):
        y = top + 0.55 + i * row
        st.number(s, x_mid + 0.22, y + 0.03, 0.36, i + 1, size=12)
        st.text(s, x_mid + 0.72, y - 0.02, w_mid - 0.85, 0.3, head, size=13.5, color=st.WHITE, font=st.BODY_BOLD)
        st.text(s, x_mid + 0.72, y + 0.28, w_mid - 0.85, 0.3, body, size=11, color=st.MUTED_ON_DARK)
    # so far, and next year
    y0, hb = top + h + 0.4, 1.95
    w_left = x_mid + w_mid - st.MX
    st.card(s, st.MX, y0, w_left, hb)
    st.text(s, st.MX + 0.25, y0 + 0.15, 3.0, 0.3, "Read so far", size=10, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=2)
    stats = [(f"{len(db['reports'])}", "annual reports"), (f"{db['pages']:,}", "PDF pages"), (f"{db['tables']:,}", "tables"),
             (f"{db['cells']:,}", "printed numbers")]
    cw = (w_left - 0.5) / len(stats)
    for i, (v, label) in enumerate(stats):
        st.stat(s, st.MX + 0.25 + i * cw, y0 + 0.45, cw - 0.1, v, label, size=28, label_size=11.5)
    st.text(s, st.MX + 0.25, y0 + hb - 0.47, w_left - 0.5, 0.35,
            f"{db['year_lo']}–{db['year_hi']}  ·  Python: pdfplumber reads the PDFs, DuckDB holds the data, Dash and Plotly draw the "
            "dashboard", size=10.5, color=st.INK3, italic=True)
    st.card(s, x_out, y0, w_pic, hb, dark=True, opacity=0.92)
    st.text(s, x_out + 0.22, y0 + 0.15, w_pic - 0.4, 0.3, "Next year's report", size=10, color=st.BRASS_LIGHT, font=st.BODY_BOLD,
            caps=True, spacing=2)
    st.text(s, x_out + 0.22, y0 + 0.47, w_pic - 0.44, 0.9, [[("Publish the PDF in the Report Library and press ", {}),
                                                             ("Extract its tables", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
                                                             (". Same code, same review: no programming needed.", {})]],
            size=12.5, color=st.WHITE, line=1.07)
    st.text(s, x_out + 0.22, y0 + hb - 0.55, w_pic - 0.44, 0.45, "Made from the report template, a report reads cleanly; Check a PDF "
            "explains any problem first.", size=10, color=st.MUTED_ON_DARK, italic=True, line=1.02)


def close(ctx: Ctx) -> None:
    """The closing slide: questions, the project's numbers, and the credits."""
    s = ctx.new("dark", footer=False)
    d = ctx.d
    st.picture(s, assets.emblem(), (st.SW - 1.3) / 2, 0.9, 1.3, 1.3, objname="Seal")
    st.text(s, 0.5, 2.45, st.SW - 1.0, 1.1, "Questions?", size=60, color=st.WHITE, font=st.HEAD, align="c", anchor="m", objname="Title")
    st.rule(s, (st.SW - 2.2) / 2, 3.7, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 3.9, st.SW - 1.0, 0.6, "Happy to show any page live", size=22, color=st.ENGRAVED, font=st.HEAD, italic=True, align="c")
    facts = [(f"{len(d['db']['reports'])}", "annual reports"), (f"{d['db']['cells']:,}", "printed numbers"),
             (f"{len(tour.SIDEBAR)}", "dashboard pages"), (f"{d['topics']['graphs']}", "Topics graphs"),
             (f"{d['insights']['series']:,}", "series scored"), (f"{len(d['code']['tools'])}", "AI tools")]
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
    return """
    Good afternoon. I'm Seth Weese from team Code Indigo, and this is ChallengeX Analytics: a dashboard over forty years of the Postal
    Service's Household Diary Study. A minute on the problem, one slide on how the data gets in, and the rest of the time in the
    dashboard itself.
    """


def _n_problem(d: dict) -> str:
    db = d["db"]
    return f"""
    Since 1987 the Postal Service has asked American households how they use the mail: what arrives, what they send, how they pay
    their bills. It's one of the best records of how mail is changing. But the answers were only ever published as PDF reports:
    {len(db['reports'])} of them, {db['pages']:,} pages in the set we have.

    That causes three problems. There's no spreadsheet or database, just numbers on printed pages. You can't easily follow a trend,
    because tables are renamed and redesigned between editions: Standard Mail became Marketing Mail, and FY2024 changed the units
    completely. And it's hard to know what to trust: on the left, the same number, First-Class bills households received in 2000,
    printed three different ways in three reports, because USPS restates the past.

    So our goal: one dashboard where anyone can explore every number, follow it across forty years, and check it against the page it
    was printed on.
    """


def _n_pipeline(d: dict) -> str:
    db = d["db"]
    return f"""
    Getting the data in is one simple idea: any report PDF goes in, and the whole dashboard comes out updated.

    The pipeline reads every table in the report, every number, and remembers the page each one was printed on. It doesn't write
    straight into the data: the result becomes a change request, and a reviewer who isn't the author approves it. Then it's published
    as a new data version, and every page switches over. The Topics graphs, the forecasts, the rankings and the AI's summaries are all
    worked out again from the new data.

    That's how we loaded {len(db['reports'])} reports: {db['pages']:,} pages, {db['tables']:,} tables, {db['cells']:,} printed
    numbers. And it isn't a one-off script. When next year's report comes out, someone publishes the PDF in the Report Library and
    presses Extract its tables: same code, same review, no programming needed.
    """


def _n_data(d: dict) -> str:
    ser = d["topics"]["series"]
    mail = ser["bills-paid-by-method-detail"]["lines"]["Mail"]
    inet = ser["internet-access"]["lines"]["With internet access"]
    shop = ser["online-shopping"]["lines"]["Made an online purchase"]
    return f"""
    Here's what that makes possible. This chart joins about twenty-five years of reports into one line per way of paying bills,
    through renamed tables and restated years. In {mail['years'][0]}, {mail['values'][0]:.0f} percent of bill payments went through
    the mail; by {mail['years'][-1]}, {mail['values'][-1]:.0f} percent. Online payments took over, first by computer and then by
    phone. On the right, why: households online went from {inet['values'][0]:.0f} to {inet['values'][-1]:.0f} percent, and
    households shopping online from {shop['values'][0]:.0f} to {shop['values'][-1]:.0f}.

    Mail didn't die, it changed. Seeing that takes one click in the dashboard instead of an afternoon with twenty PDFs. So let's go into
    the dashboard.
    """


def _n_map(d: dict) -> str:
    return f"""
    The dashboard has {len(tour.SIDEBAR)} pages in five groups down the sidebar: Explore, AI, Workspace, Data changes and
    Administration. Every page has the same shape: a header, a tab bar with the working view first and an About tab last that explains
    the page step by step, and an Ask AI button.

    What you see depends on your role, along the bottom. Viewers get the explore pages. Analysts add the analysis pages, the AI
    assistant and proposing changes. Reviewers approve other people's changes, administrators manage accounts, and root can do
    everything. The server checks the role on every page and every button, not just by hiding links.
    """


def _n_outlook(d: dict) -> str:
    cnt = d["insights"]["counts"]
    return f"""
    Signing in opens the Dashboard, on its Outlook tab: where every series in every report is heading over the next ten years if its
    pattern continues.

    At the top, What we expect: a short summary the AI wrote from the projections, and every number in it was checked before it was
    shown. Below it, the series coming up and in decline the most, each with its likely range and how sure the forecast is.

    Of {sum(cnt.values()):,} series, {cnt['rising']:,} are coming up, {cnt['declining']:,} are in decline, {cnt['steady']:,} are
    steady and folded away, and {cnt['uncertain']:,} are too uncertain to call, because a projection that could go either way
    shouldn't be shown as a trend.
    """


def _n_topics(d: dict) -> str:
    t = d["topics"]
    return f"""
    The Topics tab is the quick read: {t['graphs']} curated graphs in {len(t['per_topic'])} topics, from mail volume to bills, packages
    and households online. Each card says what it measures, its latest value and its change since the first year.

    Each graph follows one measure through every edition, joined across renamings and across the FY2024 redesign, with a warning
    wherever older numbers were converted. Viewers get this tab too, and Explore this graph opens its own page.
    """


def _n_topic_page(d: dict) -> str:
    lines = d["topics"]["series"]["bills-paid-by-method"]["lines"]
    mail, elec = lines["Mail"], lines["Electronic"]
    return f"""
    This is one graph's page: How bills get paid, the same story as a minute ago, as mail against electronic: by {mail['years'][-1]},
    {mail['values'][-1]:.0f} percent by mail and {elec['values'][-1]:.0f} percent electronic. Everything behind the graph is a tab
    away.

    Trend: pick lines, switch the chart type, add a five-year forecast, save it. Numbers and sources: every value, with the report and
    page it came from. Printed and converted: older numbers as printed and as carried into the new layout. Forecast working: which
    formula was chosen and how accurate it was on past years. Write-up and PDF: an AI draft whose numbers are checked, and export as a
    PDF. And About this graph: what it measures and its caveats.
    """


def _n_mine(d: dict) -> str:
    return """
    My dashboard is the board each person builds for themselves. Headline tiles with the latest value, its change and a sparkline;
    charts of any Topics graph; the top insights; and What changed: plain sentences worked out in code from the numbers, like the year
    paying bills electronically overtook paying by mail.

    Customise, on the right, adds a card, and you can move, resize, edit or remove any card. An As of year picker takes the whole board
    back in time. The layout is saved to your own account, and Reset brings back the default.
    """


def _n_whatif(d: dict) -> str:
    return """
    What if lets an analyst describe a future in plain words. Here: what if USPS becomes the main carrier again and people use the
    internet less?

    The AI turns that into assumptions about six drivers, shown as sliders: how far each ends up above or below its own forecast. Then
    code, not the AI, recalculates every series' ten-year path from how it has moved with those drivers in the past, and shows what
    rises and falls the most. The AI writes the story at the top, and every number in it is checked.

    You can move any slider, download the result or keep it in My files. And the page says plainly that it's a pattern from the past,
    not proof of cause.
    """


def _n_insights(d: dict) -> str:
    ins = d["insights"]
    return f"""
    Trends is the analyst's page. Its first tab, Insights, scores every row of every table, {ins['series']:,} series, and ranks them
    like a stock market's movers: by the move since the previous figure, the surprise against its forecast, the outlook, or how much
    that outlook was revised since the last data version. Flags say when to check the printed page first.

    The scan runs in the background, about {tour._secs(ins)} seconds, every time new data is published. That's how a new report shows
    up here on its own.
    """  # noqa: SLF001 - the tour's rounding of the scan time


def _n_traceable(d: dict) -> str:
    return """
    This is what makes it trustworthy. Every view of table data, whether a chart, a table, a card or an AI answer, says where its
    numbers were printed: which report, which table, which page. One click opens that exact page in the dashboard's own PDF viewer, in
    the same tab, and Back returns you.

    Here it's the FY2023 report at page 82: the bills table from the pipeline slide. Anyone can check any number with their own eyes,
    and that's only possible because the pipeline kept the page for every number it read.
    """


def _n_ai(d: dict) -> str:
    return f"""
    AI runs through the whole dashboard. The Ask AI pop-up, on the left, is on every page and knows which page, tab and table you're
    looking at. Here it was asked how the share of bills paid by mail has changed since 2010: from 47 to 14 percent, a fall of 33
    points. Under the answer, Printed in links open each number's page.

    The AI assistant page, on the right, is the same chat full size. It can do what an analyst can, with {len(d['code']['tools'])}
    tools: find tables, chart, forecast, build reports and prepare data changes.

    Two rules keep it safe. Every number it gives must match what its tools returned, or it's sent back to try again. And it never
    changes anything itself: it prepares a card, and you press Save or Submit. It can't approve, publish or roll back.
    """


def _n_reports_files(d: dict) -> str:
    return """
    Two pages for keeping and sharing work. Reports builds one printable PDF from any Topics graphs: the charts, five-year forecasts,
    the numbers behind each chart, and optional AI write-ups with an executive summary.

    A copy goes to My files: each person's private, Drive-style storage for reports, saved charts, graph drafts, What if scenarios and
    spreadsheets. Nobody else can open them, and the server checks that every time.
    """


def _n_make_graph(d: dict) -> str:
    return """
    Make a graph is the quickest way to a chart. Paste a table, drop in a spreadsheet, or pick a published table, and it draws every
    graph that suits the data, the most useful one big. Say what you want to show, and Let the AI pick chooses one and writes its title
    and description. Keep it in My files, or, for a published table, propose it as a new Topics graph.
    """


def _n_changes(d: dict) -> str:
    return """
    Last, how the data changes, which brings us back to the pipeline. Nobody edits the live data. Add data takes a new table, a new year
    or a correction, suggests which published table it continues, and runs checks. In Requests, a reviewer who isn't the author sees a
    preview and approves or rejects it. Approving copies the data, applies the change to the copy and makes that the next version.

    Every version is kept, root can roll back, and a new report's tables go through exactly the same review.
    """


def _n_close(d: dict) -> str:
    return f"""
    So that's ChallengeX Analytics: forty years of household mail, pulled out of {len(d['db']['reports'])} PDF reports and made
    explorable, down to the printed page. Thank you to Jay Lee, our mentor, and to the Challenge X program. I'm happy to take questions,
    or to show any page live.
    """


# -- the running order ---------------------------------------------------------------------------------------------------------

# (section to start, slide, seconds, notes): about 1:15 of opening, 1:45 on the pipeline and its payoff, 8:10 in the dashboard.
ORDER = [
    ("Opening", title, 20, _n_title),
    (None, problem, 60, _n_problem),
    ("The pipeline", pipeline, 60, _n_pipeline),
    (None, s2.data_bills, 45, _n_data),
    ("The dashboard", tour.finding_your_way, 40, _n_map),
    (None, tour.outlook, 50, _n_outlook),
    (None, tour.topics, 35, _n_topics),
    (None, tour.topic_page, 40, _n_topic_page),
    (None, tour.my_dashboard, 40, _n_mine),
    (None, tour.what_if, 50, _n_whatif),
    (None, tour.insights, 40, _n_insights),
    ("Checking & AI", s2.traceable, 40, _n_traceable),
    (None, tour.ai, 55, _n_ai),
    ("Keeping & changing", tour.reports_files, 30, _n_reports_files),
    (None, tour.make_graph, 30, _n_make_graph),
    (None, tour.data_changes, 35, _n_changes),
    ("Close", close, 20, _n_close),
]


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def _reflow(text: str) -> str:
    """Notes as flowing paragraphs (the source wraps them; presenter view should not), separated by blank lines."""
    paras = [" ".join(line.strip() for line in block.splitlines() if line.strip()) for block in text.strip().split("\n\n")]
    return "\n\n".join(p for p in paras if p)


def build(out: Path = OUT, refresh: bool = False) -> Path:
    """Build the deck and save it; every slide's notes are this talk's, headed by its time and the running total."""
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
    prs.core_properties.title = "ChallengeX Analytics: the dashboard (15 minutes)"
    prs.core_properties.author = "Code Indigo"
    prs.core_properties.subject = "The USPS Household Diary Study dashboard: the problem, the PDF pipeline in one idea, and the dashboard"
    prs.save(out)
    print(f"Wrote {out} ({ctx.n} slides, about {_clock(elapsed)} of talking)")
    return out


if __name__ == "__main__":
    build(refresh="--refresh" in sys.argv)
