"""The deck's look, in one place: the post-office lobby palette (marble, bronze, brass, postal navy), fonts, and helpers
for every element the slides are made of (plates, glass cards, flow boxes and arrows, native charts, framed screenshots).

python-pptx on a blank 16:9 deck; the theme's fonts and colours are set too, so anything added later in PowerPoint matches.
"""
from __future__ import annotations

from datetime import date

import copy
import re
from typing import Iterable, Optional, Sequence, Union

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from . import assets

# -- palette (dashboard/assets/styles.css and dashboard/theme.py) ------------------------------------------------------------
NAVY, NAVY2, NAVY_DEEP = "1B2A4E", "2B3F73", "0E1830"
BRASS, BRASS_LIGHT, ENGRAVED, BRONZE, BRONZE_INK = "B08A3E", "E2C47E", "E7CF95", "3A2E22", "6E5122"
INK, INK2, INK3 = "1D2433", "4A5263", "626A79"
SURFACE, LINE, LINE_STRONG, GRID = "F7F6F3", "E1DCD2", "CFC8B8", "E4E1DA"
BLUE, RED, GREEN, GOLD, ROSE, OLIVE, VIOLET, VERDIGRIS = "2A5DB0", "C8432F", "1B9B7D", "B07800", "D0607F", "4E8A00", "7A5CCC", "2F7D6D"
SERIES = [BLUE, RED, GREEN, GOLD, ROSE, OLIVE, VIOLET]
WHITE, MUTED_ON_DARK = "FFFFFF", "C9D1E3"
DARK_FILLS = {NAVY, NAVY2, NAVY_DEEP, VERDIGRIS, BRONZE, BLUE, RED, GREEN}

HEAD, BODY, BODY_BOLD = "Cambria", "Franklin Gothic Book", "Franklin Gothic Demi"
SW, SH = 13.333, 7.5
MX = 0.6  # side margin

# Set by a deck that reuses these slides (scripts/build_short_talk.py): the footer's deck name, and kickers to relabel.
DECK_NAME = "Technical deep dive"
KICKERS: dict[str, str] = {}


def rgb(c: str) -> RGBColor:
    """A hex colour ('1B2A4E') as python-pptx's RGBColor."""
    return RGBColor.from_string(c)


# -- the deck -------------------------------------------------------------------------------------------------------------

def new_deck() -> Presentation:
    """A blank 16:9 deck whose theme carries the lobby's fonts and colours."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(SW), Inches(SH)
    theme_part = next(r.target_part for r in prs.slide_master.part.rels.values() if r.reltype.endswith("/theme"))
    xml = theme_part.blob.decode("utf-8")
    xml = re.sub(r'(<a:majorFont>\s*<a:latin typeface=")[^"]*', r"\g<1>" + HEAD, xml)
    xml = re.sub(r'(<a:minorFont>\s*<a:latin typeface=")[^"]*', r"\g<1>" + BODY, xml)
    colours = {"dk2": NAVY, "lt2": SURFACE, "accent1": NAVY2, "accent2": BRASS, "accent3": BLUE, "accent4": VERDIGRIS,
               "accent5": RED, "accent6": GOLD, "hlink": BLUE, "folHlink": VIOLET}
    for name, value in colours.items():
        xml = re.sub(rf"(<a:{name}>\s*<a:srgbClr val=\")[0-9A-Fa-f]{{6}}", rf"\g<1>{value}", xml)
    xml = re.sub(r'<a:theme ([^>]*)name="[^"]*"', r'<a:theme \1name="ChallengeX Lobby"', xml, count=1)
    theme_part._blob = xml.encode("utf-8")  # noqa: SLF001 - python-pptx keeps an unparsed theme part
    return prs


def slide(prs: Presentation, kind: str = "light"):
    """A blank slide on a marble background ('light' Carrara for content, 'dark' navy marble for title and dividers)."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _, rid = s.part.get_or_add_image_part(str(assets.background(kind)))
    bg = etree.fromstring(
        f'<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<p:bgPr><a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="{rid}"/><a:srcRect/><a:stretch><a:fillRect/></a:stretch>'
        f'</a:blipFill><a:effectLst/></p:bgPr></p:bg>')
    s._element.cSld.insert(0, bg)  # noqa: SLF001
    s.kind = kind
    return s


def notes(s, text: str) -> None:
    """Speaker notes (paragraphs separated by blank lines)."""
    s.notes_slide.notes_text_frame.text = "\n".join(line.strip() for line in text.strip().splitlines())


# -- low-level XML touches --------------------------------------------------------------------------------------------------

_FILL_TAGS = {qn(t) for t in ("a:prstGeom", "a:custGeom", "a:noFill", "a:solidFill", "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill", "a:ln")}


def alpha(shape, opacity: float) -> None:
    """Make a shape's solid fill see-through (opacity 0..1)."""
    clr = shape.fill._xPr.find(qn("a:solidFill"))[0]  # noqa: SLF001
    for old in clr.findall(qn("a:alpha")):
        clr.remove(old)
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(opacity * 100000)))


