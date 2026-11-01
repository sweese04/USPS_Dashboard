"""Build the Challenge X final presentation from the provided template.

    python scripts/build_presentation.py

Reads "CHALLENGE X - final presentation template.pptx" and the page screenshots in
screenshots/, and writes "ChallengeX - Final Presentation.pptx" in the repo root.
Needs python-pptx and Pillow (not in requirements.txt; the app doesn't use them).
"""

from __future__ import annotations

import copy
import io
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "CHALLENGE X - final presentation template.pptx"
OUTPUT = ROOT / "ChallengeX - Final Presentation.pptx"
SHOTS = ROOT / "screenshots"

# The template's navy, a lifted card tone, George Mason gold and a soft lavender for secondary text.
NAVY = RGBColor(0x20, 0x1E, 0x59)
CARD = RGBColor(0x2E, 0x2B, 0x78)
GOLD = RGBColor(0xFF, 0xCC, 0x33)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
MUTED = RGBColor(0xD2, 0xD0, 0xF0)
FONT = "Arial"

TITLE_SIZE = 14500  # hundredths of a point, as the template writes it


# ---------------------------------------------------------------- template helpers

def text_shapes(slide):
    return [s for s in slide.shapes if s.has_text_frame and s.text_frame.text.strip()]


def title_shape(slide):
    for s in text_shapes(slide):
        for r in s.text_frame.paragraphs[0].runs:
            if r.font.size is not None and r.font.size.centipoints == TITLE_SIZE:
                return s
    raise LookupError("no title")


def body_shape(slide):
    title = title_shape(slide)
    others = [s for s in text_shapes(slide) if s.shape_id != title.shape_id]
    return others[0] if others else None


def set_title(slide, text, top=None):
    shape = title_shape(slide)
    p = shape.text_frame.paragraphs[0]
    p.runs[0].text = text
    for r in p.runs[1:]:
        r._r.getparent().remove(r._r)
    if top is not None:
        shape.top = Inches(top)
    return shape


def set_paragraphs(shape, items, size=None, bullets=False, space_after=None):
    """Replace a template text box's paragraphs, keeping the first paragraph's formatting.

    Each item is a string or a list of (text, {"bold", "color"}) runs.
    """
    txBody = shape.text_frame._txBody
    paras = txBody.findall(qn("a:p"))
    model = copy.deepcopy(paras[0])
    for p in paras:
        txBody.remove(p)
    model_run = model.find(qn("a:r"))
    for item in items:
        p = copy.deepcopy(model)
        for r in p.findall(qn("a:r")) + p.findall(qn("a:endParaRPr")):
            p.remove(r)
        runs = [(item, {})] if isinstance(item, str) else item
        for text, opts in runs:
            r = copy.deepcopy(model_run)
            r.find(qn("a:t")).text = text
            rpr = r.find(qn("a:rPr"))
            if size:
                rpr.set("sz", str(int(size * 100)))
            rpr.set("b", "1" if opts.get("bold") else "0")
            if "color" in opts:
                fill = rpr.find(qn("a:solidFill"))
                fill.find(qn("a:srgbClr")).set("val", str(opts["color"]))
            p.append(r)
        ppr = p.find(qn("a:pPr"))
        if bullets:
            _bullet(ppr, size or 28)
        if space_after:
            _space_after(ppr, space_after)
        txBody.append(p)


def _bullet(ppr, size):
    indent = int(Pt(size) * 1.1)
    ppr.set("marL", str(indent))
    ppr.set("indent", str(-indent))
    for tag in ("a:buClr", "a:buSzPts", "a:buFont", "a:buNone", "a:buChar"):
        for el in ppr.findall(qn(tag)):
            ppr.remove(el)
    clr = ppr.makeelement(qn("a:buClr"), {})
    clr.append(clr.makeelement(qn("a:srgbClr"), {"val": str(GOLD)}))
    ppr.append(clr)
    ppr.append(ppr.makeelement(qn("a:buFont"), {"typeface": FONT}))
    ppr.append(ppr.makeelement(qn("a:buChar"), {"char": "•"}))


def _space_after(ppr, points):
    for el in ppr.findall(qn("a:spcAft")):
        ppr.remove(el)
    spc = ppr.makeelement(qn("a:spcAft"), {})
    spc.append(spc.makeelement(qn("a:spcPts"), {"val": str(int(points * 100))}))
    # spcAft must come after lnSpc/spcBef and before the bullet elements
    anchor = ppr.find(qn("a:spcBef"))
    if anchor is None:
        anchor = ppr.find(qn("a:lnSpc"))
    if anchor is not None:
        anchor.addnext(spc)
    else:
        ppr.insert(0, spc)


def place(shape, x, y, w, h=None):
    shape.left, shape.top, shape.width = Inches(x), Inches(y), Inches(w)
    if h is not None:
        shape.height = Inches(h)


