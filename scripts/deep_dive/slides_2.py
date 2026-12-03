"""Part IV (the PDF pipeline) and Part V (what the dashboard explains)."""
from __future__ import annotations

from pptx.enum.dml import MSO_LINE_DASH_STYLE

from . import style as st
from .deck import Ctx, divider

DASH = MSO_LINE_DASH_STYLE.DASH


# -- Part IV ---------------------------------------------------------------------------------------------------------------

def part4(ctx: Ctx) -> None:
    """Part IV's divider: The PDF pipeline."""
    divider(ctx, "IV", "The PDF pipeline", "How 6,126 pages of printed tables became one clean, checked, queryable dataset, "
            "and how new reports still come in.", ["The seven steps", "The hard cases", "One row per printed cell",
                                                   "Proving it's right", "Merging and linking", "The pipeline today"], """
    Part four is the engineering heart of the project: the PDF pipeline. I'll walk through the seven steps, the hard cases that took
    the most work, the data model, how we proved the numbers are right, the clean-up afterwards, and how new reports still come in.
    """)


def pipeline(ctx: Ctx) -> None:
    """Slide: the seven steps of the PDF pipeline, as a flow chart."""
    s = ctx.new()
    db = ctx.d["db"]
    st.header(s, "IV · The PDF pipeline", f"From a PDF page to {db['cells']:,} checked cells in seven steps")
    steps = [("Pre-scan", "pypdfium2 finds every table caption and spots sideways pages from /Rotate"),
             ("Find the grids", "pdfplumber traces the ruled lines; rules a hair apart (0.00001 pt) are snapped together"),
             ("Match captions", "Each grid takes the caption above it, within its own column (two-column pages)"),
             ("Clean the grid", "Shading slivers and merged cells folded back; indents kept; continued tables joined"),
             ("Normalize", "Multi-level headers flattened; year columns become a data year; section rows a row group"),
             ("Parse values", "'1,277' → 1277, '11%' → 11 %, 'N/A' → empty; the raw text is always kept"),
             ("Load", "Atomic replace into DuckDB, CSV copies for spot checks, every problem logged as an issue")]
    w, h = 2.45, 1.95
    xs = [2.15, 4.85, 7.55, 10.25]
    # the input
    pdf = st.box(s, st.MX, 2.15, 1.25, 1.65, fill=st.WHITE, line=st.LINE_STRONG, radius=0.03)
    st.shadow(pdf, blur=8, dist=3, opacity=0.2)
    for k in range(6):
        st.rule(s, st.MX + 0.15, 2.55 + k * 0.18, 0.95 if k % 3 else 0.6, color=st.LINE_STRONG, width=1.2)
    st.text(s, st.MX, 2.17, 1.25, 0.32, "PDF", size=12, color=st.RED, font=st.BODY_BOLD, align="c")
    st.text(s, st.MX - 0.1, 3.85, 1.45, 0.5, f"{len(db['reports'])} reports\n{db['pages']:,} pages", size=10.5, color=st.INK2, align="c")
    st.arrow(s, st.MX + 1.27, 2.97, xs[0] - 0.05, 2.97, width=2)
    for i, (head, body) in enumerate(steps):
        row, col = (0, i) if i < 4 else (1, 6 - i + 1)
        x, y = xs[col], 2.05 + row * 2.4
        st.flow_box(s, x, y, w, h, head, body, n=i + 1, title_size=14, body_size=11.5, fill=st.NAVY if i == 6 else None)
        if i < 3:
            st.arrow(s, x + w + 0.03, y + h / 2, xs[col + 1] - 0.03, y + h / 2, width=2)
        elif i == 3:
            st.arrow(s, x + w / 2, y + h + 0.03, x + w / 2, y + 2.4 - 0.03, width=2)
        else:
            if col > 0:
                st.arrow(s, x - 0.03, y + h / 2, xs[col - 1] + w + 0.03, y + h / 2, width=2)
    # the output
    st.flow_box(s, st.MX, 4.45, 1.3 + 0.05, h, "DuckDB", None, fill=st.VERDIGRIS, line=st.VERDIGRIS, title_size=14, align="c")
    st.text(s, st.MX + 0.08, 4.85, 1.2, 1.5, "hds_tables\nhds_values\nhds_issues", size=10.5, color=st.WHITE, align="c", line=1.2)
    st.arrow(s, xs[0] - 0.03, 4.45 + h / 2, st.MX + 1.38, 4.45 + h / 2, width=2)
    st.notes(s, f"""
    Here's the pipeline, in seven steps, following the arrows.

    One: a pre-scan with pypdfium2 reads every page's text layer to find table captions, and checks each page's rotation, because
    landscape tables are often printed on sideways pages. Two: pdfplumber traces the ruled lines that draw each table. Some editions
    draw lines that miss each other by a hundred-thousandth of a point, so we snap them together or the cells never close. Three:
    each grid is matched to its caption, but only a caption within the grid's own horizontal span, which handles the 2000s editions
    that print two tables side by side. Four: clean-up. Shaded rows leave zero-width sliver columns, merged cells and indents need
    to be understood, and tables that continue onto the next page are joined.

    Five: normalize. Multi-level headers are flattened, any column that's a year becomes the data year, and section rows become a
    row group. Six: parse values. "1,277" becomes 1277, "11%" becomes 11 with a percent unit, and N/A becomes empty. The original
    text is always kept beside the number. Seven: load into DuckDB in one atomic step, with CSV copies for spot checks and every
    problem logged rather than guessed.

    The result: {db['tables']:,} tables and {db['cells']:,} cells.
    """)


def _page(s, x, y, w, h):
    pg = st.box(s, x, y, w, h, fill=st.WHITE, line=st.LINE_STRONG, line_w=0.75, radius=0.02)
    return pg


def _grid(s, x, y, w, h, rows=3, cols=3, colour=st.NAVY2, width=0.9):
    st.box(s, x, y, w, h, fill=None, line=colour, line_w=width, radius=0)
    for r in range(1, rows):
        st.rule(s, x, y + h * r / rows, w, color=colour, width=width)
    for c in range(1, cols):
        st.box(s, x + w * c / cols, y, 0.001, h, fill=None, line=colour, line_w=width, radius=0)