def line_alpha(shape, opacity: float) -> None:
    """Make a shape's outline see-through (0 invisible, 1 solid)."""
    clr = shape.line._ln.find(qn("a:solidFill"))[0]  # noqa: SLF001
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(opacity * 100000)))


def shadow(shape, blur: float = 10, dist: float = 3, opacity: float = 0.22, angle: int = 90, colour: str = "000000") -> None:
    """A soft drop shadow (points)."""
    spPr = shape._element.spPr  # noqa: SLF001
    for old in spPr.findall(qn("a:effectLst")):
        spPr.remove(old)
    eff = etree.fromstring(
        f'<a:effectLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:outerShdw blurRad="{int(Pt(blur))}" '
        f'dist="{int(Pt(dist))}" dir="{angle * 60000}" algn="t" rotWithShape="0"><a:srgbClr val="{colour}">'
        f'<a:alpha val="{int(opacity * 100000)}"/></a:srgbClr></a:outerShdw></a:effectLst>')
    last = None
    for child in spPr:
        if child.tag in _FILL_TAGS or child.tag == qn("a:xfrm"):
            last = child
    (last.addnext(eff) if last is not None else spPr.append(eff))


def no_shadow(shape) -> None:
    """Turn off the theme's default shadow on a shape."""
    spPr = shape._element.spPr  # noqa: SLF001
    if spPr.find(qn("a:effectLst")) is None:
        last = None
        for child in spPr:
            if child.tag in _FILL_TAGS or child.tag == qn("a:xfrm"):
                last = child
        eff = etree.SubElement(spPr, qn("a:effectLst"))
        if last is not None:
            last.addnext(eff)


def name(shape, text: str):
    """Give a shape a name (the selection pane's label and screen readers' cue); returns the shape."""
    shape.name = text
    return shape


# -- text ------------------------------------------------------------------------------------------------------------------

Run = Union[str, tuple]  # "text" or ("text", {font options})


def text(s, x, y, w, h, paras, *, size=14, color=INK, font=BODY, bold=False, italic=False, align="l", anchor="t",
         spacing=None, line=1.08, after=0, before=0, margin=0.0, bullet=None, caps=False, wrap=True, objname=None):
    """A text box. `paras` is a string (lines split on "\\n"), or a list of paragraphs, each a string, a list of runs, or a dict
    {"runs": ..., "bullet": True, "level": 0, "after": 6, "size": .., "color": .., "align": ..}. A run is "text" or
    ("text", {"size", "color", "font", "bold", "italic", "spacing"})."""
    box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if objname:
        box.name = objname
    tf = box.text_frame
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    m = Inches(margin)
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = m
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    if isinstance(paras, str):
        paras = paras.split("\n")
    first = True
    for para in paras:
        opts = para if isinstance(para, dict) else {"runs": para}
        runs = opts["runs"]
        if isinstance(runs, (str, tuple)):
            runs = [runs]
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT, "j": PP_ALIGN.JUSTIFY}[opts.get("align", align)]
        p.line_spacing = opts.get("line", line)
        p.space_after = Pt(opts.get("after", after))
        p.space_before = Pt(opts.get("before", before))
        b = opts.get("bullet", bullet)
        if b:
            _bullet(p, b if isinstance(b, str) else "•", opts.get("level", 0), opts.get("size", size), opts.get("bullet_color", BRASS))
        for run in runs:
            t, ro = (run, {}) if isinstance(run, str) else run
            r = p.add_run()
            r.text = t.upper() if (ro.get("caps", caps)) else t
            f = r.font
            f.name = ro.get("font", opts.get("font", font))
            f.size = Pt(ro.get("size", opts.get("size", size)))
            f.bold = ro.get("bold", opts.get("bold", bold))
            f.italic = ro.get("italic", opts.get("italic", italic))
            f.color.rgb = rgb(ro.get("color", opts.get("color", color)))
            sp = ro.get("spacing", opts.get("spacing", spacing))
            if sp:
                r._r.get_or_add_rPr().set("spc", str(int(sp * 100)))  # noqa: SLF001
            if ro.get("alpha") is not None:
                clr = r._r.get_or_add_rPr().find(qn("a:solidFill"))[0]  # noqa: SLF001
                etree.SubElement(clr, qn("a:alpha")).set("val", str(int(ro["alpha"] * 100000)))
    return box


def _bullet(p, char: str, level: int, size: float, colour: str) -> None:
    pPr = p._p.get_or_add_pPr()  # noqa: SLF001
    indent = Pt(size * 1.15)
    pPr.set("marL", str(int(indent * (level + 1))))
    pPr.set("indent", str(-int(indent)))
    for tag in ("a:buClr", "a:buSzPct", "a:buFont", "a:buChar", "a:buNone"):
        for old in pPr.findall(qn(tag)):
            pPr.remove(old)
    clr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(clr, qn("a:srgbClr")).set("val", colour)
    etree.SubElement(pPr, qn("a:buSzPct")).set("val", "100000")
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", char)