def remove(shape):
    shape._element.getparent().remove(shape._element)


def duplicate_slide(prs, index):
    """Copy slide `index` (0-based) to the end, re-pointing its picture relationships."""
    src = prs.slides[index]
    new = prs.slides.add_slide(src.slide_layout)
    for shp in list(new.shapes):
        remove(shp)
    rid_map = {}
    for rid, rel in src.part.rels.items():
        if "slideLayout" in rel.reltype or "notesSlide" in rel.reltype:
            continue
        rid_map[rid] = new.part.relate_to(rel._target, rel.reltype)
    for el in src.shapes._spTree.iterchildren():
        if el.tag in (qn("p:nvGrpSpPr"), qn("p:grpSpPr")):
            continue
        clone = copy.deepcopy(el)
        for node in clone.iter():
            for attr in (qn("r:embed"), qn("r:link"), qn("r:id")):
                if node.get(attr) in rid_map:
                    node.set(attr, rid_map[node.get(attr)])
        new.shapes._spTree.append(clone)
    bg = src._element.cSld.find(qn("p:bg"))
    if bg is not None:
        new._element.cSld.insert(0, copy.deepcopy(bg))
    return new


def move_slide(prs, old, new):
    ids = prs.slides._sldIdLst
    el = list(ids)[old]
    ids.remove(el)
    ids.insert(new, el)


# ---------------------------------------------------------------- drawing helpers