def hardcases(ctx: Ctx) -> None:
    """Slide: The hard part was the pages that break the rules."""
    s = ctx.new()
    st.header(s, "IV · The PDF pipeline", "The hard part was the pages that break the rules")
    cases = [("Sideways pages", "Landscape tables printed on rotated pages: read the page's /Rotate and turn the grid back."),
             ("Lines that don't meet", "Some editions draw table rules 0.00001 pt apart: snapped together so every cell closes."),
             ("Two tables on a page", "2000s editions print tables side by side: a caption only claims the grid beneath it."),
             ("Shading slivers", "Shaded rows leave zero-width 'columns' behind: merged back into their neighbours."),
             ("Tables that continue", f"Split across pages: joined to the captioned part ({ctx.d['db']['issues'].get('continuation', 0)} "
                                      "continuations logged)."),
             ("Years in the title", "'Total Mail Volume: FY 2021, 2022, and 2023': a normalised title follows one table for 20+ years.")]
    w, h = 3.95, 2.3
    for i, (head, body) in enumerate(cases):
        x, y = st.MX + (i % 3) * (w + 0.14), 1.85 + (i // 3) * (h + 0.25)
        st.card(s, x, y, w, h)
        ix, iy = x + 0.18, y + 0.25  # icon area 1.15 x 1.15
        if i == 0:
            pg = _page(s, ix + 0.05, iy + 0.12, 1.05, 0.8)
            for k in range(4):
                st.box(s, ix + 0.2 + k * 0.2, iy + 0.22, 0.04, 0.6, fill=st.INK3, radius=0)
            st.text(s, ix + 0.65, iy - 0.2, 0.6, 0.5, "↻", size=26, color=st.BRASS, font="Segoe UI Symbol", align="c")
        elif i == 1:
            st.rule(s, ix, iy + 0.3, 1.1, color=st.NAVY2, width=1.5)
            st.rule(s, ix, iy + 0.75, 0.5, color=st.NAVY2, width=1.5)
            st.rule(s, ix + 0.6, iy + 0.75, 0.5, color=st.NAVY2, width=1.5)
            st.box(s, ix + 0.55, iy + 0.1, 0.001, 0.95, fill=None, line=st.NAVY2, line_w=1.5, radius=0)
            st.circle(s, ix + 0.35, iy + 0.55, 0.42, fill=None, line=st.RED, line_w=1.75)
        elif i == 2:
            _page(s, ix, iy, 1.15, 0.95)
            for k in range(2):
                st.box(s, ix + 0.08 + k * 0.53, iy + 0.1, 0.46, 0.08, fill=st.BRASS, radius=0)
                _grid(s, ix + 0.08 + k * 0.53, iy + 0.25, 0.46, 0.6, rows=4, cols=2, width=0.6)
        elif i == 3:
            _grid(s, ix, iy + 0.1, 1.1, 0.85, rows=4, cols=3)
            st.box(s, ix, iy + 0.1 + 0.85 / 4, 1.1, 0.85 / 4, fill=st.ENGRAVED, opacity=0.8, radius=0)
            st.box(s, ix + 0.72, iy + 0.05, 0.05, 0.95, fill=st.RED, opacity=0.7, radius=0)
        elif i == 4:
            _page(s, ix, iy + 0.05, 0.5, 0.75)
            _grid(s, ix + 0.06, iy + 0.3, 0.38, 0.45, rows=3, cols=2, width=0.6)
            _page(s, ix + 0.65, iy + 0.25, 0.5, 0.75)
            _grid(s, ix + 0.71, iy + 0.32, 0.38, 0.4, rows=3, cols=2, width=0.6)
            st.arrow(s, ix + 0.45, iy + 0.92, ix + 0.75, iy + 1.12, width=1.5, color=st.BRASS)
        else:
            st.box(s, ix, iy + 0.1, 1.15, 0.3, fill=st.WHITE, line=st.LINE_STRONG, radius=0.03)
            st.text(s, ix, iy + 0.1, 1.15, 0.3, "FY 2021, 22, 23", size=8, color=st.INK2, align="c", anchor="m")
            st.arrow(s, ix + 0.57, iy + 0.42, ix + 0.57, iy + 0.62, width=1.5)
            st.box(s, ix, iy + 0.65, 1.15, 0.3, fill=st.NAVY, radius=0.05)
            st.text(s, ix, iy + 0.65, 1.15, 0.3, "total mail volume", size=8, color=st.WHITE, align="c", anchor="m")
        st.text(s, x + 1.5, y + 0.22, w - 1.65, 0.6, head, size=16, color=st.NAVY, font=st.HEAD, bold=True, line=1.0)
        st.text(s, x + 1.5, y + 0.8, w - 1.65, 1.45, body, size=12.5, color=st.INK2, line=1.08)
    st.notes(s, """
    Most pages behave. The work was in the ones that don't, and these six cost the most time.

    Sideways pages: landscape tables printed on rotated pages. The text comes out sideways unless you read the page's rotation flag
    and turn the grid back. Lines that don't meet: some editions draw table rules that miss each other by a hundred-thousandth of a
    point. Invisible to the eye, but the cells never close, so the table falls apart. We snap them together.

    Two tables on a page: the 2000s editions print two tables side by side under two captions. A naive approach gives both grids the
    nearest caption, so a caption may only claim a grid beneath it, within its own column. Shading slivers: shaded rows are drawn as
    rectangles whose edges create zero-width "columns". Those are merged back.

    Tables that continue across pages get joined to the part with the caption, and every one is logged. And titles that contain years,
    like "Total Mail Volume: FY 2021, 2022 and 2023", change every edition, so we normalise titles into a key that follows one table
    across twenty years.
    """)


def schema(ctx: Ctx) -> None:
    """Slide: Each printed cell becomes one row: year, labels, raw text."""
    s = ctx.new()
    st.header(s, "IV · The data model", "Each printed cell becomes one row: year, labels, raw text")
    st.text(s, st.MX, 1.68, 6.4, 0.3, "As printed: FY2023 report, Table A8-6, page 82 (Trends → As printed)", size=11, color=st.INK3,
            italic=True)
    st.screenshot(s, "printed.png", (90, 290, 1270, 860), st.MX, 2.0, 6.4)
    st.arrow(s, 7.15, 3.55, 7.65, 3.55, width=2.5)
    sample = ctx.d["checks"]["sample"]
    rows = [["Report", "Table", "Row", "Year", "Raw text", "Value", "Unit"]]
    for r in sample:
        rows.append([r["report_id"], r["table_number"], r["row_label"].replace("Internet using ", ""), str(r["period_year"]),
                     r["raw_text"], f"{r['value']:g}", r["unit"] or ""])
    st.text(s, 7.85, 1.68, 4.9, 0.3, "hds_values: one row per cell (4 of 332,000)", size=11, color=st.INK3, italic=True)
    st.table(s, 7.85, 2.0, 4.88, 1.9, rows, col_w=(0.78, 0.6, 1.05, 0.55, 0.75, 0.6, 0.55), size=10.5, row_h=0.36,
             objname="hds_values sample")
    ideas = [("Data year ≠ report year", "The FY2023 report prints 2010–2023: each value carries the year it describes."),
             ("Every edition kept", "A restated year has one row per edition; pages show the newest and flag the change."),
             ("Raw text beside the number", "'47%' is stored as printed, next to 47 and its unit, so anyone can check."),
             ("Nothing overwritten", "Corrections are change requests; the extracted data is never edited in place.")]
    y = 4.15
    for head, body in ideas:
        st.circle(s, 7.88, y + 0.08, 0.16, fill=st.BRASS)
        st.text(s, 8.15, y, 4.6, 0.3, head, size=12.5, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 8.15, y + 0.29, 4.6, 0.36, body, size=10.5, color=st.INK2, line=1.0)
        y += 0.68
    st.notes(s, """
    This is the data model, and it's deliberately simple. On the left is a real table as the dashboard shows it, exactly as printed:
    the FY2023 report's Table A8-6, shares of bills paid by method, page 82.

    On the right are rows from the hds_values table. Every printed cell becomes one row: which report, which table, which row and
    column, the year the value describes, the raw text exactly as printed, the parsed number and its unit. So "47%" for Mail in 2010
    is stored as the text "47%", the value 47, and the unit percent.

    Four ideas make this work. The data year is not the report year: a 2023 report prints 2010 to 2023. Every edition is kept, so a
    restated value exists once per edition and the pages show the newest with a flag. The raw text stays beside every number, so
    anyone can check the parsing. And nothing is ever overwritten: corrections go through review as change requests.
    """)


def accuracy(ctx: Ctx) -> None:
    """Slide: cross-edition agreement, the issues log, and what was held back."""
    s = ctx.new()
    c, db = ctx.d["checks"], ctx.d["db"]
    st.header(s, "IV · Proving it", f"Checked against itself: {c['agree_pct']}% of cells printed twice agree")
    st.card(s, st.MX, 1.8, 4.0, 5.0)
    st.doughnut(s, st.MX + 0.55, 2.0, 2.9, [c["agree"], c["pairs"] - c["agree"]], [st.NAVY, st.BRASS_LIGHT], hole=70,
                cats=["Agree", "Differ"], objname="Agreement doughnut")
    st.text(s, st.MX + 0.55, 2.95, 2.9, 0.6, f"{c['agree_pct']}%", size=30, color=st.NAVY, font=st.HEAD, bold=True, align="c", anchor="m")
    st.text(s, st.MX + 0.55, 3.5, 2.9, 0.3, "agree", size=11, color=st.INK3, align="c")
    st.text(s, st.MX + 0.2, 5.0, 3.6, 1.7, [
        {"runs": [(f"{c['agree']:,}", {"font": st.BODY_BOLD, "color": st.NAVY}), (f" of {c['pairs']:,} pairs of the same cell printed in "
                   "two editions match exactly.", {})], "after": 5},
        {"runs": "Spot checks of the rest found USPS restatements, such as FY2018 revising a 2001 share from 32% to 34%.",
         "color": st.INK3, "italic": True},
    ], size=11.5, color=st.INK2, line=1.05)
    labels = {"continuation": "Continued tables (joined)", "uncaptioned_grid": "Grids without a caption", "cell": "Cells that couldn't be read",
              "caption_without_table": "Caption, no table found", "no_values": "Tables with no values"}
    issues = db["issues"]
    total = sum(issues.values())
    st.card(s, 4.8, 1.8, 4.3, 5.0)
    st.text(s, 5.0, 1.92, 3.9, 0.35, f"{total:,} issues, logged in the open", size=14, color=st.NAVY, font=st.BODY_BOLD)
    st.text(s, 5.0, 2.27, 3.9, 0.5, "Shown on the Data Quality page: nothing is guessed silently", size=10.5, color=st.INK2)
    st.bar_chart(s, 4.85, 2.75, 4.2, 3.95, [labels.get(k, k) for k in issues], list(issues.values()),
                 colors=[st.NAVY2, st.NAVY2, st.RED, st.BRASS, st.BRASS], gap=45, size=10.5, objname="Issues by kind")
    st.card(s, 9.3, 1.8, 3.43, 5.0, dark=True, opacity=0.92)
    st.text(s, 9.5, 1.95, 3.1, 0.35, "Held back on purpose", size=11, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=1.5)
    st.text(s, 9.5, 2.4, 3.05, 4.3, [
        {"runs": "FY2000 and FY2001: scanned images with no text layer. Reading them needs OCR, so they wait.", "bullet": True, "after": 8},
        {"runs": "FY2004 and FY2011: not in the set of reports we have.", "bullet": True, "after": 8},
        {"runs": "Charts printed as pictures (most of FY2021) are left out rather than estimated.", "bullet": True, "after": 8},
        {"runs": "Rule: a value we can't read is logged as an issue, never filled in.", "bullet": True},
    ], size=12, color=st.WHITE, line=1.07)
    st.notes(s, f"""
    How do we know the numbers are right, with no answer key? We check the data against itself. Many cells are printed in more than
    one edition: the 2010 value appears in the 2011, 2012 and 2013 reports. If extraction were sloppy, those copies would disagree.

    Of {c['pairs']:,} pairs of the same cell printed in two editions, {c['agree']:,}, which is {c['agree_pct']} percent, match
    exactly. When we spot-checked the rest, they were genuine USPS restatements, like FY2018 revising a 2001 share from 32 to 34 percent.
    That's also why we never de-duplicate across reports.

    In the middle: {total:,} issues, all logged and visible on the Data Quality page. Most are informational, such as tables continued
    across pages that we joined. Only {issues.get('cell', 0)} are cells we genuinely couldn't read.

    And on the right, what we held back on purpose: the two oldest reports are scanned images and need OCR, two years aren't in our
    set, and charts printed as pictures are left out. The rule throughout: log it, don't guess it.
    """)


def linking(ctx: Ctx) -> None:
    """Slide: Split tables merged; redesigned tables linked to history."""
    s = ctx.new()
    c = ctx.d["checks"]
    conv = c["conversions"]
    st.header(s, "IV · Clean-up & linking", "Split tables merged; redesigned tables linked to history")
    # left: the merge
    st.card(s, st.MX, 1.8, 5.6, 5.0)
    st.plate(s, st.MX + 0.2, 1.97, 2.6, 0.32, "Version 2 · Nov 24", size=9)
    for k, (dx, w) in enumerate(((0.0, 0.55), (0.62, 0.55))):
        _grid(s, st.MX + 0.35 + dx, 2.6, w, 1.1, rows=5, cols=2, colour=st.NAVY2)
        st.text(s, st.MX + 0.35 + dx, 3.75, w, 0.25, f"part {k + 1}", size=9, color=st.INK3, align="c")
    st.arrow(s, st.MX + 1.65, 3.15, st.MX + 2.25, 3.15, width=2.25)
    _grid(s, st.MX + 2.4, 2.6, 1.15, 1.1, rows=5, cols=4, colour=st.NAVY)
    st.text(s, st.MX + 2.4, 3.75, 1.15, 0.25, "one table", size=9, color=st.INK3, align="c")
    st.text(s, st.MX + 3.8, 2.5, 1.7, 1.4, [{"runs": [("4,650", {"color": st.INK3, "size": 20, "font": st.HEAD})]},
                                             {"runs": [("→ 3,963", {"color": st.NAVY, "size": 26, "font": st.HEAD, "bold": True})]},
                                             {"runs": "tables", "size": 11, "color": st.INK2}], size=12)
    facts = [("585", "split tables merged: 494 printed side by side, 91 stacked"), ("687", "duplicate pieces removed"),
             ("332,000", "cells, every one unchanged by the merge")]
    y = 4.35
    for v, label in facts:
        st.text(s, st.MX + 0.3, y, 1.4, 0.5, v, size=20, color=st.BRASS, font=st.HEAD, bold=True, anchor="m")
        st.text(s, st.MX + 1.75, y, 3.7, 0.5, label, size=12, color=st.INK2, anchor="m")
        y += 0.7
    # right: linked tables
    x0 = 6.45
    st.card(s, x0, 1.8, 6.28, 5.0)
    st.plate(s, x0 + 0.2, 1.97, 3.2, 0.32, f"Linked tables · {c['links']} links", size=9)
    srcs = [("Pieces per household per week", "FY2002–FY2023", f"× 52 × households ÷ 10⁹", conv.get("week", 0) + conv.get("hh_billions", 0)),
            ("Renamed rows and titles", "Standard Mail → Marketing Mail", "same values, new name", conv.get("same", 0)),
            ("Categories later merged", "two old rows → one new row", "summed", conv.get("sum", 0))]
    y = 2.55
    for head, sub, how, n in srcs:
        st.box(s, x0 + 0.25, y, 2.75, 1.08, fill=st.WHITE, line=st.LINE_STRONG, radius=0.06)
        st.text(s, x0 + 0.37, y + 0.06, 2.55, 0.32, head, size=11.5, color=st.NAVY, font=st.BODY_BOLD, line=1.0)
        st.text(s, x0 + 0.37, y + 0.38, 2.55, 0.3, sub, size=9.5, color=st.INK3)
        st.text(s, x0 + 0.37, y + 0.68, 2.55, 0.3, f"{how}  ·  {n} uses", size=9.5, color=st.BRONZE_INK, italic=True)
        st.arrow(s, x0 + 3.03, y + 0.54, x0 + 4.05, 4.15, width=1.75)
        y += 1.3
    st.box(s, x0 + 4.1, 3.3, 1.95, 1.7, fill=st.NAVY, line=st.BRASS, line_w=1.2, radius=0.08)
    st.text(s, x0 + 4.18, 3.38, 1.8, 1.55, [{"runs": "FY2024–25 redesign", "size": 12.5, "font": st.BODY_BOLD, "color": st.WHITE, "after": 3},
                                             {"runs": "Billions of pieces, new names, merged categories", "size": 10, "color": st.MUTED_ON_DARK}],
            align="c", anchor="m")
    st.text(s, x0 + 0.25, 6.38, 5.8, 0.4, "Worked out in memory per data version; never written to the database. Every carried "
            "value points at the page it was printed on.", size=10, color=st.INK2, italic=True)
    st.notes(s, f"""
    After extraction came two clean-up jobs.

    On the left: tables printed in pieces. A table printed as two halves side by side, or stacked across a page break, was extracted
    as separate tables. Version 2 of the data, published on November 24th through the same review process as any other change,
    merged 585 of them: 494 side by side and 91 stacked, removing 687 duplicate pieces. The table count went from 4,650 to 3,963, and
    all 332,000 cells came through unchanged. We checked that.

    On the right: the FY2024 redesign. The new reports count mail in billions of pieces, rename things, and merge categories, which
    would break every long-term trend. So we wrote {c['links']} explicit links that carry the older series into the new layout: weekly
    per-household figures are multiplied by 52 and by the number of households, renamed rows carry over as they are, and merged
    categories are summed. Household counts come from the reports, or the Census where a report doesn't print one.

    These links are worked out in memory for each data version and never written to the database, so the printed tables stay exactly
    as printed. Every carried-over value still points to the page it came from.
    """)


def lives_on(ctx: Ctx) -> None:
    """Slide: The pipeline still runs: new reports come in through review."""
    s = ctx.new()
    st.header(s, "IV · The pipeline today", "The pipeline still runs: new reports come in through review")
    steps = [("Publish", "Anyone can add a PDF to the Report Library (★ Unreviewed)"), ("Extract", "The same pipeline reads its tables"),
             ("Fingerprint", "The extraction is stored with a SHA-256 hash"), ("Draft request", "An import_report change request"),
             ("Review", "A reviewer, not the author, approves it"), ("New version", "Published; every page switches over")]
    w, gap = 1.88, 0.17
    for i, (head, body) in enumerate(steps):
        x = st.MX + i * (w + gap)
        st.flow_box(s, x, 1.8, w, 1.45, head, body, n=i + 1, title_size=12.5, body_size=10.5, fill=st.NAVY if i == 5 else None)
        if i < 5:
            st.arrow(s, x + w + 0.02, 2.52, x + w + gap - 0.02, 2.52, width=1.75)
    st.screenshot(s, "library.png", (0, 0, 1440, 860), st.MX, 3.6, 5.4)
    st.card(s, 6.35, 3.55, 6.38, 3.25)
    st.text(s, 6.55, 3.68, 6.0, 0.35, "The report template: so new reports read cleanly", size=14, color=st.NAVY, font=st.BODY_BOLD)
    st.text(s, 6.55, 4.1, 6.0, 2.6, [
        {"runs": "Ten rules every table follows, in the same terms the pipeline uses: a caption above, ruled lines, one header row of years",
         "bullet": True, "after": 6},
        {"runs": "Word and Excel templates and a worked example, generated by a script and checked in LibreOffice", "bullet": True, "after": 6},
        {"runs": [("Check a PDF", {"font": st.BODY_BOLD, "color": st.NAVY}), (": a dry run of the extraction that explains any problem in "
                   "plain language before anything is submitted", {})], "bullet": True, "after": 6},
        {"runs": "Publishing changes no data, so it isn't reviewed; importing the tables always is", "bullet": True},
    ], size=12, color=st.INK, line=1.07)
    st.notes(s, """
    The pipeline isn't a one-off script that ran in October. It still runs, inside the dashboard. When a new annual report arrives,
    anyone can publish the PDF to the Report Library, where it's marked unreviewed. Then, from the library, "Extract its tables" runs
    the same pipeline. The extraction is stored with a SHA-256 fingerprint and becomes a draft change request. A reviewer who isn't
    the author approves it, and a new data version goes live.

    To make future reports easier to read, there's a report template: ten rules written in the same terms the pipeline uses, Word and
    Excel templates, a worked example, and "Check a PDF", which does a dry run of the extraction and explains any problem in plain
    language. The distinction that matters: publishing a PDF changes no data, so it isn't reviewed; bringing its tables into the data
    always is.
    """)


# -- Part V ----------------------------------------------------------------------------------------------------------------

def part5(ctx: Ctx) -> None:
    """Part V's divider: What the dashboard explains."""
    divider(ctx, "V", "What the dashboard explains", "What 40 years of diaries say about American mail, and how each page "
            "helps people see it, trust it and look ahead.", ["What the data shows", "The Dashboard home", "Topics", "Trends and insights",
                                                             "Every number traceable", "Forecasting", "Outlook and What if",
                                                             "Reports and files"], """
    Part five, the biggest part: what the dashboard actually explains. First the story in the data, then a tour of the pages.
    """)


def data_bills(ctx: Ctx) -> None:
    """Slide: Mail didn't die, it changed: how America pays its bills."""
    s = ctx.new()
    ser = ctx.d["topics"]["series"]
    det = ser["bills-paid-by-method-detail"]["lines"]
    st.header(s, "V · What the data shows", "Mail didn't die, it changed: how America pays its bills")
    cats = st.years_axis([v["years"] for v in det.values()])
    spec = [("Mail", st.RED, 3.5), ("Online (computer)", st.BLUE, 2.5), ("Online (mobile phone)", st.GREEN, 2.5),
            ("Automatic bank deduction", st.GOLD, 2.25), ("Credit card", st.VIOLET, 2.0)]
    short = {"Online (computer)": "Online, computer", "Online (mobile phone)": "Mobile", "Automatic bank deduction": "Auto-debit",
             "Credit card": "Card"}
    series = []
    for name, colour, width in spec:
        if name in det:
            series.append({"name": name, "values": st.on_axis(cats, det[name]["years"], det[name]["values"]), "color": colour,
                           "width": width, "short": short.get(name, name)})
    st.text(s, st.MX, 1.68, 8, 0.3, "Share of bill payments by method, % (Topics: How bills get paid, method by method)", size=11,
            color=st.INK3, italic=True)
    nudge = {"Online (mobile phone)": -0.035, "Automatic bank deduction": 0.005, "Mail": 0.012, "Credit card": 0.03}
    for spec_ in series:
        spec_["end_dy"] = nudge.get(spec_["name"], 0.0)
    st.line_chart(s, st.MX - 0.1, 1.95, 8.6, 4.9, cats, series, y_fmt='0"%"', y_min=0, y_max=90, major=10, skip=4, size=11.5,
                  labels="end", label_fmt=lambda v: f"{v:.0f}%", objname="Bills by method", plot=(0.07, 0.04, 0.72, 0.86))
    mail = det["Mail"]
    inet = ser["internet-access"]["lines"]["With internet access"]
    shop = ser["online-shopping"]["lines"]["Made an online purchase"]
    hh = ser["bills-paid-by-method"]["lines"]
    stats = [(f"{mail['values'][0]:.0f}% → {mail['values'][-1]:.0f}%", f"of bills paid by mail, {mail['years'][0]} → {mail['years'][-1]}", st.RED),
             (f"{inet['values'][0]:.0f}% → {inet['values'][-1]:.0f}%", f"of households online, {inet['years'][0]} → {inet['years'][-1]}", st.BLUE),
             (f"{shop['values'][0]:.0f}% → {shop['values'][-1]:.0f}%", f"of households shopping online, {shop['years'][0]} → {shop['years'][-1]}",
              st.GREEN),
             (f"{hh['Electronic']['values'][-1]:.0f}%", f"of bills paid electronically in {hh['Electronic']['years'][-1]}", st.NAVY)]
    y = 1.75
    for v, label, colour in stats:
        st.card(s, 9.0, y, 3.73, 1.17)
        st.box(s, 9.0, y + 0.15, 0.07, 0.87, fill=colour, radius=0)
        st.text(s, 9.25, y + 0.07, 3.4, 0.6, v, size=24, color=colour, font=st.HEAD, bold=True, anchor="m")
        st.text(s, 9.25, y + 0.66, 3.4, 0.45, label, size=11, color=st.INK2)
        y += 1.3
    st.notes(s, f"""
    Now the story in the data, starting with bills, because it's the clearest picture of how mail changed.

    In {mail['years'][0]}, {mail['values'][0]:.0f} percent of bill payments went through the mail. By {mail['years'][-1]} it was
    {mail['values'][-1]:.0f} percent. Online payments by computer grew to about {det['Online (computer)']['values'][-1]:.0f}
    percent, mobile phones went from nothing to about {det['Online (mobile phone)']['values'][-1]:.0f} percent, and automatic bank
    deductions more than doubled.

    The cards on the right show why: households online went from {inet['values'][0]:.0f} to {inet['values'][-1]:.0f} percent,
    and households shopping online from {shop['values'][0]:.0f} to {shop['values'][-1]:.0f} percent. This chart joins about 25
    years of reports into one line per method, through table renamings and restatements, and that joining is exactly what the
    pipeline makes possible.

    The headline is the title: mail didn't die, it changed. And the next slide shows where it went.
    """)


def data_mail(ctx: Ctx) -> None:
    """Slide: Letters out, packages in."""
    s = ctx.new()
    ser = ctx.d["topics"]["series"]
    st.header(s, "V · What the data shows", "Letters out, packages in")
    pc = ser["personal-correspondence"]["lines"]
    cats = st.years_axis([v["years"] for v in pc.values()])
    st.card(s, st.MX, 1.75, 6.0, 4.15)
    st.text(s, st.MX + 0.2, 1.85, 5.6, 0.35, "Personal letters and cards, millions of pieces", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.line_chart(s, st.MX + 0.05, 2.2, 5.85, 3.65, cats, [
        {"name": "Holiday greeting cards", "values": st.on_axis(cats, pc["Holiday greeting cards"]["years"], pc["Holiday greeting cards"]["values"]),
         "color": st.ROSE, "short": "Holiday cards"},
        {"name": "Other greeting cards", "values": st.on_axis(cats, pc["Other greeting cards"]["years"], pc["Other greeting cards"]["values"]),
         "color": st.GOLD, "short": "Other cards"},
        {"name": "Personal letters", "values": st.on_axis(cats, pc["Personal letters"]["years"], pc["Personal letters"]["values"]),
         "color": st.RED, "width": 3.25, "short": "Letters"},
    ], y_fmt="#,##0", y_min=0, skip=5, size=10.5, labels="end", objname="Letters", plot=(0.1, 0.04, 0.64, 0.84))
    pk = ser["packages-by-service"]["lines"]["All packages"]
    ct = ser["package-contents"]["lines"]
    cats2 = st.years_axis([pk["years"]] + [v["years"] for v in ct.values()], lo=2002)
    st.card(s, 6.73, 1.75, 6.0, 4.15)
    st.text(s, 6.93, 1.85, 5.6, 0.35, "Packages households receive, millions", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.line_chart(s, 6.78, 2.2, 5.85, 3.65, cats2, [
        {"name": "All packages", "values": st.on_axis(cats2, pk["years"], pk["values"]), "color": st.GREEN, "width": 3.25,
         "short": "All packages"},
        {"name": "Clothing & shoes", "values": st.on_axis(cats2, ct["Clothing & shoes"]["years"], ct["Clothing & shoes"]["values"]),
         "color": st.BLUE, "short": "Clothing"},
        {"name": "Health & medicine", "values": st.on_axis(cats2, ct["Health & medicine"]["years"], ct["Health & medicine"]["values"]),
         "color": st.VIOLET, "short": "Health"},
    ], y_fmt="#,##0", y_min=0, skip=5, size=10.5, labels="end", objname="Packages", plot=(0.1, 0.04, 0.64, 0.84))
    mk = ser["mail-by-market"]["lines"]
    st.text(s, st.MX, 6.05, 12, 0.3, "Mail per household per year, by purpose: first year → latest", size=11, color=st.BRONZE_INK,
            font=st.BODY_BOLD, caps=True, spacing=1.2)
    x = st.MX
    for name, colour in (("Advertising", st.GOLD), ("Transactions", st.RED), ("Correspondence", st.ROSE), ("Periodicals", st.VIOLET),
                         ("Packages", st.GREEN)):
        if name not in mk:
            continue
        v = mk[name]
        st.box(s, x, 6.38, 2.33, 0.48, fill=st.WHITE, opacity=0.8, line=st.LINE_STRONG, radius=0.05)
        st.box(s, x, 6.38, 0.06, 0.48, fill=colour, radius=0)
        st.text(s, x + 0.14, 6.38, 2.15, 0.48, [[(f"{name}  ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                                  (f"{v['values'][0]:.0f} → {v['values'][-1]:.0f}", {"color": colour, "font": st.BODY_BOLD})]],
                size=11, anchor="m")
        x += 2.44
    letters, cards = pc["Personal letters"], pc["Holiday greeting cards"]
    st.notes(s, f"""
    Where did the mail go? On the left, personal correspondence. Personal letters fell from {letters['values'][0]:,.0f} million pieces in
    {letters['years'][0]} to {letters['values'][-1]:,.0f} million in {letters['years'][-1]}: down about
    {100 * (1 - letters['values'][-1] / letters['values'][0]):.0f} percent. Holiday cards halved, from {cards['values'][0]:,.0f} to
    {cards['values'][-1]:,.0f} million.

    On the right, packages went the other way: from {pk['values'][0]:,.0f} million in {pk['years'][0]} to {pk['values'][-1]:,.0f} million
    in {pk['years'][-1]}. Clothing and shoes alone went from {ct['Clothing & shoes']['values'][0]:,.0f} million to
    {ct['Clothing & shoes']['values'][-1]:,.0f} million packages: that's online shopping arriving by mail.

    The strip at the bottom puts it per household per year. Advertising is still the biggest category but has roughly halved;
    transactions like bills and statements fell the most; packages nearly doubled. The mailbox went from letters and bills to boxes and
    ads, and these are exactly the shifts the dashboard is built to show.
    """)


def tour(ctx: Ctx) -> None:
    """Slide: The home page: where mail is heading, at a glance."""
    s = ctx.new()
    st.header(s, "V · The Dashboard", "The home page: where mail is heading, at a glance")
    st.screenshot(s, "outlook.png", (0, 0, 1440, 900), st.MX, 1.75, 7.9)
    tabs = [("Outlook", "The default. Every series' ten-year projection, classed and ranked, with a two-line AI summary whose "
             "numbers are checked."),
            ("Topics", "The 23 curated graphs, grouped in seven topics."),
            ("My dashboard", "Your own cards: tiles, charts of any Topics graph, risers and fallers, what changed. Saved per person."),
            ("What if", "Describe a future; see every series' path under it."),
            ("About", "How each tab works, step by step.")]
    y = 1.75
    for i, (head, body) in enumerate(tabs):
        st.number(s, 8.85, y + 0.03, 0.42, i + 1, size=13)
        st.text(s, 9.38, y, 3.4, 0.35, head, size=15, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, 9.38, y + 0.36, 3.35, 0.75, body, size=11, color=st.INK2, line=1.03)
        y += 0.98 if len(body) > 60 else 0.8
    st.notes(s, """
    This is the dashboard's home page, the Dashboard, on its default Outlook tab. The summary at the top was written by the local AI
    model from facts only, and every number in it was checked before it was shown. If any number didn't match, the page would show a
    plain summary written by code instead.

    Below it, the series projected to rise and fall most over the next ten years, each with a sparkline, a likely range and a
    confidence label.

    The other tabs: Topics, the 23 curated graphs; My dashboard, where each person builds their own board of cards: headline tiles,
    any Topics chart, risers and fallers, and "what changed", all saved to their own account; What if, which I'll show in a moment;
    and About, which explains every tab step by step. Every page in the dashboard has an About tab like that.
    """)


def topics(ctx: Ctx) -> None:
    """Slide: the Topics graphs, per topic, and how a line is stitched across editions."""
    s = ctx.new()
    t = ctx.d["topics"]
    st.header(s, "V · Topics", f"Topics: {t['graphs']} curated graphs, one measure across every edition")
    st.screenshot(s, "topic_bills.png", (0, 0, 1440, 1000), st.MX, 1.75, 7.0)
    st.text(s, 7.95, 1.7, 4.8, 0.35, "Graphs per topic", size=13, color=st.NAVY, font=st.BODY_BOLD)
    per = t["per_topic"]
    st.bar_chart(s, 7.85, 1.95, 4.9, 2.45, list(per.keys()), list(per.values()), color=st.NAVY2, gap=35, size=10.5, objname="Graphs per topic")
    st.card(s, 7.95, 4.55, 4.78, 2.25)
    st.text(s, 8.12, 4.63, 4.5, 0.32, "Stitching a line across editions", size=12.5, color=st.NAVY, font=st.BODY_BOLD)
    st.box(s, 8.15, 5.05, 1.9, 0.5, fill=st.WHITE, line=st.LINE_STRONG, radius=0.05)
    st.text(s, 8.15, 5.05, 1.9, 0.5, "Standard Mail\nFY2002–FY2012", size=9.5, color=st.INK2, align="c", anchor="m", line=0.95)
    st.box(s, 8.15, 5.65, 1.9, 0.5, fill=st.WHITE, line=st.LINE_STRONG, radius=0.05)
    st.text(s, 8.15, 5.65, 1.9, 0.5, "Marketing Mail\nFY2013 →", size=9.5, color=st.INK2, align="c", anchor="m", line=0.95)
    st.arrow(s, 10.08, 5.3, 10.6, 5.55, width=1.75)
    st.arrow(s, 10.08, 5.9, 10.6, 5.65, width=1.75)
    st.box(s, 10.65, 5.3, 1.9, 0.62, fill=st.NAVY, radius=0.06)
    st.text(s, 10.65, 5.3, 1.9, 0.62, "One line, with a caveat where it changes", size=9.5, color=st.WHITE, align="c", anchor="m", line=0.95)
    st.text(s, 8.12, 6.25, 4.5, 0.5, "Each graph: Trend · Numbers & sources · Printed & converted · Forecast · Write-up & PDF",
            size=10, color=st.INK3, italic=True)
    st.notes(s, f"""
    Topics are the curated layer: {t['graphs']} graphs in seven topics, from mail volume to bills and payments to households and
    technology. Each one follows a single measure through every edition.

    The hard part is stitching. Standard Mail was renamed Marketing Mail in 2013; a table's title and layout change over the years.
    Each Topics graph lists the aliases a line has gone by, joins them into one line, and shows a caveat wherever the definition
    changes, so nobody mistakes a renaming for a real jump.

    Each graph has its own page, shown here: the trend, the numbers with the page each one was printed on, the printed and converted
    values side by side, a forecast that shows its working, and a write-up you can export as PDF.
    """)


def trends(ctx: Ctx) -> None:
    """Slide: Trends → Insights, which scores every series."""
    s = ctx.new()
    ins = ctx.d["insights"]
    st.header(s, "V · Trends for analysts", f"Insights ranks all {ins['series']:,} series like market movers")
    st.screenshot(s, "insights.png", (0, 0, 1440, 900), st.MX, 1.75, 7.6)
    st.card(s, 8.55, 1.75, 4.18, 1.55, dark=True, opacity=0.92)
    st.text(s, 8.72, 1.82, 3.9, 0.7, f"{ins['series']:,}", size=34, color=st.ENGRAVED, font=st.HEAD, bold=True, anchor="m")
    st.text(s, 8.72, 2.5, 3.9, 0.75, f"series scored in {ins['seconds']:.0f} s, once per data version, in the background", size=11.5,
            color=st.WHITE, line=1.03)
    measures = [("Move", "change since the previous figure"), ("Surprise", "how far the latest value landed from its forecast"),
                ("Outlook", "where the forecast says it's heading"), ("Revision", "how much that outlook changed since the last version")]
    y = 3.5
    for head, body in measures:
        st.text(s, 8.6, y, 1.2, 0.32, head, size=12.5, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 9.75, y, 3.0, 0.5, body, size=11, color=st.INK2, line=1.0)
        y += 0.52
    st.text(s, 8.6, 5.65, 4.1, 1.2, [
        {"runs": [("Flags: ", {"font": st.BODY_BOLD, "color": st.NAVY}), ("check the printing · small base · stale", {})], "after": 5},
        {"runs": [("Also in Trends: ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                  ("All series, Over time with forecasts, Values, Category tracker, As printed", {})]},
    ], size=11, color=st.INK2, line=1.05)
    st.notes(s, f"""
    Analysts get Trends. Its first tab, Insights, does something no report could: it scores every one of {ins['series']:,} series, every
    row of every table plus every Topics line, and ranks them like a stock market's movers.

    Four measures: the move since the previous figure; the surprise, meaning how far the latest value landed from what the forecast
    expected; the outlook, where it's heading; and the revision, how much that outlook changed since the last data version.

    The scan runs in the background once per data version, about {ins['seconds']:.0f} seconds. Flags warn when a value should be checked
    against the printed page, when the base is too small to trust a percentage, or when a series has stopped being reported.

    The other Trends tabs cover the rest of an analyst's work: every series in one list, any table over time with forecasts, the values
    themselves, a category tracker, and every table exactly as printed.
    """)


def traceable(ctx: Ctx) -> None:
    """Slide: Every number can be traced to the page it was printed on."""
    s = ctx.new()
    st.header(s, "V · Sources", "Every number can be traced to the page it was printed on")
    st.screenshot(s, "viewer.png", (0, 0, 1440, 900), st.MX, 1.75, 7.6)
    steps = [("A number on a page", "Any chart, table, card or AI answer"),
             ("Printed in: FY2023, Table A8-6, page 82", "Every view lists its sources"),
             ("Open at page 82", "The dashboard's own PDF viewer, in the same tab"),
             ("The printed table", "Check it with your own eyes; Back returns you")]
    y = 1.75
    for i, (head, body) in enumerate(steps):
        st.flow_box(s, 8.55, y, 4.18, 0.95, head, body, n=i + 1, title_size=12, body_size=10.5, fill=st.NAVY if i == 3 else None)
        if i < 3:
            st.arrow(s, 10.64, y + 0.97, 10.64, y + 1.18, width=1.75)
        y += 1.2
    st.text(s, 8.55, 6.55, 4.18, 0.35, "PDF.js, self-hosted with scripting off. PDFs are found by the file name recorded at extraction, "
            "never from the browser.", size=9.5, color=st.INK3, italic=True, line=1.0)
    st.notes(s, """
    Trust comes from being able to check. Every view of table data in the dashboard says where its numbers were printed: which report,
    which table, which page. One click opens that exact page in the dashboard's own PDF viewer, in the same tab, with a Back button.

    This screenshot is the FY2023 report open at page 82: Table A8-6, the bills-by-method table from the data-model slide.

    Two security details: the viewer is PDF.js, hosted inside the dashboard with PDF scripting switched off, and the server finds each
    PDF by the file name recorded at extraction. A browser can never ask for an arbitrary file path.
    """)


def forecast(ctx: Ctx) -> None:
    """Slide: Each forecast uses the formula that best predicted its past."""
    s = ctx.new()
    f = ctx.d["forecast"]
    st.header(s, "V · Forecasting", "Each forecast uses the formula that best predicted its past")
    years = f["years"] + f["f_years"]
    cats = list(range(years[0], years[-1] + 1))
    hist = st.on_axis(cats, f["years"], f["values"])
    fc = [None] * len(cats)
    lo = [None] * len(cats)
    hi = [None] * len(cats)
    last = f["years"][-1]
    for y, v, a, b in zip(f["f_years"], f["f_values"], f["lower"], f["upper"]):
        i = cats.index(y)
        fc[i], lo[i], hi[i] = v, a, b
    i_last = cats.index(last)
    fc[i_last] = lo[i_last] = hi[i_last] = f["values"][-1]  # the forecast line starts at the last reported value
    st.card(s, st.MX, 1.75, 7.55, 5.05)
    st.text(s, st.MX + 0.2, 1.85, 7.1, 0.35, "Bills paid by mail, % of bill payments: reported, then forecast with its 80% range",
            size=12.5, color=st.NAVY, font=st.BODY_BOLD)
    st.band_chart(s, st.MX + 0.05, 2.2, 7.4, 3.85, cats, hist, fc, lo, hi, y_fmt='0"%"', y_min=0, y_max=90, major=10, skip=5,
                  objname="Forecast with band", plot=(0.07, 0.04, 0.9, 0.84))
    st.text(s, st.MX + 0.2, 6.1, 7.1, 0.6, [[("Chosen: compound growth.  ", {"font": st.BODY_BOLD, "color": st.NAVY}),
                                               (f"{f['equation']}", {"font": "Cambria Math", "color": st.INK})],
                                             [(f"{f['f_values'][0]:.1f}% in {f['f_years'][0]} → {f['f_values'][-1]:.1f}% in "
                                               f"{f['f_years'][-1]}; likely {f['lower'][0]:.1f}–{f['upper'][0]:.1f}% next year", {"color": st.INK2})]],
            size=11.5, line=1.1)
    order = sorted(f["scores"].items(), key=lambda kv: kv[1]["mae"] if kv[1]["mae"] is not None else 1e9)
    st.text(s, 8.4, 1.75, 4.35, 0.35, f"Back-test: error on the last {f['holdout']} years, hidden", size=12.5, color=st.NAVY, font=st.BODY_BOLD)
    st.bar_chart(s, 8.3, 2.05, 4.45, 2.35, [v["label"] for _, v in order], [v["mae"] for _, v in order],
                 colors=[st.BRASS if k == f["key"] else st.NAVY2 for k, _ in order], gap=35, size=10.5,
                 label_fmt=lambda v: f"{v:.1f} pts", objname="Back-test errors")
    steps = ["Hide the last quarter of the years (at most 6)", "Fit all five formulas on the rest",
             "Score each on the hidden years (mean error)", "Refit the winner on every year", "Range: ± 1.28 × typical miss × √years ahead"]
    y = 4.55
    for i, step_text in enumerate(steps):
        st.number(s, 8.4, y, 0.32, i + 1, size=10)
        st.text(s, 8.82, y - 0.02, 3.95, 0.36, step_text, size=11, color=st.INK, anchor="m")
        y += 0.45
    st.notes(s, f"""
    Forecasting, done honestly. There are five formulas: linear trend, compound growth, a damped trend, a recent average, and the last
    value. Rather than pick one for everything, each series picks its own, by a back-test: we hide the last quarter of its years, at
    most six, fit all five formulas on the rest, and see which would have predicted the hidden years best. Ties go to the simpler
    formula.

    The example is the share of bills paid by mail. Hiding the last {f['holdout']} years, compound growth missed by about
    {f['scores']['compound']['mae']:.1f} percentage points on average, the damped trend {f['scores']['damped']['mae']:.1f}, and the
    straight line {f['scores']['linear']['mae']:.1f}: a straight line would run below zero. So compound growth wins: about
    {f['f_values'][0]:.0f} percent next year, falling to about {f['f_values'][-1]:.0f} percent by {f['f_years'][-1]}.

    The shaded band is the 80 percent likely range: plus or minus 1.28 times the typical one-year miss, widening with the square root of
    how far ahead we look. Shares are clipped between 0 and 100. And every forecast page shows this working, so nobody has to take it
    on faith.
    """)


def outlook_whatif(ctx: Ctx) -> None:
    """Slide: Where everything is heading, and what could change it."""
    s = ctx.new()
    ins = ctx.d["insights"]
    cnt = ins["counts"]
    total = sum(cnt.values())
    st.header(s, "V · Outlook & What if", "Where everything is heading, and what could change it")
    st.card(s, st.MX, 1.75, 5.0, 5.05)
    st.text(s, st.MX + 0.2, 1.85, 4.6, 0.35, "Outlook: every series' ten-year call", size=13, color=st.NAVY, font=st.BODY_BOLD)
    classes = [("steady", "Holding steady", st.NAVY2), ("declining", "In decline", st.RED), ("rising", "Coming up", st.GREEN),
               ("uncertain", "Too uncertain to call", st.LINE_STRONG)]
    st.doughnut(s, st.MX + 0.15, 2.3, 2.5, [cnt[k] for k, _, _ in classes], [c for _, _, c in classes], hole=62, objname="Outlook classes")
    st.text(s, st.MX + 0.15, 3.2, 2.5, 0.5, f"{total:,}", size=24, color=st.NAVY, font=st.HEAD, bold=True, align="c", anchor="m")
    st.text(s, st.MX + 0.15, 3.65, 2.5, 0.3, "series called", size=10, color=st.INK3, align="c")
    y = 2.45
    for k, label, colour in classes:
        st.box(s, st.MX + 2.85, y + 0.06, 0.2, 0.2, fill=colour, radius=0.03)
        st.text(s, st.MX + 3.12, y - 0.02, 1.75, 0.5, [[(f"{cnt[k]:,}", {"font": st.BODY_BOLD, "color": st.NAVY})], [(label, {})]],
                size=10.5, color=st.INK2, line=1.0)
        y += 0.58
    st.text(s, st.MX + 0.2, 5.0, 4.6, 1.75, [
        {"runs": "From the AI summary (numbers checked):", "size": 10, "color": st.BRONZE_INK, "font": st.BODY_BOLD, "after": 3},
        {"runs": "“…package volume is expected to rise sharply, increasing from 6,372 million packages in 2023 to 14,948 million by "
                 "2035 (Table E.1)…”", "italic": True, "color": st.INK},
    ], size=11, line=1.07)
    # what if
    st.card(s, 5.8, 1.75, 6.93, 5.05)
    st.text(s, 6.0, 1.85, 6.5, 0.35, "What if: describe a future, see every series under it", size=13, color=st.NAVY, font=st.BODY_BOLD)
    st.screenshot(s, "whatif.png", (90, 160, 1260, 900), 6.0, 2.3, 3.35)
    flow = [("You ask", "“What if USPS becomes the main carrier again…?”"), ("AI picks assumptions", "Sizes for 6 drivers"),
            ("Code cleans them", "Known drivers only; sizes limited"), ("Sliders", "Adjust any assumption"),
            ("Every series moves", "By how it moved with each driver"), ("AI tells the story", "Every number checked")]
    y = 2.3
    for i, (head, body) in enumerate(flow):
        st.number(s, 9.55, y + 0.02, 0.3, i + 1, size=9.5)
        st.text(s, 9.95, y - 0.03, 2.75, 0.28, head, size=11.5, color=st.NAVY, font=st.BODY_BOLD)
        st.text(s, 9.95, y + 0.24, 2.75, 0.3, body, size=9.5, color=st.INK2)
        y += 0.62
    st.text(s, 6.0, 6.15, 6.5, 0.55, "Drivers: home internet · online shopping · e-bills · packages by USPS · First-Class Mail · advertising "
            "mail. A pattern, not proven cause and effect: the page says so.", size=9.5, color=st.INK3, italic=True, line=1.02)
    st.notes(s, f"""
    Two ways of looking ahead. On the left, the Outlook: every series with enough history gets a ten-year projection, and code
    classifies it. Of {total:,} series called, {cnt['steady']:,} are holding steady, {cnt['declining']:,} are in decline, {cnt['rising']:,}
    are coming up, and {cnt['uncertain']:,} are too uncertain to call, because a projection that could go either way shouldn't be
    presented as a trend. The AI writes a two-to-four sentence summary from those facts, like the packages quote here, and every number in
    it is checked before it's shown.

    On the right, What if. You describe a future in plain words, for example "what if USPS becomes the main carrier again and people use
    the internet less". The AI turns that into assumptions about six drivers. Code then cleans those assumptions: only known drivers,
    sizes within limits. You can move any slider. Every series then moves according to how it has moved with each driver in the past,
    and the AI tells the story, with its numbers checked.

    Two honesty points: the AI never computes the numbers, code does. And the page says plainly that this is a pattern from the past,
    not proven cause and effect.
    """)


def files_reports(ctx: Ctx) -> None:
    """Slide: Share and keep: PDF reports, My files, and the Report Library."""
    s = ctx.new()
    st.header(s, "V · Reports & files", "Share and keep: PDF reports, My files, and the Report Library")
    cols = [("reports.png", "Reports", "Pick any Topics graphs and get a printable PDF: charts, forecasts, the numbers behind each chart "
             "and an optional AI write-up. Built by headless Chrome: 21 graphs in about 2.6 s."),
            ("files.png", "My files", "Private, Drive-style storage for each person: folders, reports, saved charts, graph drafts and "
             "spreadsheets. Owner-only, checked on every call. Can save to Google Drive when that's switched on."),
            ("library.png", "Report Library", "Every annual report, plus reports people publish themselves (marked ★ Unreviewed until a "
             "reviewer reads them). A deleted account's files go to a locked GraveYard, not the bin.")]
    w = 3.9
    for i, (shot, head, body) in enumerate(cols):
        x = st.MX + i * (w + 0.215)
        st.screenshot(s, shot, (0, 0, 1440, 900), x, 1.8, w)
        st.text(s, x, 4.45, w, 0.42, head, size=17, color=st.NAVY, font=st.HEAD, bold=True)
        st.text(s, x, 4.9, w, 1.9, body, size=11.5, color=st.INK2, line=1.08)
    st.notes(s, """
    Finally in this part, how people take work away and keep it.

    Reports: pick any Topics graphs and get a printable PDF with the charts, the forecasts, the numbers behind every chart, and optionally
    an AI write-up. Headless Chrome prints it: 21 graphs in about two and a half seconds.

    My files: private, Drive-style storage for each person. Folders, reports, saved charts, graph drafts and spreadsheets. Owner-only,
    and that's checked on every single call, not just hidden in the interface. When Google sign-in is switched on, files can also be
    saved to Google Drive.

    The Report Library holds every annual report, plus reports people publish themselves, marked unreviewed until a reviewer reads them.
    And when an account is deleted, its files move to a locked GraveYard account that only administrators can reach, rather than being
    destroyed.
    """)


SLIDES = [part4, pipeline, hardcases, schema, accuracy, linking, lives_on,
          part5, data_bills, data_mail, tour, topics, trends, traceable, forecast, outlook_whatif, files_reports]