# -- shapes ----------------------------------------------------------------------------------------------------------------

def box(s, x, y, w, h, *, fill=WHITE, opacity=1.0, line=None, line_w=0.75, radius=0.06, shape=None, dash=None, objname=None):
    """A (rounded) rectangle. `radius` in inches (0 for square corners); `fill` None for no fill."""
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    sh = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if objname:
        sh.name = objname
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = min(radius / max(min(w, h), 0.01), 0.5)
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
        if opacity < 1:
            alpha(sh, opacity)
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(line_w)
        if dash:
            sh.line.dash_style = dash
    no_shadow(sh)
    sh.text_frame.text = ""
    return sh


def card(s, x, y, w, h, *, dark=False, opacity=None, line=None, radius=0.08, lift=True, objname=None):
    """A glass display case: frosted white (or navy enamel on dark slides) with a brass hairline and a soft shadow."""
    sh = box(s, x, y, w, h, fill=(NAVY_DEEP if dark else WHITE), opacity=opacity if opacity is not None else (0.55 if dark else 0.78),
             line=line or (BRASS if dark else "D8C9A6"), line_w=0.9, radius=radius, objname=objname)
    if lift:
        shadow(sh, blur=14, dist=4, opacity=0.35 if dark else 0.16)
    return sh


def picture(s, path, x, y, w=None, h=None, objname=None):
    """Place a picture; give w or h (or both) in inches."""
    pic = s.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
    if objname:
        pic.name = objname
    return pic


def plate(s, x, y, w, h, label, *, size=10.5, tone="brass", color=None, spacing=2.2, font=BODY_BOLD, objname=None):
    """An engraved brass nameplate with its label in capitals (the deck's motif: section labels, numbers, badges)."""
    picture(s, assets.plate(w, h, tone=tone), x, y, w, h, objname=objname or f"Plate: {label}")
    ink = color or {"brass": BRONZE, "enamel": ENGRAVED, "bronze": ENGRAVED}[tone]
    pad = h * 0.55 if w / h > 4.5 else 0.02
    return text(s, x + pad, y, w - 2 * pad, h, [[(label, {"spacing": spacing})]], size=size, color=ink, font=font, align="c",
                anchor="m", caps=True, objname=f"Plate text: {label}")


def number(s, x, y, d, n, *, tone="brass", size=None):
    """A square post-office-box number plate."""
    picture(s, assets.plate(d, d, tone=tone, screws=False), x, y, d, d, objname=f"Number plate {n}")
    ink = {"brass": BRONZE, "enamel": ENGRAVED, "bronze": ENGRAVED}[tone]
    return text(s, x, y, d, d, [[(str(n), {})]], size=size or d * 30, color=ink, font=HEAD, bold=True, align="c", anchor="m")


def arrow(s, x1, y1, x2, y2, *, color=BRASS, width=1.75, head=True, tail=False, dash=None, elbow=False, objname=None):
    """A connector with an arrowhead at its end (inches)."""
    kind = MSO_CONNECTOR.ELBOW if elbow else MSO_CONNECTOR.STRAIGHT
    c = s.shapes.add_connector(kind, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    if objname:
        c.name = objname
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if dash:
        c.line.dash_style = dash
    ln = c.line._get_or_add_ln()  # noqa: SLF001
    if tail:
        etree.SubElement(ln, qn("a:headEnd")).attrib.update({"type": "triangle", "w": "med", "len": "med"})
    if head:
        etree.SubElement(ln, qn("a:tailEnd")).attrib.update({"type": "triangle", "w": "med", "len": "med"})
    return c


def chevron(s, x, y, w, h, *, fill=BRASS, opacity=1.0):
    """A chevron arrow shape, for 'leads to' between bands."""
    sh = box(s, x, y, w, h, fill=fill, opacity=opacity, radius=0, shape=MSO_SHAPE.CHEVRON)
    return sh


def circle(s, x, y, d, *, fill=BRASS, line=None, line_w=1.0, opacity=1.0):
    """A circle of diameter d inches at (x, y)."""
    return box(s, x, y, d, d, fill=fill, line=line, line_w=line_w, radius=0, shape=MSO_SHAPE.OVAL, opacity=opacity)


def rule(s, x, y, w, *, color=BRASS, width=1.0, opacity=1.0):
    """A thin horizontal line w inches long."""
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + w), Inches(y))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if opacity < 1:
        line_alpha(c, opacity)
    return c


# -- slide furniture -------------------------------------------------------------------------------------------------------