def text_box(slide, x, y, w, h, paragraphs, size=24, color=WHITE, bold=False,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line=1.1, space_after=0, name=None):
    """paragraphs: list of strings or of (text, {"size", "color", "bold"}) run lists."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line
        p.space_after = Pt(space_after)
        runs = [(para, {})] if isinstance(para, str) else para
        for text, opts in runs:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = FONT
            f.size = Pt(opts.get("size", size))
            f.bold = opts.get("bold", bold)
            f.color.rgb = opts.get("color", color)
    return box


def card(slide, x, y, w, h, name=None, fill=CARD):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.adjustments[0] = min(0.08, 0.25 / min(w, h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    shp.shadow.inherit = False
    if name:
        shp.name = name
    return shp


def stat_card(slide, x, y, w, h, number, label, name):
    card(slide, x, y, w, h, name=f"{name} card")
    pad = 0.3
    text_box(slide, x + pad, y + pad, w - 2 * pad, 0.95, [number], size=48, color=GOLD, bold=True,
             name=f"{name} number")
    text_box(slide, x + pad, y + pad + 1.05, w - 2 * pad, h - 2 * pad - 1.05, [label], size=22,
             color=WHITE, line=1.15, name=f"{name} label")


def feature_card(slide, x, y, w, h, heading, body, name, body_size=22):
    card(slide, x, y, w, h, name=f"{name} card")
    pad = 0.32
    text_box(slide, x + pad, y + pad, w - 2 * pad, h - 2 * pad,
             [[(heading, {"bold": True, "color": GOLD, "size": 28})],
              [(body, {"size": body_size})]],
             line=1.15, space_after=8, name=name)


def screenshot(slide, file, crop, x, y, w, alt, name):
    """Insert screenshots/<file> cropped to `crop` (left, top, right, bottom px), width w inches."""
    im = Image.open(SHOTS / file).convert("RGB").crop(crop)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    buf.seek(0)
    h = w * im.height / im.width
    pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), Inches(w), Inches(h))
    pic.name = name
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    pic.line.color.rgb = GOLD
    pic.line.width = Pt(1.5)
    return pic, h


def arrow(slide, x, y, w=0.42, h=0.4, name=None):
    shp = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = GOLD
    shp.line.fill.background()
    shp.shadow.inherit = False
    if name:
        shp.name = name
    return shp


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


# ---------------------------------------------------------------- slides

def slide_title(s):
    text_box(s, 1.14, 8.45, 16.0, 0.8,
             ["ChallengeX Analytics: the USPS Household Diary Study, explorable"],
             size=32, color=GOLD, bold=True, name="Project tagline")
    notes(s, "Introduce the project: ChallengeX Analytics, a dashboard that turns the USPS Household "
             "Diary Study reports into data anyone can explore, compare and forecast.")


def slide_project(s):
    set_title(s, "ChallengeX Analytics", top=0.8)
    body = body_shape(s)
    place(body, 1.21, 6.55, 17.0)
    set_paragraphs(body, [
        [("Four decades of household mail, made explorable", {"color": GOLD, "bold": True})],
        [("Team name: ", {"bold": True}), ("Code Indigo", {})],
        [("Team member: ", {"bold": True}), ("Seth Weese: design, architecture and development", {})],
    ], size=36, space_after=10)
    notes(s, "Introduce the team and each person's role. "
             "ChallengeX Analytics is a local web dashboard over every USPS Household Diary Study report.")


def slide_problem(s):
    body = body_shape(s)
    place(body, 1.12, 6.3, 10.3)
    set_paragraphs(body, [
        "USPS has surveyed household mail every year since 1987, but publishes the results only as PDF reports.",
        "Thousands of tables can't be searched, charted or compared without retyping them.",
        "Editions restate past years and rename tables, so following one trend means reconciling reports by hand.",
    ], size=26, bullets=True, space_after=10)
    xs, ys, w, h = (11.9, 15.55), (2.7, 6.25), 3.3, 3.2
    stats = [("23", "HDS reports, FY2002 to FY2025"),
             ("4,650", "tables pulled out of the PDFs"),
             ("325,596", "numbers, each traceable to its page"),
             ("39", "years of data, 1987 to 2025")]
    for i, (num, label) in enumerate(stats):
        stat_card(s, xs[i % 2], ys[i // 2], w, h, num, label, name=f"Stat {i + 1}")
    notes(s, "The Household Diary Study is how USPS measures what mail households send and receive. "
             "It matters for planning: volumes, how people pay bills, the shift to packages. "
             "But the data is locked in annual PDFs, and later editions restate earlier years, "
             "so nobody can easily see a 20-year trend. The numbers on the right are what we extracted.")


def slide_solution(s):
    body = body_shape(s)
    place(body, 1.12, 6.3, 9.3)
    set_paragraphs(body, [
        "A local web dashboard over every Household Diary Study report",
        "A quick Topics view for readers; every table as printed for analysts",
        "Python: Dash, DuckDB, Polars, pdfplumber and numpy",
    ], size=26, bullets=True, space_after=10)
    xs, ys, w, h = (10.7, 14.96), (2.7, 6.35), 3.92, 3.3
    cards = [("Topics & Reports", "15 curated trend cards; one-click PDF reports with AI write-ups."),
             ("Analyst workspace", "Any table as printed, compared across years and forecast forward."),
             ("AI assistant", "Ask in plain English; it finds tables, charts them and drafts graphs."),
             ("Governed data", "Five roles, reviewed changes, versioned data and an activity log.")]
    for i, (head, text) in enumerate(cards):
        feature_card(s, xs[i % 2], ys[i // 2], w, h, head, text, name=f"Feature {i + 1}")
    notes(s, "Our solution has four parts. Topics and Reports for a quick read. The analyst workspace "
             "for every table. An AI assistant that works only from the published numbers. "
             "And a review process so the data stays trustworthy as people add to it.")


def slide_architecture(s):
    set_title(s, "Architecture")
    remove(body_shape(s))
    steps = [("1  Source", "23 Household Diary Study PDF reports"),
             ("2  Extract", "pdfplumber reads each ruled table grid"),
             ("3  Store", "DuckDB, one row per cell, versioned"),
             ("4  Query", "One repository holds all SQL; Polars shapes it"),
             ("5  Present", "Dash pages, forecasts, PDFs and AI")]
    x0, y, w, h, gap = 1.12, 3.95, 3.0, 2.7, 0.69
    for i, (head, text) in enumerate(steps):
        x = x0 + i * (w + gap)
        feature_card(s, x, y, w, h, head, text, name=f"Step {i + 1}", body_size=21)
        if i < len(steps) - 1:
            arrow(s, x + w + (gap - 0.42) / 2, y + h / 2 - 0.2, name=f"Arrow {i + 1}")
    panels = [("One schema for every table",
               "Each cell is a row: report, table, row, column, year, raw text and parsed value. "
               "Raw text stays beside every number so it can be checked against the PDF."),
              ("Forecasts that earn trust",
               "Linear, compound growth, damped Holt and recent average. Each hides its last three "
               "known years and predicts them; Auto picks the formula with the lowest error.")]
    for i, (head, text) in enumerate(panels):
        feature_card(s, 1.12 + i * 9.06, 7.1, 8.7, 2.65, head, text, name=f"Panel {i + 1}", body_size=22)
    notes(s, "Walk left to right. Extraction runs once, outside the app, and writes DuckDB. "
             "The dashboard only reads the database, through one repository layer. "
             "Because restated years differ between editions, every value keeps the report it came from. "
             "Forecasts are simple on purpose: most series have fewer than eight years, so each formula "
             "is scored on held-back years before we use it.")


def slide_challenges(s):
    set_title(s, "Challenges")
    remove(body_shape(s))
    rows = [("Messy PDF tables", "A line-based table finder; every unreadable cell is logged for review."),
            ("Editions disagree", "Every value keeps its edition; the newest is shown by default."),
            ("Short, gappy series", "Simple forecast formulas, each tested on held-back years first."),
            ("Changing data safely", "A second person approves each edit; root can roll any version back."),
            ("A small local AI model", "Forgiving tools and draft-only saves; every number comes from a tool.")]
    for i, (head, text) in enumerate(rows):
        text_box(s, 1.12, 3.95 + i * 1.17, 10.6, 1.1,
                 [[(head, {"bold": True, "color": GOLD, "size": 26})], [(text, {"size": 22})]],
                 line=1.1, space_after=4, name=f"Challenge {i + 1}")
    xs, ys, w, h = (12.3, 15.76), (3.95, 6.95), 3.12, 2.8
    stats = [("94.9%", "of overlapping cells agree across editions"),
             ("170", "automated tests"),
             ("8B", "parameter local model runs the AI, no cloud needed"),
             ("5", "user roles, from viewer to root")]
    for i, (num, label) in enumerate(stats):
        stat_card(s, xs[i % 2], ys[i // 2], w, h, num, label, name=f"Result {i + 1}")
    notes(s, "Five problems we had to solve, and how. On the right, how we know it works: "
             "94.9% of about 200,000 cells printed in more than one edition agree, and the rest are "
             "USPS restatements; 170 automated tests; and the AI assistant runs on Llama 3 8B locally.")


DEMO_SHOTS = {
    "explore": [("overview.png", (0, 0, 1440, 900), "Overview",
                 "What was extracted: reports, tables and values by data year."),
                ("topics.png", (0, 0, 1440, 900), "Topics",
                 "15 curated indicators as trend cards, grouped by topic."),
                ("topic_detail.png", (320, 470, 1420, 1158), "Topic page",
                 "Pick the lines, add a five-year forecast, export as PDF.")],
    "govern": [("add_data_paste.png", (0, 0, 1440, 900), "Add data",
                "Upload or paste a table; it's checked and matched to published titles."),
               ("request_review.png", (0, 0, 1440, 900), "Review",
                "A second person approves; each approval publishes a new data version."),
               ("activity_log.png", (0, 0, 1440, 900), "Activity log",
                "Every sign-in and action, with a check that the log wasn't edited.")],
}


def slide_demo(s, key, subtitle, note):
    set_title(s, "Live Demo")
    remove(body_shape(s))
    text_box(s, 12.2, 2.55, 6.7, 0.9, [subtitle], size=36, color=GOLD, bold=True, name="Demo subtitle")
    w, gap = 5.6, 0.48
    for i, (file, crop, head, text) in enumerate(DEMO_SHOTS[key]):
        x = 1.12 + i * (w + gap)
        _, h = screenshot(s, file, crop, x, 4.35, w, alt=f"Screenshot: {head}. {text}",
                          name=f"Screenshot {head}")
        text_box(s, x, 4.35 + h + 0.25, w, 1.4,
                 [[(head, {"bold": True, "size": 26})], [(text, {"size": 20, "color": MUTED})]],
                 line=1.1, space_after=4, name=f"Caption {head}")
    notes(s, note)


def slide_references(s):
    body = body_shape(s)
    place(body, 1.12, 6.5, 17.0)
    set_paragraphs(body, [
        [("Code: ", {"bold": True}), ("github.com/sweese04/USPS_Dashboard", {})],
        [("Data: ", {"bold": True}), ("USPS Household Diary Study annual reports, FY2002 to FY2025", {})],
        [("Built with: ", {"bold": True}), ("Dash, Plotly, DuckDB, Polars, pdfplumber, pypdfium2, numpy, Ollama (Llama 3)", {})],
        [("AI pair programming: ", {"bold": True}), ("Claude Code (Anthropic)", {})],
        [("Thanks to: ", {"bold": True}), ("Jay Lee (mentor) and the George Mason University Challenge X program", {})],
    ], size=26, space_after=4)
    notes(s, "Credit the data source, the open-source libraries and the people who helped.")


def build():
    prs = Presentation(TEMPLATE)
    # Second demo slide: copy "Application Output / Demo" (slide 7) and put it right after it.
    duplicate_slide(prs, 6)
    move_slide(prs, len(prs.slides) - 1, 7)

    s = list(prs.slides)
    slide_title(s[0])
    slide_project(s[1])
    slide_problem(s[2])
    slide_solution(s[3])
    slide_architecture(s[4])
    slide_challenges(s[5])
    slide_demo(s[6], "explore", "Explore and forecast",
               "Demo path: sign in, open Overview, then Topics, open Mail each household receives, "
               "tick Show the next 5 years, and export the page as a PDF.")
    slide_demo(s[7], "govern", "Contribute and govern",
               "Demo path: as an analyst, paste a table on Add data and submit it. Sign in as a reviewer, "
               "approve it on Requests, and show the new data version and the activity log entry.")
    slide_references(s[8])
    notes(s[9], "Thank the audience and open the floor.")

    prs.save(OUTPUT)
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    build()
