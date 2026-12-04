"""Build "ChallengeX - Dashboard Tour.pptx": a 15-minute talk that walks through the dashboard page by page, in the deep dive's look.

    python scripts/serve_check.py --live --ai          # in another terminal, for the screenshots
    python scripts/deck_screenshots.py                 # the deep dive's shots (screenshots/deck/*.png), if missing
    python scripts/tour_screenshots.py                 # this deck's extra shots (screenshots/deck/tour/*.png)
    python scripts/build_dashboard_tour.py             # numbers from screenshots/deck/deck_data.json, as build_deep_dive.py
    python -m scripts.deep_dive.render "ChallengeX - Dashboard Tour.pptx" screenshots/deck/render_tour

Three slides explain the dashboard (what it is, how it's organised, how every page works), then one slide per page, with the
home page's tabs on slides of their own and every other page's tabs named on its slide, then a summary. Every slide's notes start
with its time and the running total: about 12 minutes of talking (the notes run ~1,750 words, ~150 a minute), leaving
about three minutes for questions.
"""
from __future__ import annotations

import sys
from pathlib import Path

from pptx.enum.dml import MSO_LINE_DASH_STYLE

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.deep_dive import assets, data  # noqa: E402
from scripts.deep_dive import slides_1 as s1  # noqa: E402
from scripts.deep_dive import style as st  # noqa: E402
from scripts.deep_dive.deck import Ctx  # noqa: E402

OUT = ROOT / "ChallengeX - Dashboard Tour.pptx"
TOUR = ROOT / "screenshots" / "deck" / "tour"
st.DECK_NAME = "A tour of the dashboard"

# Tabs per page, as root sees them (tests/test_subpages.py:ROOT_TABS); the AI assistant and the viewer have none.
TABS = {"Dashboard": 5, "Topic pages": 6, "Trends": 7, "Report Library": 7, "My files": 2, "Reports": 2, "Data Quality": 4,
        "Requests": 4, "Make a graph": 2, "Add data": 5, "Data versions": 3, "Users": 6, "Activity log": 4, "My account": 2}
SIDEBAR = ["Dashboard", "Trends", "Report Library", "AI assistant", "My files", "Reports", "Data Quality", "Requests", "Make a graph",
           "Add data", "Data versions", "Users", "Activity log"]

# The framed-screenshot geometry (scripts/deep_dive/assets.framed): a 1700 px picture inside a 22 px bronze frame.
_INNER, _T = 1700, 22


def tour(name: str) -> str:
    """A screenshot of this deck's own (screenshots/deck/tour/), as the path st.screenshot takes."""
    return str(TOUR / name)


def width_for(crop: tuple[int, int, int, int], h: float) -> float:
    """The frame width that makes a framed screenshot of `crop` exactly `h` inches tall."""
    return h * (_INNER + 2 * _T) / (crop[3] * _INNER / crop[2] + 2 * _T)


def at(x: float, y: float, w: float, crop: tuple[int, int, int, int], px: float, py: float) -> tuple[float, float]:
    """Where pixel (px, py) of a screenshot framed at (x, y, w) with `crop` lands on the slide, in inches."""
    k = w / (_INNER + 2 * _T)
    return x + k * (_T + (px - crop[0]) * _INNER / crop[2]), y + k * (_T + (py - crop[1]) * _INNER / crop[2])


def _secs(ins: dict) -> int:
    """The insights scan's time in whole seconds, rounded half up (24.5 s reads as 25)."""
    return int(ins["seconds"] + 0.5)


def tab_rows(s, x, y, w, rows, *, step=0.78, d=0.38, head=14, body=11.5, enamel=()) -> None:
    """Numbered rows: a brass number plate, a tab's (or step's) name, and a line or two about it."""
    for i, (name, about) in enumerate(rows):
        st.number(s, x, y + 0.02, d, i + 1, size=d * 32, tone="enamel" if name in enamel else "brass")
        st.text(s, x + d + 0.14, y - 0.03, w - d - 0.14, 0.32, name, size=head, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x + d + 0.14, y + 0.29, w - d - 0.14, step - 0.3, about, size=body, color=st.INK2, line=1.03)
        y += step


def caption(s, x, y, w, head, body, *, size=11.5, head_size=15) -> None:
    """A screenshot's caption: a bold name and a line under it."""
    st.text(s, x, y, w, 0.34, head, size=head_size, color=st.NAVY, font=st.HEAD, bold=True)
    st.text(s, x, y + 0.36, w, 0.8, body, size=size, color=st.INK2, line=1.05)


def tabs_line(s, x, y, w, tabs: list[str], *, size=10.5) -> None:
    """'Tabs: A · B · C' in small print, under a page's screenshot."""
    st.text(s, x, y, w, 0.3, [[("Tabs  ", {"font": st.BODY_BOLD, "color": st.BRONZE_INK}), ("  ·  ".join(tabs), {})]], size=size,
            color=st.INK3)


# -- opening ----------------------------------------------------------------------------------------------------------------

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
    st.plate(s, (st.SW - 5.0) / 2, 2.25, 5.0, 0.38, "A tour of the dashboard  ·  December 2026", size=10.5)
    st.text(s, 0.5, 2.78, st.SW - 1.0, 1.0, [[("ChallengeX Analytics", {"spacing": 1.5})]], size=54, color=st.WHITE, font=st.HEAD,
            align="c", anchor="m", objname="Title")
    st.text(s, 0.5, 3.8, st.SW - 1.0, 0.6, "Four decades of household mail, made explorable", size=24, color=st.ENGRAVED, font=st.HEAD,
            italic=True, align="c")
    st.rule(s, (st.SW - 2.2) / 2, 4.55, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 4.68, st.SW - 1.0, 0.4,
            f"The USPS Household Diary Study  ·  {len(SIDEBAR)} pages  ·  {sum(TABS.values())} tabs  ·  "
            f"{d['db']['cells']:,} printed numbers  ·  {d['db']['year_lo']}–{d['db']['year_hi']}", size=13.5, color=st.MUTED_ON_DARK, align="c")
    st.text(s, 0.5, 6.55, st.SW - 1.0, 0.4,
            [[("Code Indigo", {"font": st.BODY_BOLD, "color": st.ENGRAVED}), ("   ·   Seth Weese   ·   Mentor: Jay Lee   ·   "
              "George Mason University, Challenge X", {})]], size=13, color=st.MUTED_ON_DARK, align="c")