def header(s, kicker: str, title: str, lead: Optional[str] = None, *, dark: bool = False, title_size: float = 30, width: float = 12.1):
    """The brass section plate, the slide's title (one message), and an optional one-line lead."""
    kicker = KICKERS.get(kicker, kicker)
    plate(s, MX, 0.42, max(len(kicker) * 0.105 + 0.9, 2.2), 0.34, kicker, size=9.5)
    text(s, MX, 0.86, width, 0.75, title, size=title_size, color=WHITE if dark else NAVY, font=HEAD, anchor="t", objname="Title")
    if lead:
        text(s, MX, 1.55, width, 0.45, lead, size=14.5, color=MUTED_ON_DARK if dark else INK2, objname="Lead")


def footer(s, n: int, *, dark: bool = False) -> None:
    """Seal, deck name and an automatic slide number."""
    picture(s, assets.emblem(), MX, SH - 0.42, 0.22, 0.22, objname="Footer seal")
    text(s, MX + 0.3, SH - 0.43, 6, 0.24, f"ChallengeX Analytics  ·  {DECK_NAME}", size=8.5,
         color=MUTED_ON_DARK if dark else INK3, anchor="m", objname="Footer")
    num = text(s, SW - MX - 1.0, SH - 0.43, 1.0, 0.24, str(n), size=9, color=MUTED_ON_DARK if dark else INK3, align="r", anchor="m",
               font=BODY_BOLD, objname="Slide number")
    r = num.text_frame.paragraphs[0].runs[0]._r  # noqa: SLF001
    fld = etree.SubElement(r.getparent(), qn("a:fld"))
    fld.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
    fld.set("type", "slidenum")
    fld.append(copy.deepcopy(r.find(qn("a:rPr"))))
    etree.SubElement(fld, qn("a:t")).text = str(n)
    r.getparent().remove(r)


def screenshot(s, name: str, crop: tuple[int, int, int, int], x, y, w, *, objname=None, tone="bronze"):
    """Screenshot `name` cropped to `crop` (x, y, w, h px) in a bronze frame whose outer edge fills (x, y, w); returns its height."""
    path, (pl, pt, pr, pb) = assets.framed(name, crop, tone=tone)
    from PIL import Image
    with Image.open(path) as im:
        pw, ph = im.size
    total_w = w / (1 - pl - pr)
    total_h = total_w * ph / pw
    picture(s, path, x - total_w * pl, y - total_h * pt, total_w, total_h, objname=objname or f"Screenshot: {name}")
    return total_h * (1 - pt - pb)


def stat(s, x, y, w, value: str, label: str, *, dark=False, size=40, color=None, label_size=11.5, align="l", sub=None):
    """A big number with a small label under it."""
    text(s, x, y, w, size / 72 * 1.25, value, size=size, color=color or (ENGRAVED if dark else NAVY), font=HEAD, bold=True, align=align,
         anchor="b")
    text(s, x, y + size / 72 * 1.3, w, 0.5, label, size=label_size, color=MUTED_ON_DARK if dark else INK2, align=align)
    if sub:
        text(s, x, y + size / 72 * 1.3 + 0.32, w, 0.4, sub, size=label_size - 1.5, color=INK3, align=align, italic=True)


def flow_box(s, x, y, w, h, title, body=None, *, n=None, dark=False, title_size=13, body_size=10.5, fill=None, line=None,
             title_color=None, align="l"):
    """A step in a flow chart: a glass card with an optional number plate, a bold title and a line or two of detail."""
    if fill:
        box(s, x, y, w, h, fill=fill, line=line or BRASS, line_w=0.9, radius=0.07)
    else:
        card(s, x, y, w, h, dark=dark, line=line)
    pad = 0.12
    tx = x + pad
    dark = dark or fill in DARK_FILLS
    if n is not None:
        number(s, x + pad, y + pad, 0.38, n, size=13)
        tx = x + pad + 0.48
    tw = x + w - pad - tx
    text(s, tx, y + pad - 0.01, tw, 0.4, title, size=title_size, color=title_color or (WHITE if dark else NAVY),
         font=BODY_BOLD, anchor="t", align=align, line=1.0)
    if body:
        top = y + pad + (0.42 if n is not None else 0.34)
        text(s, x + pad, top, w - 2 * pad, h - (top - y) - 0.05, body, size=body_size,
             color="E3E8F2" if dark else INK2, align=align, line=1.05)


# -- charts ----------------------------------------------------------------------------------------------------------------

def _xml_child(parent, tag, before: Sequence[str] = (), **attrs):
    el = parent.find(qn(tag))
    if el is None:
        el = etree.Element(qn(tag))
        anchor = next((parent.find(qn(b)) for b in before if parent.find(qn(b)) is not None), None)
        (anchor.addprevious(el) if anchor is not None else parent.append(el))
    for k, v in attrs.items():
        el.set(k, str(v))
    return el


def _no_fill(sppr_parent):
    sppr = sppr_parent.find(qn("c:spPr"))
    if sppr is None:
        sppr = etree.SubElement(sppr_parent, qn("c:spPr"))
    for child in list(sppr):
        sppr.remove(child)
    etree.SubElement(sppr, qn("a:noFill"))
    ln = etree.SubElement(sppr, qn("a:ln"))
    etree.SubElement(ln, qn("a:noFill"))
    return sppr


def _base(chart, *, size=11, color=INK2, legend=False, dark=False):
    chart.font.name = BODY
    chart.font.size = Pt(size)
    chart.font.color.rgb = rgb(MUTED_ON_DARK if dark else color)
    chart.has_title = False
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(size)
        chart.legend.font.color.rgb = rgb(MUTED_ON_DARK if dark else color)
    cs = chart._chartSpace  # noqa: SLF001
    # transparent chart and plot areas, so the marble shows through
    sppr = cs.find(qn("c:spPr"))
    if sppr is None:
        sppr = etree.Element(qn("c:spPr"))
        txpr = cs.find(qn("c:txPr"))
        (txpr.addprevious(sppr) if txpr is not None else cs.append(sppr))
    for child in list(sppr):
        sppr.remove(child)
    etree.SubElement(sppr, qn("a:noFill"))
    etree.SubElement(etree.SubElement(sppr, qn("a:ln")), qn("a:noFill"))
    plot = cs.chart.plotArea
    p_sppr = plot.find(qn("c:spPr"))
    if p_sppr is None:
        p_sppr = etree.SubElement(plot, qn("c:spPr"))
    for child in list(p_sppr):
        p_sppr.remove(child)
    etree.SubElement(p_sppr, qn("a:noFill"))
    rounded = cs.find(qn("c:roundedCorners"))
    if rounded is None:
        rounded = etree.Element(qn("c:roundedCorners"))
        cs.insert(0 if cs.find(qn("c:date1904")) is None else 1, rounded)
    rounded.set("val", "0")


def _axes(chart, *, y_fmt="General", y_min=None, y_max=None, major=None, grid=True, skip=None, dark=False, size=11, y_axis=True,
          cat_labels=True):
    va, ca = chart.value_axis, chart.category_axis
    va.has_major_gridlines = grid
    if grid:
        va.major_gridlines.format.line.color.rgb = rgb("3A4A72" if dark else GRID)
        va.major_gridlines.format.line.width = Pt(0.6)
    va.format.line.fill.background()
    va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.font.size = Pt(size - 1)
    va.tick_labels.font.color.rgb = rgb(MUTED_ON_DARK if dark else INK3)
    va.tick_labels.number_format = y_fmt
    va.tick_labels.number_format_is_linked = False
    if not y_axis:
        va.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    if y_min is not None:
        va.minimum_scale = y_min
    if y_max is not None:
        va.maximum_scale = y_max
    if major:
        va.major_unit = major
    ca.format.line.color.rgb = rgb("5A6A92" if dark else LINE_STRONG)
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.tick_labels.font.size = Pt(size - 1)
    ca.tick_labels.font.color.rgb = rgb(MUTED_ON_DARK if dark else INK3)
    if not cat_labels:
        ca.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    body = ca._element.find(qn("c:txPr")).find(qn("a:bodyPr"))  # noqa: SLF001 - keep year labels level, never rotated
    body.set("rot", "0")
    body.set("vert", "horz")
    if skip:
        el = ca._element  # noqa: SLF001
        _xml_child(el, "c:tickLblSkip", before=("c:tickMarkSkip", "c:noMultiLvlLbl", "c:extLst"), val=skip)
        _xml_child(el, "c:tickMarkSkip", before=("c:noMultiLvlLbl", "c:extLst"), val=skip)


def plot_area(chart, x: float, y: float, w: float, h: float) -> None:
    """Place the plot area by hand (fractions of the chart), e.g. to leave room on the right for end-of-line labels."""
    plot = chart._chartSpace.chart.plotArea  # noqa: SLF001
    for old in plot.findall(qn("c:layout")):
        plot.remove(old)
    layout = etree.Element(qn("c:layout"))
    ml = etree.SubElement(layout, qn("c:manualLayout"))
    etree.SubElement(ml, qn("c:layoutTarget"), val="inner")
    etree.SubElement(ml, qn("c:xMode"), val="edge")
    etree.SubElement(ml, qn("c:yMode"), val="edge")
    for k, v in (("x", x), ("y", y), ("w", w), ("h", h)):
        etree.SubElement(ml, qn(f"c:{k}"), val=f"{v:.3f}")
    plot.insert(0, layout)


def _label(point, label: str, *, pos=XL_LABEL_POSITION.RIGHT, color=INK, size=11, bold=True, dy=0.0):
    """A data label with its own text; `dy` nudges it down (or up, negative) by that share of the chart's height."""
    dl = point.data_label
    dl.has_text_frame = True
    dl.text_frame.text = label
    dl.position = pos
    run = dl.text_frame.paragraphs[0].runs[0]
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = BODY_BOLD if bold else BODY
    run.font.color.rgb = rgb(color)
    if dy:
        el = dl._get_or_add_dLbl()  # noqa: SLF001
        for old in el.findall(qn("c:layout")):
            el.remove(old)
        layout = etree.Element(qn("c:layout"))
        ml = etree.SubElement(layout, qn("c:manualLayout"))
        etree.SubElement(ml, qn("c:x"), val="0")
        etree.SubElement(ml, qn("c:y"), val=f"{dy:.4f}")
        el.find(qn("c:idx")).addnext(layout)