def what_it_is(ctx: Ctx) -> None:
    """Slide: what the dashboard is (the study, the numbers) and the five things it lets you do, which are the talk's order."""
    s = ctx.new()
    db = ctx.d["db"]
    st.header(s, "The dashboard", "One place to explore, check and question 40 years of household mail")
    st.card(s, st.MX, 1.8, 5.1, 5.05)
    st.text(s, st.MX + 0.25, 1.95, 4.6, 0.3, "The data", size=10, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=2)
    st.text(s, st.MX + 0.25, 2.3, 4.6, 2.0, [
        {"runs": "Since 1987 the Postal Service's Household Diary Study has asked American households how they use the mail. The "
                 "answers were published only as PDF reports.", "after": 8},
        {"runs": [("ChallengeX Analytics", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  (" reads every table out of those reports and puts it in one web dashboard: every number, every year, with the page "
                   "it was printed on.", {})]},
    ], size=13, color=st.INK, line=1.1)
    stats = [(f"{len(db['reports'])}", "annual reports"), (f"{db['pages']:,}", "PDF pages read"),
             (f"{db['cells']:,}", "printed numbers"), (f"{db['year_lo']}–{db['year_hi']}", "years covered")]
    for i, (v, label) in enumerate(stats):
        x, y = st.MX + 0.25 + (i % 2) * 2.35, 4.6 + (i // 2) * 1.08
        st.stat(s, x, y, 2.25, v, label, size=28, label_size=11.5)
    x0, w0 = 6.05, st.SW - st.MX - 6.05
    st.text(s, x0, 1.82, w0, 0.3, "What you can do with it", size=10, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=2)
    rows = [("Explore", "See where household mail is heading: headline numbers, 23 curated graphs, every series ranked and projected.",
             "Dashboard · Topic pages · Trends"),
            ("Check", "Every chart and table names the report and page it came from, and one click opens that page.",
             "Sources · Report Library · viewer · Data Quality"),
            ("Ask", "Ask questions in plain words on any page. Every number in an answer is checked.", "AI assistant · Ask AI"),
            ("Keep & share", "Build PDF reports and graphs, and keep them in your own private storage.",
             "Reports · Make a graph · My files"),
            ("Change safely", "New data goes in as a request, a second person approves it, and every version is kept.",
             "Add data · Requests · Data versions")]
    y = 2.22
    for i, (head, body, pages) in enumerate(rows):
        st.number(s, x0, y + 0.03, 0.44, i + 1, size=14)
        st.text(s, x0 + 0.6, y - 0.02, 2.2, 0.34, head, size=16, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x0 + 2.45, y + 0.02, w0 - 2.45, 0.3, pages, size=10.5, color=st.BRONZE_INK, italic=True, align="r")
        st.text(s, x0 + 0.6, y + 0.33, w0 - 0.6, 0.55, body, size=12.5, color=st.INK2, line=1.03)
        y += 0.93


def finding_your_way(ctx: Ctx) -> None:
    """Slide: the sidebar's five groups and their pages (with tab counts), and the five roles that decide what each person sees."""
    s = ctx.new()
    st.header(s, "Finding your way", f"Five groups in the sidebar, {len(SIDEBAR)} pages, a tab bar on every page")
    crop = (0, 0, 248, 700)
    wsh = width_for(crop, 5.05)
    st.screenshot(s, tour("nav_expanded.png"), crop, st.MX, 1.8, wsh, objname="Screenshot: the sidebar with its names shown")
    x0 = st.MX + wsh + 0.4
    groups = [("Explore", ["Dashboard", "Trends", "Report Library"], ["Topic pages", "Viewer"]),
              ("AI", ["AI assistant"], ["Ask AI pop-up"]),
              ("Workspace", ["My files", "Reports", "Data Quality"], []),
              ("Data changes", ["Requests", "Make a graph", "Add data", "Data versions"], []),
              ("Administration", ["Users", "Activity log"], ["My account"])]
    extra = {"Viewer": "opens sources", "Ask AI pop-up": "on every page", "AI assistant": "a chat"}
    y = 1.82
    for group, pages, reached in groups:
        st.plate(s, x0, y + 0.1, 1.95, 0.34, group, size=9)
        x = x0 + 2.12
        for page in pages + reached:
            sub = f"{TABS[page]} tabs" if page in TABS else extra.get(page, "")
            w = max(len(page) * 0.098, len(sub) * 0.078) + 0.34
            side = page in reached
            st.box(s, x, y, w, 0.56, fill=st.WHITE, opacity=0.55 if side else 0.9, line=st.LINE_STRONG if side else "D8C9A6",
                   line_w=0.9, radius=0.06, dash=MSO_LINE_DASH_STYLE.DASH if side else None, objname=f"Page: {page}")
            st.text(s, x + 0.12, y + 0.04, w - 0.2, 0.28, page, size=12, color=st.INK2 if side else st.NAVY, font=st.BODY_BOLD)
            st.text(s, x + 0.12, y + 0.29, w - 0.2, 0.24, sub, size=10, color=st.INK3, italic=side)
            x += w + 0.12
        y += 0.68
    st.text(s, x0 + 2.12, y - 0.04, 6.0, 0.26, "Dashed: reached from other pages, not the sidebar", size=9.5, color=st.INK3, italic=True)
    y = 5.42
    st.text(s, x0, y, st.SW - st.MX - x0, 0.3, "Five roles: the server checks the role on every page and every button", size=10,
            color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=1.2)
    roles = [("Viewer", "Dashboard, Topics, Library, Reports, My files; the Explain pop-up"),
             ("Analyst", "+ Trends, Data Quality, What if, AI assistant; proposes changes"),
             ("Reviewer", "+ approves or rejects other people's requests"),
             ("Administrator", "+ manages accounts and reads the activity log"),
             ("Root", "Everything, including administrators and roll back")]
    cw = (st.SW - st.MX - x0 - 4 * 0.12) / 5
    for i, (role, can) in enumerate(roles):
        x = x0 + i * (cw + 0.12)
        st.card(s, x, y + 0.36, cw, 1.08, dark=i == 4, opacity=0.92 if i == 4 else None)
        st.text(s, x + 0.12, y + 0.42, cw - 0.2, 0.3, role, size=13, color=st.ENGRAVED if i == 4 else st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x + 0.12, y + 0.73, cw - 0.2, 0.7, can, size=10, color=st.WHITE if i == 4 else st.INK2, line=1.0)


def every_page(ctx: Ctx) -> None:
    """Slide: the parts every page has, numbered on a Topics graph's page."""
    s = ctx.new()
    st.header(s, "Every page", "Every page works the same way")
    crop = (0, 0, 1440, 1060)
    w = width_for(crop, 4.85)
    x, y = st.MX, 1.85
    st.screenshot(s, "topic_bills.png", crop, x, y, w, objname="Screenshot: a Topics graph's page, How bills get paid")
    marks = [(40, 722), (770, 30), (1160, 122), (935, 172), (1100, 929), (1388, 902), (56, 1012)]
    for i, (px, py) in enumerate(marks):
        cx, cy = at(x, y, w, crop, px, py)
        st.number(s, cx - 0.16, cy - 0.16, 0.32, i + 1, size=11, tone="enamel")
    x0 = x + w + 0.4
    rows = [("Sidebar", "An icon for every page you can open; » shows their names."),
            ("Top bar", "Which data version is live, Refresh data, your account."),
            ("Header", "The page's name, and one sentence on what it's for."),
            ("Tabs", "Working view first; About, always last, explains the page."),
            ("Sources", "Report, table and page under every chart; Open at page 31."),
            ("Ask AI", "The AI pop-up, on every page. It knows where you are."),
            ("Carried over", "A warning wherever older numbers were converted.")]
    yy = 1.8
    for i, (head, body) in enumerate(rows):
        st.number(s, x0, yy + 0.02, 0.36, i + 1, size=12, tone="enamel")
        st.text(s, x0 + 0.5, yy - 0.03, st.SW - st.MX - x0 - 0.5, 0.3, head, size=14, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x0 + 0.5, yy + 0.27, st.SW - st.MX - x0 - 0.5, 0.42, body, size=11.5, color=st.INK2, line=1.02)
        yy += 0.72


# -- the home page -------------------------------------------------------------------------------------------------------------

def outlook(ctx: Ctx) -> None:
    """Slide: the Dashboard's Outlook tab, with the count of series in each outlook class."""
    s = ctx.new()
    cnt = ctx.d["insights"]["counts"]
    total = sum(cnt.values())
    st.header(s, "Dashboard · Outlook", "Outlook: where every series is heading over the next ten years")
    crop = (0, 95, 1440, 900)
    st.screenshot(s, "outlook.png", crop, st.MX, 1.8, 7.75, objname="Screenshot: the Dashboard's Outlook tab")
    x0, w0 = 8.8, st.SW - st.MX - 8.8
    st.card(s, x0, 1.8, w0, 2.35)
    classes = [("steady", "Steady (folded away)", st.NAVY2), ("declining", "In decline", st.RED), ("rising", "Coming up", st.GREEN),
               ("uncertain", "Too uncertain to call", st.LINE_STRONG)]
    st.doughnut(s, x0 + 0.05, 1.9, 2.1, [cnt[k] for k, _, _ in classes], [c for _, _, c in classes], hole=62, objname="Outlook classes")
    st.text(s, x0 + 0.05, 2.68, 2.1, 0.4, f"{total:,}", size=19, color=st.NAVY, font=st.HEAD, bold=True, align="c", anchor="m")
    st.text(s, x0 + 0.05, 3.05, 2.1, 0.25, "series", size=9.5, color=st.INK3, align="c")
    yy = 2.0
    for k, label, colour in classes:
        st.box(s, x0 + 2.2, yy + 0.07, 0.18, 0.18, fill=colour, radius=0.03)
        st.text(s, x0 + 2.45, yy, w0 - 2.5, 0.5, [[(f"{cnt[k]:,}", {"font": st.BODY_BOLD, "color": st.NAVY})], [(label, {})]],
                size=10.5, color=st.INK2, line=0.98)
        yy += 0.52
    rows = [("What we expect", "A summary the AI writes from the projections. Every number in it is checked before it's shown."),
            ("Coming up · In decline", "The biggest projected rises and falls, each with its likely range and how sure the forecast is."),
            ("Every table", "Narrow it to one table, or open any series year by year.")]
    tab_rows(s, x0, 4.4, w0, rows, step=0.82, d=0.34, head=13.5, body=11)


def topics(ctx: Ctx) -> None:
    """Slide: the Dashboard's Topics tab, with the number of graphs in each topic."""
    s = ctx.new()
    t = ctx.d["topics"]
    st.header(s, "Dashboard · Topics", f"Topics: {t['graphs']} curated graphs, one measure through every edition")
    crop = (0, 95, 1440, 860)
    w = 7.35
    st.screenshot(s, "topics.png", crop, st.SW - st.MX - w, 1.8, w, objname="Screenshot: the Dashboard's Topics tab")
    w0 = st.SW - 2 * st.MX - w - 0.4
    st.text(s, st.MX, 1.8, w0, 0.3, f"Graphs per topic  ·  {len(t['per_topic'])} topics", size=10, color=st.BRONZE_INK,
            font=st.BODY_BOLD, caps=True, spacing=1.5)
    per = t["per_topic"]
    st.bar_chart(s, st.MX - 0.1, 2.08, w0 + 0.1, 2.35, list(per.keys()), list(per.values()), color=st.NAVY2, gap=40, size=10.5,
                 objname="Graphs per topic")
    st.text(s, st.MX, 4.6, w0, 2.3, [
        {"runs": [("Each card: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("what it measures, its latest value, the change since its first year, and Explore this graph →.", {})], "after": 8},
        {"runs": [("One line across every edition: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("joined across renamings (Standard Mail became Marketing Mail) and the FY2024 redesign, with a warning where "
                   "numbers were converted.", {})], "after": 8},
        {"runs": [("For everyone: ", {"font": st.BODY_BOLD, "color": st.NAVY}), ("viewers get this tab too.", {})]},
    ], size=12, color=st.INK2, line=1.07)


def topic_page(ctx: Ctx) -> None:
    """Slide: one Topics graph's own page and its six tabs."""
    s = ctx.new()
    st.header(s, "Topics · one graph", "A Topic page: one graph, and everything behind it")
    crop = (0, 0, 1440, 960)
    w = width_for(crop, 4.65)
    h = st.screenshot(s, "topic_bills.png", crop, st.MX, 1.8, w, objname="Screenshot: Topics graph page, How bills get paid")
    x0 = st.MX + w + 0.45
    rows = [("Trend", "Pick lines, switch chart type, add a five-year forecast, save it to My files."),
            ("Numbers & sources", "Every value in a table, with the report and page it came from."),
            ("Printed & converted", "Older numbers as printed, and as carried into the newer layout."),
            ("Forecast working", "Which formula was chosen, how it was fitted, how accurate it was."),
            ("Write-up & PDF", "An AI draft whose numbers are checked, and Export as PDF."),
            ("About this graph", "What it measures, its caveats, and Propose retiring this graph.")]
    tab_rows(s, x0, 1.82, st.SW - st.MX - x0, rows, step=0.83, d=0.38, head=14, body=11.5, enamel=("Trend",))
    st.text(s, st.MX, 1.8 + h + 0.1, w, 0.3, "One of 23: How bills get paid. Mail fell from 81% of bill payments in 2000 to 14% in 2025.",
            size=10.5, color=st.INK3, italic=True)


def my_dashboard(ctx: Ctx) -> None:
    """Slide: the My dashboard tab, and Customise."""
    s = ctx.new()
    st.header(s, "Dashboard · My dashboard", "My dashboard: the numbers each person follows, their way")
    crop = (0, 140, 1440, 1150)
    w = width_for(crop, 5.0)
    st.screenshot(s, "mine.png", crop, st.MX, 1.8, w, objname="Screenshot: My dashboard")
    x0 = st.MX + w + 0.4
    w0 = st.SW - st.MX - x0
    crop2 = (0, 140, 1440, 640)
    h2 = st.screenshot(s, "customise.png", crop2, x0, 1.8, w0, objname="Screenshot: My dashboard while customising")
    st.text(s, x0, 1.8 + h2 + 0.08, w0, 0.3, [[("Customise  ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                              ("add a card, then move, resize, edit or remove any card", {})]], size=11, color=st.INK2)
    rows = [("Headline tiles", "The latest value, its change, and a sparkline."),
            ("Charts", "Any of the Topics graphs."),
            ("Top insights", "The biggest moves in the newest year."),
            ("What changed", "Sentences worked out in code from your tiles.")]
    yy = 1.8 + h2 + 0.5
    for i, (head, body) in enumerate(rows):
        xx = x0 + (i % 2) * (w0 / 2)
        st.text(s, xx, yy + (i // 2) * 0.8, w0 / 2 - 0.1, 0.3, head, size=13.5, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, xx, yy + (i // 2) * 0.8 + 0.3, w0 / 2 - 0.1, 0.45, body, size=11, color=st.INK2, line=1.0)
    st.text(s, x0, 6.5, w0, 0.35, "An As of year picker takes the whole board back in time. Saved to your account only; Reset restores it.",
            size=10.5, color=st.INK3, italic=True, line=1.0)


def what_if(ctx: Ctx) -> None:
    """Slide: the What if tab, as a flow from a question to every series' path."""
    s = ctx.new()
    st.header(s, "Dashboard · What if", "What if: describe a future in plain words, see every series under it")
    crop = (0, 150, 1440, 1060)
    w = width_for(crop, 5.0)
    x = st.SW - st.MX - w
    st.screenshot(s, "whatif.png", crop, x, 1.8, w, objname="Screenshot: the What if tab with a scenario built")
    w0 = x - st.MX - 0.4
    steps = [("Ask", "“What if USPS becomes the main carrier again…?”"),
             ("The AI sets assumptions", "How far six drivers end above or below their own forecasts."),
             ("Move the sliders", "One per driver, from −90% to +200% of its own forecast."),
             ("Every series recalculated", "Code works out each path from how it moved with each driver."),
             ("A story, checked", "The AI explains the result; every number in it is checked.")]
    yy = 1.8
    for i, (head, body) in enumerate(steps):
        st.flow_box(s, st.MX, yy, w0, 0.82, head, body, n=i + 1, title_size=12.5, body_size=10.5, fill=st.NAVY if i == 3 else None)
        if i < 4:
            st.arrow(s, st.MX + w0 / 2, yy + 0.83, st.MX + w0 / 2, yy + 0.97, width=1.5)
        yy += 0.98
    st.text(s, st.MX, 6.68, w0, 0.3, "Analysts and up · CSV or My files · a past pattern, not proof of cause", size=9.5,
            color=st.INK3, italic=True)


# -- analysis and sources ------------------------------------------------------------------------------------------------------

def insights(ctx: Ctx) -> None:
    """Slide: Trends → Insights, which ranks every series."""
    s = ctx.new()
    ins = ctx.d["insights"]
    st.header(s, "Trends · Insights", f"Trends → Insights: all {ins['series']:,} series, ranked like market movers")
    w = 7.7
    x = st.SW - st.MX - w
    st.screenshot(s, "insights.png", (0, 95, 1440, 900), x, 1.8, w, objname="Screenshot: Trends, Insights tab")
    w0 = x - st.MX - 0.4
    st.card(s, st.MX, 1.8, w0, 1.5, dark=True, opacity=0.92)
    st.text(s, st.MX + 0.2, 1.88, w0 - 0.3, 0.6, f"{ins['series']:,}", size=32, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
    st.text(s, st.MX + 0.2, 2.5, w0 - 0.3, 0.75, f"series, every row of every table, scored in about {_secs(ins)} s whenever "
            "new data is published", size=11.5, color=st.WHITE, line=1.03)
    st.text(s, st.MX, 3.5, w0, 0.3, "Rank by", size=10, color=st.BRONZE_INK, font=st.BODY_BOLD, caps=True, spacing=2)
    measures = [("Move", "since the previous figure"), ("Surprise", "how far it landed from its forecast"),
                ("Outlook", "where it's heading"), ("Revision", "how much that outlook changed")]
    yy = 3.82
    for head, body in measures:
        st.text(s, st.MX, yy, 1.25, 0.3, head, size=13, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, st.MX + 1.25, yy + 0.02, w0 - 1.25, 0.5, body, size=11.5, color=st.INK2, line=1.0)
        yy += 0.5
    st.text(s, st.MX, 5.9, w0, 0.9, [[("Flags  ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                      ("Check first · Carried over · Forecast · No change", {})]], size=11, color=st.INK2, line=1.05)
    st.text(s, st.MX, 6.45, w0, 0.4, "For analysts and up, like all of Trends.", size=10.5, color=st.INK3, italic=True)


def trends_tabs(ctx: Ctx) -> None:
    """Slide: Trends' other five tabs as a grid of screenshots, and a card on what Trends is for."""
    s = ctx.new()
    st.header(s, "Trends · five more tabs", "Trends' other tabs: any table, any way an analyst needs it")
    cells = [(tour("trends_all.png"), "All series", "Every series in one sortable list: table, row, change, outlook."),
             (tour("trends_over_time.png"), "Over time", "A table's rows across every report that printed it; switch on a forecast."),
             (tour("trends_values.png"), "Values", "Every value with its report, and a link to the page it was printed on."),
             (tour("trends_category.png"), "Category tracker", "A table's categories ranked by projected change."),
             ("printed.png", "As printed", "Any table exactly as printed: nothing rounded or corrected.")]
    cw = (st.SW - 2 * st.MX - 2 * 0.3) / 3
    crop = (0, 95, 1440, 700)
    for i, (shot, head, body) in enumerate(cells):
        x = st.MX + (i % 3) * (cw + 0.3)
        y = 1.8 + (i // 3) * 2.58
        h = st.screenshot(s, shot, crop, x, y, cw, objname=f"Screenshot: Trends, {head} tab")
        st.text(s, x, y + h + 0.06, cw, 0.3, [[(head, {"font": st.HEAD, "bold": True, "color": st.NAVY, "size": 13.5}),
                                               ("   " + body, {})]], size=10.5, color=st.INK2, line=1.0)
    x = st.MX + 2 * (cw + 0.3)
    y = 1.8 + 2.58
    st.card(s, x, y, cw, 2.42, dark=True, opacity=0.92)
    st.text(s, x + 0.22, y + 0.15, cw - 0.4, 0.3, "Trends", size=10, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=2)
    st.text(s, x + 0.22, y + 0.48, cw - 0.4, 1.85, [
        {"runs": "Follow any table's rows across the years, and see where they're heading if the pattern continues.", "after": 6},
        {"runs": "Every value links to its printed page.", "color": st.ENGRAVED},
    ], size=12, color=st.WHITE, line=1.07)


def library(ctx: Ctx) -> None:
    """Slide: the Report Library and the built-in PDF viewer, with the Library's six tabs."""
    s = ctx.new()
    st.header(s, "Report Library & viewer", "Report Library: every report, and every number's printed page")
    w = (st.SW - 2 * st.MX - 0.35) / 2
    crop = (0, 95, 1440, 780)
    h = st.screenshot(s, "library.png", crop, st.MX, 1.8, w, objname="Screenshot: Report Library, Annual reports tab")
    st.screenshot(s, "viewer.png", (0, 0, 1440, 685), st.MX + w + 0.35, 1.8, w, objname="Screenshot: the viewer, FY2023 report page 82")
    st.text(s, st.MX, 1.8 + h + 0.06, w, 0.3, [[("Report Library  ", {"font": st.HEAD, "bold": True, "color": st.NAVY, "size": 13.5}),
                                                ("the annual reports, and reports people publish", {})]], size=11, color=st.INK2)
    st.text(s, st.MX + w + 0.35, 1.8 + h + 0.06, w, 0.3, [[("Viewer  ", {"font": st.HEAD, "bold": True, "color": st.NAVY, "size": 13.5}),
                                                          ("FY2023 report at page 82; ‹ Back returns you", {})]], size=11, color=st.INK2)
    tabs = [("Annual reports", "The study's reports, to open or download."),
            ("User reports", "Anyone publishes; ★ Unreviewed until read."),
            ("Awaiting review", "Reviewers: reports still to read."),
            ("Removed", "Taken-out reports, kept with the reason."),
            ("Template", "Word and Excel templates; Check a PDF."),
            ("Publish", "From My files or an upload; extract its tables.")]
    tw = (st.SW - 2 * st.MX - 5 * 0.12) / 6
    y = 5.55
    for i, (head, body) in enumerate(tabs):
        x = st.MX + i * (tw + 0.12)
        st.card(s, x, y, tw, 1.12)
        st.text(s, x + 0.12, y + 0.08, tw - 0.2, 0.3, head, size=12, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, x + 0.12, y + 0.42, tw - 0.2, 0.85, body, size=10.5, color=st.INK2, line=1.02)


# -- AI ------------------------------------------------------------------------------------------------------------------------

def ai(ctx: Ctx) -> None:
    """Slide: the Ask AI pop-up and the AI assistant page, and the four rules that make them safe to use."""
    s = ctx.new()
    n_tools = len(ctx.d["code"]["tools"])
    st.header(s, "AI assistant & Ask AI", "AI: an assistant on every page, and its numbers are checked")
    crop = (690, 20, 750, 800)
    w = width_for(crop, 5.05)
    st.screenshot(s, "aio_answer.png", crop, st.MX, 1.8, w, objname="Screenshot: the Ask AI pop-up answering on a Topics page")
    x0 = st.MX + w + 0.4
    w0 = st.SW - st.MX - x0
    h = st.screenshot(s, "assistant.png", (0, 0, 1440, 640), x0, 1.8, w0, objname="Screenshot: the AI assistant page")
    facts = [("Does what an analyst can", f"{n_tools} tools: find tables, chart, forecast, build reports, prepare changes."),
             ("Every number checked", "It must match what the tools returned; Printed in: links open each page."),
             ("You press the button", "Changes come as cards to Save or Submit. It can't approve, publish or roll back."),
             ("Viewers get Explain", "No tools: it explains the graph or page in front of them.")]
    fw = (w0 - 0.2) / 2
    y = 1.8 + h + 0.22
    for i, (head, body) in enumerate(facts):
        x = x0 + (i % 2) * (fw + 0.2)
        yy = y + (i // 2) * 0.86
        st.text(s, x, yy, fw, 0.3, head, size=13, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x, yy + 0.3, fw, 0.52, body, size=11, color=st.INK2, line=1.02)


# -- workspace -----------------------------------------------------------------------------------------------------------------

def reports_files(ctx: Ctx) -> None:
    """Slide: Reports and My files side by side."""
    s = ctx.new()
    st.header(s, "Reports & My files", "Keep and share: PDF reports, and storage that's yours alone")
    w = (st.SW - 2 * st.MX - 0.4) / 2
    cols = [("reports.png", "Reports", ["Build a report", "About"],
             "Pick any Topics graphs and get one printable PDF. A copy goes to My files unless you untick it.",
             [("Include", "five-year forecasts · how each was worked out · the numbers behind each chart · AI write-ups and an "
                          "executive summary (numbers checked)"), ("Chart type", "line · bar · dots · area · step")]),
            ("files.png", "My files", ["Files", "Google Drive (when switched on)", "About"],
             "Private, Drive-style storage, 500 MB each. Nobody else can open your files: that's checked on the server every time.",
             [("Holds", "folders · PDF reports · saved charts (they reopen live) · graph drafts · What if scenarios · spreadsheets"),
              ("Spreadsheets", "open straight into Add data")])]
    for i, (shot, head, tabs, body, rows) in enumerate(cols):
        x = st.MX + i * (w + 0.4)
        h = st.screenshot(s, shot, (0, 95, 1440, 470), x, 1.8, w, objname=f"Screenshot: {head}")
        caption(s, x, 1.8 + h + 0.2, w, head, body, size=12.5, head_size=17)
        yy = 1.8 + h + 1.2
        for label, text in rows:
            st.text(s, x, yy, w, 0.6, [[(label + "  ", {"font": st.BODY_BOLD, "color": st.NAVY}), (text, {})]], size=11.5,
                    color=st.INK2, line=1.05)
            yy += 0.62
        tabs_line(s, x, 6.5, w, tabs)


def make_graph(ctx: Ctx) -> None:
    """Slide: Make a graph, in four steps."""
    s = ctx.new()
    st.header(s, "Make a graph", "Make a graph: paste a table, and every graph that suits it is drawn")
    crop = (0, 95, 1440, 1010)
    w = width_for(crop, 5.0)
    st.screenshot(s, "make_graph.png", crop, st.MX, 1.8, w, objname="Screenshot: Make a graph with a pasted table and the AI's pick")
    x0 = st.MX + w + 0.45
    rows = [("Give it data", "Paste a table, drop a spreadsheet, or pick a published table."),
            ("See every graph that suits it", "The most useful one big, the rest as cards to swap in."),
            ("Let the AI pick", "Say what you want to show; it picks one and writes a title and description."),
            ("Keep it, or propose it", "Save to My files; for a published table, Propose as a Topics graph (a draft request).")]
    tab_rows(s, x0, 1.85, st.SW - st.MX - x0, rows, step=1.08, d=0.42, head=15, body=12)
    st.text(s, x0, 6.3, st.SW - st.MX - x0, 0.55, "Published graphs aren't edited: a wrong number is corrected in Add data, and an unwanted "
            "graph is retired from its own page.", size=10.5, color=st.INK3, italic=True, line=1.02)


# -- data and administration ---------------------------------------------------------------------------------------------------

def data_changes(ctx: Ctx) -> None:
    """Slide: Add data → Requests → Data versions, as three screenshots joined by arrows."""
    s = ctx.new()
    st.header(s, "Data changes", "Changing the data: propose, review, publish a new version")
    gap = 0.55
    w = (st.SW - 2 * st.MX - 2 * gap) / 3
    steps = [(tour("add_data.png"), (0, 0, 1440, 900), "Add data", ["Source", "Data", "Details & matches", "Check & submit"],
              "Upload or paste a table, add a year, or correct cells. It suggests the published table it continues, and runs checks."),
             ("request_review.png", (0, 0, 1440, 900), "Requests", ["To review", "My requests", "All requests"],
              "A reviewer who isn't the author sees a preview and the checks, then approves, or rejects with a reason."),
             ("versions.png", (0, 0, 1440, 900), "Data versions", ["History", "Roll back"],
              "Every version, who made and approved it. Root can make any earlier version live again.")]
    for i, (shot, crop, head, tabs, body) in enumerate(steps):
        x = st.MX + i * (w + gap)
        st.plate(s, x, 1.8, 1.95, 0.34, f"Step {i + 1}", size=9)
        h = st.screenshot(s, shot, crop, x, 2.3, w, objname=f"Screenshot: {head}")
        if i < 2:
            for k in range(2):
                st.chevron(s, x + w + 0.08 + k * 0.17, 2.3 + h / 2 - 0.22, 0.24, 0.44, fill=st.BRASS, opacity=0.55 + 0.45 * k)
        caption(s, x, 2.3 + h + 0.15, w, head, body, size=11.5, head_size=16)
        tabs_line(s, x, 2.3 + h + 1.2, w, tabs, size=10)
    st.card(s, st.MX, 6.2, st.SW - 2 * st.MX, 0.62, dark=True, opacity=0.92)
    st.text(s, st.MX + 0.25, 6.2, st.SW - 2 * st.MX - 0.5, 0.62,
            [[("Nobody edits the live data.  ", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
              ("Approving copies it, applies the change to the copy, and makes that the next version. Every open dashboard is told "
               "within 30 seconds.", {})]], size=12, color=st.WHITE, anchor="m")


def quality(ctx: Ctx) -> None:
    """Slide: Data Quality, with the extraction's issues by kind."""
    s = ctx.new()
    issues = ctx.d["db"]["issues"]
    st.header(s, "Data Quality", "Data Quality: what couldn't be read, and what USPS revised")
    crop = (0, 95, 1440, 900)
    w = 7.4
    h = st.screenshot(s, tour("quality_issues.png"), crop, st.MX, 1.8, w, objname="Screenshot: Data Quality, Issues tab")
    st.text(s, st.MX, 1.8 + h + 0.08, w, 0.3, "Issues: each one names its report, table and page, with Open page.", size=10.5,
            color=st.INK3, italic=True)
    x0 = st.MX + w + 0.45
    w0 = st.SW - st.MX - x0
    st.text(s, x0, 1.8, w0, 0.5, [[(f"{sum(issues.values()):,}", {"font": st.HEAD, "bold": True, "size": 28, "color": st.NAVY}),
                                    ("  issues, logged in the open", {"size": 12, "color": st.INK2})]], anchor="b")
    kinds = [("continuation", "Tables continued, joined"), ("uncaptioned_grid", "Grids with no caption"), ("cell", "Cells not readable"),
             ("caption_without_table", "Caption, no table"), ("no_values", "Table with no values")]
    st.bar_chart(s, x0 - 0.1, 2.35, w0 + 0.1, 2.2, [k[1] for k in kinds], [issues.get(k[0], 0) for k in kinds],
                 colors=[st.NAVY2, st.NAVY2, st.RED, st.LINE_STRONG, st.LINE_STRONG], gap=35, size=10.5, objname="Issues by kind")
    rows = [("Issues", "What the extraction flagged, by report."),
            ("Revisions", "A later report printed a different number for the same year: the newest is shown, and flagged."),
            ("Issue types", "What each kind means.")]
    tab_rows(s, x0, 4.66, w0, rows, step=0.82, d=0.32, head=13, body=10.5)


def admin(ctx: Ctx) -> None:
    """Slide: Users and the Activity log, with their tabs."""
    s = ctx.new()
    st.header(s, "Administration", "Administration: who can sign in, and a record of everything they did")
    w = (st.SW - 2 * st.MX - 0.4) / 2
    cols = [("users.png", (0, 95, 1440, 600), "Users", ["Accounts", "Add account", "Change account", "Locked", "GraveYard", "About roles"],
             "Add accounts, set roles, reset passwords; only root manages administrators. Locked shows accounts the AI safeguard "
             "locked, with the evidence; GraveYard holds a deleted account's files."),
            ("activity.png", (0, 95, 1440, 600), "Activity log", ["Events", "Signed in now", "Log integrity & export"],
             f"Every sign-in, page visit, button and AI request: which control, never what was typed ({ctx.d['audit']['events']:,} "
             "events so far). One click checks the log hasn't been edited.")]
    for i, (shot, crop, head, tabs, body) in enumerate(cols):
        x = st.MX + i * (w + 0.4)
        h = st.screenshot(s, shot, crop, x, 1.8, w, objname=f"Screenshot: {head}")
        caption(s, x, 1.8 + h + 0.18, w, head, body, size=12, head_size=17)
        tabs_line(s, x, 1.8 + h + 1.42, w, tabs)
    st.card(s, st.MX, 6.25, st.SW - 2 * st.MX, 0.58, dark=True, opacity=0.92)
    st.text(s, st.MX + 0.25, 6.25, st.SW - 2 * st.MX - 0.5, 0.58,
            [[("Everyone  ", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
              ("has My account (profile, password), and a public privacy notice says what's kept, why, and for how long.", {})]],
            size=12, color=st.WHITE, anchor="m")


# -- close ---------------------------------------------------------------------------------------------------------------------

def summary(ctx: Ctx) -> None:
    """Slide: every sidebar page as a wall of post-office boxes, by group."""
    s = ctx.new()
    st.header(s, "Summary", f"{len(SIDEBAR)} pages, one rule: every number can be traced to its printed page")
    groups = [("Explore", [("Dashboard", "Outlook, Topics, My dashboard, What if"), ("Trends", "Every series scored, over time, as printed"),
                           ("Report Library", "Every report, opened at the page")]),
              ("AI", [("AI assistant", "Ask, chart, forecast, prepare changes; Ask AI on every page")]),
              ("Workspace", [("My files", "Your private storage"), ("Reports", "PDF reports from any graphs"),
                             ("Data Quality", "Issues and revisions, in the open")]),
              ("Data changes", [("Requests", "A second person reviews"), ("Make a graph", "Paste a table, get its graphs"),
                                ("Add data", "New tables, years, corrections"), ("Data versions", "Every version kept; roll back")]),
              ("Administration", [("Users", "Accounts, roles, locks"), ("Activity log", "Everything, tamper-evident")])]
    cw = (st.SW - 2 * st.MX - 4 * 0.15) / 5
    for i, (group, pages) in enumerate(groups):
        x = st.MX + i * (cw + 0.15)
        st.plate(s, x, 1.8, cw, 0.34, group, size=9)
        for j, (page, about) in enumerate(pages):
            y = 2.3 + j * 1.0
            st.card(s, x, y, cw, 0.88)
            st.text(s, x + 0.14, y + 0.08, cw - 0.25, 0.3, page, size=13.5, color=st.NAVY, font=st.HEAD, bold=True)
            st.text(s, x + 0.14, y + 0.4, cw - 0.25, 0.45, about, size=10.5, color=st.INK2, line=1.0)
    st.card(s, st.MX, 6.32, st.SW - 2 * st.MX, 0.52, dark=True, opacity=0.92)
    st.text(s, st.MX + 0.25, 6.32, st.SW - 2 * st.MX - 0.5, 0.52,
            [[("Plus  ", {"font": st.BODY_BOLD, "color": st.ENGRAVED}),
              (f"a page for each of the {ctx.d['topics']['graphs']} Topics graphs  ·  the PDF viewer  ·  My account  ·  "
               f"{sum(TABS.values())} tabs in all", {})]], size=12, color=st.WHITE, anchor="m")


def close(ctx: Ctx) -> None:
    """The closing slide: questions, the dashboard's numbers, and the credits."""
    s = ctx.new("dark", footer=False)
    d = ctx.d
    st.picture(s, assets.emblem(), (st.SW - 1.3) / 2, 0.9, 1.3, 1.3, objname="Seal")
    st.text(s, 0.5, 2.45, st.SW - 1.0, 1.1, "Questions?", size=60, color=st.WHITE, font=st.HEAD, align="c", anchor="m", objname="Title")
    st.rule(s, (st.SW - 2.2) / 2, 3.7, 2.2, color=st.BRASS, width=1.25)
    st.text(s, 0.5, 3.9, st.SW - 1.0, 0.6, "Happy to show any page live", size=22, color=st.ENGRAVED, font=st.HEAD, italic=True,
            align="c")
    facts = [(f"{len(SIDEBAR)}", "pages"), (f"{sum(TABS.values())}", "tabs"), (f"{d['topics']['graphs']}", "Topics graphs"),
             (f"{d['insights']['series']:,}", "series scored"), (f"{d['db']['cells']:,}", "printed numbers"),
             (f"{len(d['code']['tools'])}", "AI tools")]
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
    Service's Household Diary Study. In the next twelve minutes I'll walk through it page by page: what each page shows, and what you
    can do there.
    """


def _n_what(d: dict) -> str:
    db = d["db"]
    return f"""
    Since 1987 the Postal Service has asked American households how they use the mail: the Household Diary Study. The answers were
    only ever published as PDF reports: {len(db['reports'])} of them, {db['pages']:,} pages, in the set we have. We read every table out
    of those PDFs, {db['cells']:,} printed numbers from {db['year_lo']} to {db['year_hi']}, and put them in one web dashboard.

    On the right are the five things it lets you do, and they're the order of this talk: explore where mail is heading; check any
    number against the page it was printed on; ask questions in plain words; keep and share what you make; and change the data safely,
    through a review.
    """


def _n_map(d: dict) -> str:
    return f"""
    Here's how it's organised. The sidebar, shown on the left with its names opened, has five groups: Explore, AI, Workspace, Data
    changes and Administration: {len(SIDEBAR)} pages, with {sum(TABS.values())} tabs between them. Two more kinds of page are reached
    from others, shown dashed: a page for each Topics graph, and the PDF viewer.

    What you see depends on your role, along the bottom. Viewers get the explore pages. Analysts add Trends, What if, the AI assistant
    and proposing changes. Reviewers approve other people's changes. Administrators manage accounts. Root can do everything, including
    rolling the data back. The server checks the role on every page and every button, so hiding a link isn't the only protection.
    """


def _n_every_page(d: dict) -> str:
    return """
    Every page is built the same way, so once you know one you know them all. This one is a Topics graph's page.

    One: the sidebar. Two: the top bar says which data version is live, with Refresh data and your account menu. Three: a header with
    one sentence on what the page is for. Four: the tab bar. The first tab is always the working view, and the last, About, explains the
    page step by step. Five: under every chart, its source: the report, the table and the page, and Open at page 31 opens it. Six: the
    Ask AI button, on every page. And seven: wherever older numbers were converted into the newer report layout, a plain warning says
    so.
    """


def _n_outlook(d: dict) -> str:
    cnt = d["insights"]["counts"]
    return f"""
    The home page is the Dashboard, and it opens on Outlook: where every series in every report is heading over the next ten years if
    its pattern continues.

    At the top, What we expect: a short summary the AI wrote from the projections, and every number in it was checked against them
    before it was shown. Below, the series coming up and in decline the most, each with its likely range and a label for how sure the
    forecast is.

    Of {sum(cnt.values()):,} series, {cnt['rising']:,} are coming up, {cnt['declining']:,} are in decline, {cnt['steady']:,} are steady
    and folded away, and {cnt['uncertain']:,} are too uncertain to call, because a projection that could go either way shouldn't be
    shown as a trend.
    """


def _n_topics(d: dict) -> str:
    t = d["topics"]
    return f"""
    The Topics tab is the quick read: {t['graphs']} curated graphs in {len(t['per_topic'])} topics, from mail volume to bills, packages
    and households online. Each card says what the graph measures, its latest value, and how much it has changed since its first year.

    What makes them special is that each one follows a single measure through every edition of the report, joined across renamings,
    like Standard Mail becoming Marketing Mail, and across the FY2024 redesign. Explore this graph opens its own page.
    """


def _n_topic_page(d: dict) -> str:
    return """
    This is one graph's page: how bills get paid. In 2000, 81 percent of bill payments went by mail; by 2025 it was 14 percent.

    Its six tabs. Trend: pick lines, switch the chart type, add a five-year forecast, or save the chart. Numbers and sources: every value,
    with the page it came from. Printed and converted: older numbers as printed, and as carried into the newer layout. Forecast working:
    which formula was chosen and how accurate it was. Write-up and PDF: an AI draft whose numbers are checked, and export as PDF. And
    About this graph: what it measures and its caveats.
    """


def _n_mine(d: dict) -> str:
    return """
    My dashboard is the board each person builds for themselves. Headline tiles with the latest value, its change and a sparkline;
    charts of any Topics graph; the top insights; and What changed: plain sentences worked out in code from your tiles. An As of year
    picker takes the whole board back in time.

    Customise, on the right, adds a card and lets you move, resize, edit or remove any card. The layout is saved to your own account, and
    Reset brings back the default.
    """


def _n_whatif(d: dict) -> str:
    return """
    What if lets an analyst describe a future in plain words. Here: what if USPS becomes the main carrier again and people use the
    internet less?

    The AI turns that into assumptions about six drivers, shown as sliders: how far each one ends above or below its own forecast. Code
    then recalculates every series' ten-year path from how it has moved with those drivers in the past, here 884 series, and shows what
    goes up and down the most. The AI writes the story at the top, and every number in it is checked.

    You can move any slider, download the result, or keep it in My files. And the page says plainly that this is a pattern from the
    past, not proof of cause and effect.
    """


def _n_insights(d: dict) -> str:
    ins = d["insights"]
    return f"""
    Trends is the analyst's page. Its first tab, Insights, scores every series in every table, {ins['series']:,} of them, and ranks
    them like a stock market's movers.

    You can rank by the move since the previous figure, the surprise against its forecast, the outlook, or how much that outlook was
    revised since the last data version. Flags say when to check the printed page first, or when a number was carried over from an
    older table. The scan runs in the background, about {_secs(ins)} seconds, each time new data is published.
    """


def _n_trends_tabs(d: dict) -> str:
    return """
    Trends' other tabs. All series: everything in one sortable list. Over time: pick any table and follow its rows across every report
    that printed it, with a forecast switch. Values: every value, with its report and a link to its page. Category tracker: a table's
    categories ranked by projected change. And As printed: any table exactly as it was printed, with nothing rounded or corrected.
    """


def _n_library(d: dict) -> str:
    return """
    The Report Library holds the study's annual report PDFs, and reports people publish themselves, marked unreviewed until a reviewer
    reads them.

    Every source link in the dashboard opens here, in the built-in viewer at the right page. On the right is the FY2023 report at page
    82: Table A8-6, the bills-by-method table. Back returns you to where you were.

    The Template tab gives Word and Excel templates for future reports, and Check a PDF does a dry run of the extraction, so problems are
    explained before anything is submitted. Publish brings a report in, and its tables can be extracted as a change request.
    """


def _n_ai(d: dict) -> str:
    return f"""
    AI runs through the whole dashboard. The Ask AI pop-up, on the left, knows which page, tab and table you have open. Here it was
    asked how the share of bills paid by mail has changed since 2010: 47 to 14 percent, a fall of 33 points. Under the answer, Printed
    in links open each number's page.

    The AI assistant page, on the right, is the same chat full size. It can do what an analyst can, with {len(d['code']['tools'])}
    tools: find tables, chart, forecast, build reports, and prepare data changes.

    Two rules. Every number it gives must match what its tools returned. And it never changes anything itself: it prepares a card, and
    you press Save or Submit. It can't approve, publish or roll back. Viewers get Explain, which has no tools at all.
    """


def _n_reports_files(d: dict) -> str:
    return """
    Two pages for keeping and sharing work. Reports builds one printable PDF from any Topics graphs: the charts, five-year forecasts, the
    numbers behind each chart, and optionally AI write-ups with an executive summary.

    A copy goes into My files: each person's private, Drive-style storage for reports, saved charts, graph drafts, What if scenarios and
    spreadsheets. Nobody else can open them, and that's checked on the server every time.
    """


def _n_make_graph(d: dict) -> str:
    return """
    Make a graph is the quickest way to a chart. Paste a table, drop a spreadsheet, or pick a published table, and it draws every graph
    that suits the data, the most useful one big. Say what you want to show, and Let the AI pick chooses one and writes its title and
    description. Keep it in My files, or, for a published table, propose it as a new Topics graph.
    """


def _n_changes(d: dict) -> str:
    return """
    Nobody edits the live data directly; it works like a code repository.

    Step one, Add data: upload or paste a table, add a new year, or correct cells. It suggests which published table the data continues,
    and runs checks. Step two, Requests: a reviewer who isn't the author sees a preview with the checks, and approves or rejects it.
    Step three: approving copies the data, applies the change to the copy, and makes that the next data version. Every open dashboard is
    told within 30 seconds, every version is kept, and root can roll back.
    """


def _n_quality(d: dict) -> str:
    issues = d["db"]["issues"]
    return f"""
    Data Quality shows what the extraction couldn't do, in the open: {sum(issues.values()):,} issues. Most are tables that continued
    across pages and were joined, {issues.get('continuation', 0)}, or grids printed without a caption; only {issues.get('cell', 0)}
    cells couldn't be read. Each issue links to its page.

    The Revisions tab lists where a later report printed a different number for the same year: the newest is shown, and the change is
    flagged.
    """


def _n_admin(d: dict) -> str:
    return """
    Last, administration. On Users, administrators add accounts, set roles and reset passwords; only root manages administrators. Locked
    shows any account the AI safeguard locked, with the evidence, and the GraveYard holds a deleted account's files until they're
    reviewed.

    The Activity log records every sign-in, page visit, button and AI request: which control, never what was typed. One click checks
    that the log hasn't been edited. And everyone has My account, plus a public privacy notice saying what's kept and for how long.
    """


def _n_summary(d: dict) -> str:
    return f"""
    So that's the tour: {len(SIDEBAR)} pages in five groups, plus a page for every Topics graph and the PDF viewer. Different jobs, one
    rule: every number you see can be traced back to the page it was printed on.
    """


def _n_close(d: dict) -> str:
    return """
    Thank you, and thanks to Jay Lee, our mentor, and the Challenge X program. I'm happy to take questions, or to show any page live.
    """


# -- the running order ---------------------------------------------------------------------------------------------------------

# (section to start, slide, seconds, notes)
ORDER = [
    ("Opening", title, 20, _n_title),
    (None, what_it_is, 45, _n_what),
    (None, finding_your_way, 45, _n_map),
    (None, every_page, 50, _n_every_page),
    ("The home page", outlook, 45, _n_outlook),
    (None, topics, 35, _n_topics),
    (None, topic_page, 40, _n_topic_page),
    (None, my_dashboard, 35, _n_mine),
    (None, what_if, 50, _n_whatif),
    ("Analysis & sources", insights, 35, _n_insights),
    (None, trends_tabs, 35, _n_trends_tabs),
    (None, library, 40, _n_library),
    ("AI", ai, 55, _n_ai),
    ("Workspace", reports_files, 30, _n_reports_files),
    (None, make_graph, 30, _n_make_graph),
    ("Data & administration", data_changes, 40, _n_changes),
    (None, quality, 30, _n_quality),
    (None, admin, 35, _n_admin),
    ("Close", summary, 20, _n_summary),
    (None, close, 10, _n_close),
]


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def _reflow(text: str) -> str:
    """Notes as flowing paragraphs (the source wraps them; presenter view should not), separated by blank lines."""
    paras = [" ".join(line.strip() for line in block.splitlines() if line.strip()) for block in text.strip().split("\n\n")]
    return "\n\n".join(p for p in paras if p)


def build(out: Path = OUT, refresh: bool = False) -> Path:
    """Build the deck and save it; every slide's notes are headed by its time and the running total."""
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
    prs.core_properties.title = "ChallengeX Analytics: a tour of the dashboard (15 minutes)"
    prs.core_properties.author = "Code Indigo"
    prs.core_properties.subject = "The USPS Household Diary Study dashboard, page by page: what each page shows and what it can do"
    prs.save(out)
    print(f"Wrote {out} ({ctx.n} slides, about {_clock(elapsed)} of talking)")
    return out


if __name__ == "__main__":
    build(refresh="--refresh" in sys.argv)