def _cat_names(cats: Sequence, skip: Optional[int]) -> list:
    """Categories for a chart over years: 1 January of each year, so PowerPoint writes a date axis whose labels step by `skip`
    years (honoured the same way by PowerPoint and LibreOffice, and never wrapped or rotated). Anything else stays text."""
    if all(isinstance(c, int) for c in cats):
        return [date(c, 1, 1) for c in cats]
    return [str(c) for c in cats]


def _year_axis(chart, skip: Optional[int]) -> None:
    """Make a date category axis read as years, one label every `skip` years (every year when not given)."""
    ax = chart._chartSpace.chart.plotArea.find(qn("c:dateAx"))  # noqa: SLF001
    if ax is None:
        return
    chart.category_axis.tick_labels.number_format = "yyyy"
    chart.category_axis.tick_labels.number_format_is_linked = False
    for tag in ("c:baseTimeUnit", "c:majorUnit", "c:majorTimeUnit"):
        for old in ax.findall(qn(tag)):
            ax.remove(old)
    ext = ax.find(qn("c:extLst"))
    for tag, val in (("c:baseTimeUnit", "years"), ("c:majorUnit", str(skip or 1)), ("c:majorTimeUnit", "years")):
        el = etree.Element(qn(tag), val=val)
        if ext is not None:
            ext.addprevious(el)
        else:
            ax.append(el)


def line_chart(s, x, y, w, h, cats: Sequence, series: Sequence[dict], *, y_fmt="General", y_min=None, y_max=None, major=None,
               legend=False, skip=None, size=11, dark=False, span=True, labels="end", label_fmt=None, objname=None, y_axis=True,
               plot=None):
    """A native line chart. Each series: {"name", "values" (None for gaps), "color", "width"=2.25, "dash"=None, "label"=True}.
    End labels (the last value and the series name) stand in for a legend."""
    data = CategoryChartData()
    data.categories = _cat_names(cats, skip)
    for ser in series:
        data.add_series(ser["name"], [None if v is None else float(v) for v in ser["values"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE, Inches(x), Inches(y), Inches(w), Inches(h), data)
    if objname:
        gf.name = objname
    ch = gf.chart
    _base(ch, size=size, legend=legend, dark=dark)
    _axes(ch, y_fmt=y_fmt, y_min=y_min, y_max=y_max, major=major, dark=dark, size=size, y_axis=y_axis)
    _year_axis(ch, skip)
    if plot:
        plot_area(ch, *plot)
    plot = ch.plots[0]
    if span:
        cs = ch._chartSpace  # noqa: SLF001
        _xml_child(cs.chart, "c:dispBlanksAs", before=("c:showDLblsOverMax", "c:extLst"), val="span")
    fmt = label_fmt or (lambda v: f"{v:,.0f}")
    for ser, spec in zip(plot.series, series):
        ser.smooth = False
        ser.format.line.color.rgb = rgb(spec["color"])
        ser.format.line.width = Pt(spec.get("width", 2.25))
        if spec.get("dash"):
            ser.format.line.dash_style = spec["dash"]
        ser.marker.style = None
        from pptx.enum.chart import XL_MARKER_STYLE
        ser.marker.style = XL_MARKER_STYLE.NONE
        vals = spec["values"]
        idx = [i for i, v in enumerate(vals) if v is not None]
        if not idx or not spec.get("label", True) or labels is None:
            continue
        last, first = idx[-1], idx[0]
        if labels in ("end", "both"):
            _label(ser.points[last], spec.get("end_text") or f"{fmt(vals[last])}  {spec.get('short', spec['name'])}",
                   color=spec.get("label_color", spec["color"]), size=size, pos=spec.get("end_pos", XL_LABEL_POSITION.RIGHT),
                   dy=spec.get("end_dy", 0.0))
        if labels in ("start", "both"):
            _label(ser.points[first], spec.get("start_text") or fmt(vals[first]), color=spec.get("label_color", spec["color"]),
                   size=size - 1, pos=spec.get("start_pos", XL_LABEL_POSITION.LEFT), bold=False)
    return ch


def band_chart(s, x, y, w, h, cats: Sequence, history: Sequence, forecast: Sequence, lower: Sequence, upper: Sequence, *,
               y_fmt="General", y_min=None, y_max=None, major=None, skip=None, size=11, hist_color=NAVY, fc_color=BRASS,
               band_color=BRASS_LIGHT, band_opacity=0.45, objname=None, names=("Reported", "Forecast"), plot=None):
    """History as a line, the forecast as a dashed line, and its likely range as a shaded band: a native combo chart (a
    stacked area for the band plus a line chart on the same axes), so it stays editable in PowerPoint."""
    data = CategoryChartData()
    data.categories = _cat_names(cats, skip)
    lo = [None if v is None else float(v) for v in lower]
    band = [None if (a is None or b is None) else float(b) - float(a) for a, b in zip(lower, upper)]
    data.add_series("Range low", [0.0 if v is None else v for v in lo])
    data.add_series("Likely range (80%)", [0.0 if v is None else v for v in band])
    data.add_series(names[0], [None if v is None else float(v) for v in history])
    data.add_series(names[1], [None if v is None else float(v) for v in forecast])
    gf = s.shapes.add_chart(XL_CHART_TYPE.AREA_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), data)
    if objname:
        gf.name = objname
    ch = gf.chart
    _base(ch, size=size)
    _axes(ch, y_fmt=y_fmt, y_min=y_min, y_max=y_max, major=major, size=size)
    _year_axis(ch, skip)
    if plot:
        plot_area(ch, *plot)
    plot_el = ch._chartSpace.chart.plotArea  # noqa: SLF001
    area = plot_el.find(qn("c:areaChart"))
    sers = area.findall(qn("c:ser"))
    # the band: low part invisible, range part shaded
    _no_fill(sers[0])
    sp = sers[1].find(qn("c:spPr"))
    if sp is None:
        sp = etree.Element(qn("c:spPr"))
        sers[1].find(qn("c:tx")).addnext(sp)
    for c in list(sp):
        sp.remove(c)
    sf = etree.SubElement(sp, qn("a:solidFill"))
    clr = etree.SubElement(sf, qn("a:srgbClr"), val=band_color)
    etree.SubElement(clr, qn("a:alpha"), val=str(int(band_opacity * 100000)))
    etree.SubElement(etree.SubElement(sp, qn("a:ln")), qn("a:noFill"))
    # move the last two series into a line chart on the same axes
    line_el = etree.Element(qn("c:lineChart"))
    etree.SubElement(line_el, qn("c:grouping"), val="standard")
    etree.SubElement(line_el, qn("c:varyColors"), val="0")
    for ser, colour, dash in ((sers[2], hist_color, None), (sers[3], fc_color, "dash")):
        area.remove(ser)
        sp = ser.find(qn("c:spPr"))
        if sp is None:
            sp = etree.Element(qn("c:spPr"))
            ser.find(qn("c:tx")).addnext(sp)
        for c in list(sp):
            sp.remove(c)
        ln = etree.SubElement(sp, qn("a:ln"), w=str(int(Pt(2.75))), cap="rnd")
        etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr"), val=colour)
        if dash:
            etree.SubElement(ln, qn("a:prstDash"), val="dash")
        etree.SubElement(ln, qn("a:round"))
        marker = etree.Element(qn("c:marker"))
        etree.SubElement(marker, qn("c:symbol"), val="none")
        sp.addnext(marker)
        etree.SubElement(ser, qn("c:smooth"), val="0")
        line_el.append(ser)
    etree.SubElement(line_el, qn("c:marker"), val="1")
    for ax in area.findall(qn("c:axId")):
        etree.SubElement(line_el, qn("c:axId"), val=ax.get("val"))
    area.addnext(line_el)
    _xml_child(ch._chartSpace.chart, "c:dispBlanksAs", before=("c:showDLblsOverMax", "c:extLst"), val="gap")  # noqa: SLF001
    return ch


def bar_chart(s, x, y, w, h, cats: Sequence, values: Sequence[float], *, horizontal=True, colors=None, color=NAVY, fmt="General",
              label_fmt=None, gap=55, size=11, y_max=None, objname=None, dark=False, labels=True, series_name="Value", grid=False,
              cat_size=None, texts: Optional[Sequence[str]] = None):
    """A one-series bar (or column) chart with values (or `texts`) printed on the bars and no legend."""
    data = CategoryChartData()
    data.categories = list(cats)
    data.add_series(series_name, [float(v) for v in values])
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data)
    if objname:
        gf.name = objname
    ch = gf.chart
    _base(ch, size=size, dark=dark)
    _axes(ch, y_fmt=fmt, grid=grid, size=size, dark=dark, y_max=y_max, y_min=0, y_axis=not horizontal and grid)
    if horizontal:
        ch.value_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        ch.category_axis.reverse_order = True
        ch.category_axis.format.line.fill.background()
    if cat_size:
        ch.category_axis.tick_labels.font.size = Pt(cat_size)
    plot = ch.plots[0]
    plot.gap_width = gap
    ser = plot.series[0]
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = rgb(color)
    if colors:
        for i, c in enumerate(colors):
            pt = ser.points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = rgb(c)
    if labels:
        f = label_fmt or (lambda v: f"{v:,.0f}")
        for i, v in enumerate(values):
            _label(ser.points[i], texts[i] if texts else f(v), pos=XL_LABEL_POSITION.OUTSIDE_END, color=MUTED_ON_DARK if dark else INK, size=size - 0.5)
    return ch


def doughnut(s, x, y, d, values: Sequence[float], colors: Sequence[str], *, hole=66, cats=None, objname=None):
    """A native doughnut (no labels: the slide labels it)."""
    data = CategoryChartData()
    data.categories = list(cats or [str(i) for i in range(len(values))])
    data.add_series("Share", [float(v) for v in values])
    gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(x), Inches(y), Inches(d), Inches(d), data)
    if objname:
        gf.name = objname
    ch = gf.chart
    _base(ch)
    plot = ch.plots[0]
    ser = plot.series[0]
    for i, c in enumerate(colors):
        pt = ser.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(c)
        pt.format.line.color.rgb = rgb(WHITE)
        pt.format.line.width = Pt(1.5)
    dn = ch._chartSpace.chart.plotArea.find(qn("c:doughnutChart"))  # noqa: SLF001
    _xml_child(dn, "c:firstSliceAng", before=("c:holeSize", "c:extLst"), val=0)
    _xml_child(dn, "c:holeSize", before=("c:extLst",), val=hole)
    return ch


def stacked_area(s, x, y, w, h, cats, series: Sequence[dict], *, y_fmt="General", skip=None, size=11, y_max=None, major=None, objname=None):
    """A native stacked area chart (series: {"name", "values", "color"})."""
    data = CategoryChartData()
    data.categories = _cat_names(cats, skip)
    for ser in series:
        data.add_series(ser["name"], [0.0 if v is None else float(v) for v in ser["values"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.AREA_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), data)
    if objname:
        gf.name = objname
    ch = gf.chart
    _base(ch, size=size)
    _axes(ch, y_fmt=y_fmt, size=size, y_max=y_max, major=major)
    _year_axis(ch, skip)
    for ser, spec in zip(ch.plots[0].series, series):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = rgb(spec["color"])
        ser.format.line.color.rgb = rgb(WHITE)
        ser.format.line.width = Pt(0.75)
    return ch


def table(s, x, y, w, h, rows: Sequence[Sequence[str]], *, col_w: Sequence[float] = (), header_fill=NAVY, header_color=WHITE,
          size=10, body_fill=WHITE, body_opacity=None, zebra="F3F0E8", font=BODY, header_font=BODY_BOLD, align=None, objname=None,
          row_h=None, colors: Optional[dict] = None, bold_first_col=False):
    """A native table: navy header, quiet zebra rows. `colors` maps (row, col) to a text colour."""
    nr, nc = len(rows), len(rows[0])
    gf = s.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(h))
    if objname:
        gf.name = objname
    tbl = gf.table
    tblPr = tbl._tbl.tblPr  # noqa: SLF001
    tblPr.set("firstRow", "1")
    tblPr.set("bandRow", "0")
    style = tblPr.find(qn("a:tableStyleId"))
    if style is None:
        style = etree.SubElement(tblPr, qn("a:tableStyleId"))
    style.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # "No Style, Table Grid": the cells are styled below
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r in range(nr):
        if row_h:
            tbl.rows[r].height = Inches(row_h)
        for c in range(nc):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.07)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(header_fill if r == 0 else (zebra if (zebra and r % 2 == 0) else body_fill))
            tf = cell.text_frame
            tf.word_wrap = True
            tf.text = str(rows[r][c])
            p = tf.paragraphs[0]
            a = (align[c] if align else ("l" if c == 0 else "c"))
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[a]
            for run in p.runs:
                run.font.size = Pt(size)
                run.font.name = header_font if (r == 0 or (bold_first_col and c == 0)) else font
                run.font.color.rgb = rgb(header_color if r == 0 else (colors or {}).get((r, c), INK))
            _cell_borders(cell, LINE_STRONG if r else header_fill)
    return tbl


def _cell_borders(cell, colour: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()  # noqa: SLF001
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        for old in tcPr.findall(qn(tag)):
            tcPr.remove(old)
    fill = tcPr.find(qn("a:solidFill"))
    for tag, show in (("a:lnL", False), ("a:lnR", False), ("a:lnT", False), ("a:lnB", True)):
        ln = etree.Element(qn(tag), w=str(int(Pt(0.6))) if show else "0")
        if show:
            etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr"), val=colour)
        else:
            etree.SubElement(ln, qn("a:noFill"))
        (fill.addprevious(ln) if fill is not None else tcPr.append(ln))


def years_axis(series_years: Iterable[Sequence[int]], lo: Optional[int] = None, hi: Optional[int] = None) -> list[int]:
    """Every year from the earliest to the latest in the given series (optionally clipped to lo..hi)."""
    allyears = sorted({y for ys in series_years for y in ys})
    return list(range(lo if lo is not None else allyears[0], (hi if hi is not None else allyears[-1]) + 1))


def on_axis(cats: Sequence[int], years: Sequence[int], values: Sequence[float]) -> list[Optional[float]]:
    """Values placed on a years axis: None where a series has no value for that year."""
    lookup = dict(zip(years, values))
    return [lookup.get(c) for c in cats]
