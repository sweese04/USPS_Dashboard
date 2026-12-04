"""Build "ChallengeX - Complete Guide.pdf": everything about the dashboard in one PDF with a linked table of contents.

    .venv/Scripts/python.exe scripts/build_complete_guide.py            # writes the PDF in the repo root
    .venv/Scripts/python.exe scripts/build_complete_guide.py --html     # only the HTML (screenshots/guide/build/guide.html)

The words are in scripts/guide/*.md, in a small markup this script turns into HTML:

    # Part title {#id}          a part: starts a new page, numbered I, II, ... and listed in the contents
    ## Section title            a section: numbered 1.1, 1.2, ... and listed in the contents
    ### Sub-heading             in the PDF's bookmarks, not the contents
    - item / 1. item            lists;  | a | b |  tables (second line |---|);  > text  a note;  >! text  a caution
    ![Caption](path x,y,w,h w=N) a screenshot, cropped to the box (pixels), from the repo root; w=N: N% of the text width
    ?? Question                 a numbered question; the paragraphs after it are its answer
    @toc / @slides              the table of contents / every Technical Deep Dive slide with its speaker notes
    **bold**, *italic*, `code`, [text](#id)

Headless Chrome prints the HTML twice: the first print finds the page each heading landed on (invisible markers, read back
with pypdfium2), the second fills those page numbers into the contents and drops the markers. Chrome also writes the PDF's
bookmarks from the headings. Screenshots and slides are cropped and saved as JPEGs under screenshots/guide/build/img/.
"""
from __future__ import annotations

import base64
import html
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from PIL import Image  # noqa: E402

from utils.chrome_pdf import find_browser  # noqa: E402

CONTENT = ROOT / "scripts" / "guide"
BUILD = ROOT / "screenshots" / "guide" / "build"
IMG = BUILD / "img"
DECK = ROOT / "ChallengeX - Technical Deep Dive.pptx"
RENDERS = ROOT / "screenshots" / "deck" / "render"
OUT = ROOT / "ChallengeX - Complete Guide.pdf"
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


# ---------------------------------------------------------------- inline markup

def inline(text: str) -> str:
    """Escape a line and apply **bold**, *italic*, `code` and [links](#id)."""
    out, codes = html.escape(text, quote=False), []

    def keep(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"
    out = re.sub(r"`([^`]+)`", keep, out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", out)
    out = re.sub(r"\[([^\]]+)\]\((#[\w-]+)\)", r'<a href="\2">\1</a>', out)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", out)


def slug(text: str) -> str:
    """An id from a heading."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


# ---------------------------------------------------------------- images

def picture(src: str, box: str | None, width: int = 1400) -> str:
    """Crop a screenshot to `box` (x,y,w,h pixels), shrink it to `width`, save a JPEG; return its path relative to the HTML."""
    path = ROOT / src
    im = Image.open(path).convert("RGB")
    if box:
        x, y, w, h = (int(v) for v in box.split(","))
        im = im.crop((x, y, min(x + w, im.width), min(y + h, im.height)))
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    name = f"{path.stem}_{(box or 'full').replace(',', '-')}.jpg"
    IMG.mkdir(parents=True, exist_ok=True)
    im.save(IMG / name, quality=86, optimize=True)
    return f"img/{name}"


# ---------------------------------------------------------------- the slides

def slides() -> list[dict]:
    """Each Technical Deep Dive slide: its number, a title, the rendered image and its speaker notes (paragraphs)."""
    from pptx import Presentation
    out = []
    for i, s in enumerate(Presentation(DECK).slides, 1):
        texts = []
        for sh in s.shapes:
            if sh.has_text_frame:
                t = " ".join(p.text for p in sh.text_frame.paragraphs if p.text.strip()).strip()
                if t and not sh.name.startswith(("Footer", "Slide number", "Plate")):
                    texts.append(t)
        title = texts[0] if texts else f"Slide {i}"
        if title in ROMAN and len(texts) > 1:
            title = f"Part {title}: {texts[1]}"
        raw = s.notes_slide.notes_text_frame.text.replace("\r", "\n").replace("\x0b", "\n")
        notes = [" ".join(p.split()) for p in re.split(r"\n\s*\n", raw) if p.strip()]  # single breaks are wraps, not paragraphs
        out.append({"n": i, "title": title, "img": picture(str((RENDERS / f"slide-{i:02d}.png").relative_to(ROOT)), None, 1600),
                    "notes": notes})
    return out


# ---------------------------------------------------------------- block markup

class Doc:
    """Turns the markup into HTML, numbering parts, sections and questions and collecting the contents."""

    def __init__(self):
        self.toc: list[tuple[int, str, str, str]] = []  # (level, number, title, id)
        self.part = 0
        self.section = 0
        self.question = 0
        self.ids: set[str] = set()
        self.marks: list[str] = []  # heading ids in document order, for the page finder

    def _id(self, wanted: str) -> str:
        """A unique element id, numbering repeats."""
        base, n = wanted, 2
        while wanted in self.ids:
            wanted, n = f"{base}-{n}", n + 1
        self.ids.add(wanted)
        return wanted

    def _mark(self, hid: str) -> str:
        """An invisible marker the page finder reads back from the first print."""
        self.marks.append(hid)
        return f'<span class="mk">@@{len(self.marks) - 1}@@</span>'

    def heading(self, level: int, text: str) -> str:
        """A part (level 1, new page), a numbered section (level 2) or a sub-heading; optional {#id} at the end."""
        m = re.match(r"(.*?)\s*\{#([\w-]+)\}\s*$", text)
        title, hid = (m.group(1), m.group(2)) if m else (text, None)
        if level == 1:
            self.part, self.section = self.part + 1, 0
            hid = self._id(hid or slug(title))
            num = ROMAN[self.part - 1]
            self.toc.append((1, num, title, hid))
            return (f'<section class="part" id="{hid}">{self._mark(hid)}<div class="part-no">Part {num}</div>'
                    f'<h1>{inline(title)}</h1><div class="part-rule"></div>')
        if level == 2:
            self.section += 1
            num = f"{self.part}.{self.section}"
            hid = self._id(hid or f"s{num.replace('.', '-')}-{slug(title)}")
            self.toc.append((2, num, title, hid))
            return f'<h2 id="{hid}">{self._mark(hid)}<span class="num">{num}</span> {inline(title)}</h2>'
        hid = self._id(hid or slug(title))
        return f'<h{level} id="{hid}">{inline(title)}</h{level}>'

    def table(self, rows: list[str]) -> str:
        """A pipe table: header row, separator, body rows."""
        cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
        head, body = cells[0], [r for r in cells[2:]]
        cls = ' class="matrix"' if any(c in ("●", "") for r in body for c in r[1:]) and len(head) > 4 else ""
        out = [f"<table{cls}><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
        out += ["<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body]
        return "\n".join(out) + "</tbody></table>"

    def render(self, text: str, slide_list: list[dict]) -> str:
        """One markup file as HTML."""
        out, lines, i = [], text.splitlines(), 0
        para: list[str] = []
        in_q = False

        def flush():
            if para:
                out.append(f"<p>{inline(' '.join(para))}</p>")
                para.clear()

        def close_q():
            nonlocal in_q
            if in_q:
                out.append("</div>")
                in_q = False

        while i < len(lines):
            line = lines[i].rstrip()
            s = line.strip()
            if not s:
                flush()
                i += 1
                continue
            if s.startswith("```"):
                flush()
                code, i = [], i + 1
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    code.append(html.escape(lines[i].rstrip(), quote=False))
                    i += 1
                out.append("<pre>" + "\n".join(code) + "</pre>")
                i += 1
                continue
            if s.startswith("<!--"):
                while "-->" not in lines[i]:
                    i += 1
                i += 1
                continue
            if m := re.match(r"(#{1,4}) (.*)", s):
                flush()
                close_q()
                out.append(self.heading(len(m.group(1)), m.group(2)))
                i += 1
                continue
            if s == "@toc":
                flush()
                out.append("@@TOC@@")
                i += 1
                continue
            if s == "@slides":
                flush()
                close_q()
                out.append(self.slide_pages(slide_list))
                i += 1
                continue
            if s.startswith("?? "):
                flush()
                close_q()
                self.question += 1
                out.append(f'<div class="qa"><div class="q"><span class="qn">Q{self.question}</span>{inline(s[3:])}</div>')
                in_q = True
                i += 1
                continue
            if m := re.match(r"!\[(.*?)\]\((\S+)(?:\s+([\d,]+))?(?:\s+w=(\d+))?\)", s):
                flush()
                src = picture(m.group(2), m.group(3))
                cap = f"<figcaption>{inline(m.group(1))}</figcaption>" if m.group(1) else ""
                style = f' style="width:{m.group(4)}%"' if m.group(4) else ""
                out.append(f'<figure{style}><img src="{src}" alt="{html.escape(m.group(1))}">{cap}</figure>')
                i += 1
                continue
            if s.startswith("|"):
                flush()
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append(lines[i])
                    i += 1
                out.append(self.table(rows))
                continue
            if s.startswith((">! ", "> ")):
                flush()
                tone = "caution" if s.startswith(">!") else "note"
                body = []
                while i < len(lines) and lines[i].strip().startswith(">"):
                    body.append(re.sub(r"^>!?\s?", "", lines[i].strip()))
                    i += 1
                out.append(f'<div class="callout {tone}">' + "".join(f"<p>{inline(b)}</p>" for b in " ".join(body).split(" // ")) + "</div>")
                continue
            if re.match(r"(- |\d+\. )", s):
                flush()
                tag = "ol" if s[0].isdigit() else "ul"
                items = []
                while i < len(lines) and (re.match(r"\s*(- |\d+\. )", lines[i]) or (lines[i].startswith("  ") and lines[i].strip())):
                    t = lines[i].strip()
                    if re.match(r"(- |\d+\. )", t):
                        items.append(re.sub(r"^(- |\d+\. )", "", t))
                    else:
                        items[-1] += " " + t
                    i += 1
                out.append(f"<{tag}>" + "".join(f"<li>{inline(t)}</li>" for t in items) + f"</{tag}>")
                continue
            if s.startswith("<"):
                flush()
                out.append(s)
                i += 1
                continue
            para.append(s)
            i += 1
        flush()
        close_q()
        return "\n".join(out)

    def slide_pages(self, slide_list: list[dict]) -> str:
        """Every deck slide on its own page: number, title, image, speaker notes."""
        out = []
        for s in slide_list:
            hid = self._id(f"slide-{s['n']}")
            notes = "".join(f"<p>{inline(p)}</p>" for p in s["notes"])
            out.append(f'<div class="slide" id="{hid}"><h3 class="slide-title"><span class="slide-no">Slide {s["n"]} of {len(slide_list)}</span>'
                       f'{inline(s["title"])}</h3><img class="slide-img" src="{s["img"]}" alt="Slide {s["n"]}">'
                       f'<div class="notes-label">Speaker notes</div><div class="notes">{notes}</div></div>')
        return "\n".join(out)

    def toc_html(self, pages: dict[str, int] | None) -> str:
        """The linked contents; page numbers once known (placeholders of the same width before)."""
        rows = []
        for level, num, title, hid in self.toc:
            page = str(pages.get(hid, "")) if pages else "000"
            cls = "t1" if level == 1 else "t2"
            label = f"Part {num}" if level == 1 else num
            rows.append(f'<a class="{cls}" href="#{hid}"><span class="tn">{label}</span><span class="tt">{inline(title)}</span>'
                        f'<span class="dots"></span><span class="tp">{page}</span></a>')
        return '<nav class="toc">' + "\n".join(rows) + "</nav>"


# ---------------------------------------------------------------- page

def page(body: str, marks: bool) -> str:
    """The whole HTML document; the heading markers are hidden on the final print."""
    fonts = Path("../../../dashboard/assets/fonts/fonts.css").as_posix()
    hide = "" if marks else ".mk{display:none}"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>ChallengeX Analytics: The Complete Guide</title>
<link rel="stylesheet" href="{fonts}"><link rel="stylesheet" href="guide.css"><style>{hide}</style></head><body>
{body}
</body></html>"""


def cover() -> str:
    """The navy cover with the seal, title and headline numbers."""
    emblem = (ROOT / "dashboard" / "assets" / "brand" / "emblem.svg").read_text(encoding="utf-8")
    emblem = re.sub(r"<!--.*?-->", "", emblem, flags=re.S)
    emblem = re.sub(r'(<g id="s">.*?</g>)', r"<defs>\1</defs>", emblem, count=1)  # the star template, not a star at 0,0
    return f"""<section class="cover">
<div class="cover-frame">
<div class="cover-seal">{emblem}</div>
<div class="cover-kicker">The Complete Guide</div>
<div class="cover-title">ChallengeX Analytics</div>
<div class="cover-sub">Four decades of household mail, made explorable</div>
<div class="cover-rule"></div>
<div class="cover-list">What it is &middot; How to use every page &middot; How everything works &middot; How it was built<br>
The full Technical Deep Dive, slide by slide &middot; Hundreds of questions, answered</div>
<div class="cover-stats">
<div><b>23</b><span>annual reports</span></div><div><b>332,000</b><span>printed numbers</span></div>
<div><b>46,612</b><span>series scored</span></div><div><b>33</b><span>AI tools</span></div><div><b>452</b><span>tests</span></div></div>
<div class="cover-foot">The USPS Household Diary Study, 1987&ndash;2025<br>Code Indigo &middot; Seth Weese &middot; Mentor: Jay Lee &middot;
George Mason University, Challenge X<br><span>Data version 2 &middot; December 2026</span></div>
</div></section>"""


# ---------------------------------------------------------------- printing

def print_pdf(html_path: Path) -> bytes:
    """Print the HTML with headless Chrome over DevTools: Letter, backgrounds, bookmarks from the headings."""
    from screenshots import DevTools
    profile = tempfile.mkdtemp(prefix="cx-guide-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--remote-debugging-port=9334",
                             "--allow-file-access-from-files", f"--user-data-dir={profile}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9334/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Page.enable")
        tools.send("Page.navigate", url=html_path.resolve().as_uri())
        for _ in range(120):
            time.sleep(0.5)
            ready = tools.send("Runtime.evaluate", expression="document.readyState === 'complete' && document.fonts.status === 'loaded' && "
                               "[...document.images].every(i => i.complete)", returnByValue=True)
            if ready.get("result", {}).get("value"):
                break
        time.sleep(1)
        res = tools.send("Page.printToPDF", printBackground=True, preferCSSPageSize=True, generateDocumentOutline=True,
                         generateTaggedPDF=True, displayHeaderFooter=False)
        if "data" not in res:
            raise RuntimeError(f"Chrome didn't print: {res}")
        return base64.b64decode(res["data"])
    finally:
        proc.kill()


def find_pages(pdf: bytes, count: int) -> dict[int, int]:
    """The 1-based page each @@n@@ marker is on."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    found = {}
    for p in range(len(doc)):
        text = doc[p].get_textpage().get_text_range()
        for m in re.finditer(r"@@(\d+)@@", text):
            found.setdefault(int(m.group(1)), p + 1)
    missing = [n for n in range(count) if n not in found]
    if missing:
        print(f"warning: {len(missing)} headings not found on any page: {missing[:10]}")
    return found


def build(html_only: bool = False) -> None:
    """Write the HTML and, unless html_only, print it twice and save the PDF."""
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "guide.css").write_text((CONTENT / "guide.css").read_text(encoding="utf-8"), encoding="utf-8")
    doc = Doc()
    slide_list = slides()
    parts = [doc.render((f).read_text(encoding="utf-8"), slide_list) for f in sorted(CONTENT.glob("*.md"))]
    body = cover() + "\n".join(parts)
    html_path = BUILD / "guide.html"

    def write(pages, marks):
        html_path.write_text(page(body.replace("@@TOC@@", doc.toc_html(pages)), marks), encoding="utf-8")

    write(None, True)
    print(f"{len(doc.toc)} contents entries, {doc.question} questions, {len(slide_list)} slides")
    if html_only:
        return
    first = print_pdf(html_path)
    where = find_pages(first, len(doc.marks))
    pages = {hid: where[n] for n, hid in enumerate(doc.marks) if n in where}
    write(pages, False)
    pdf = print_pdf(html_path)
    OUT.write_bytes(pdf)
    import pypdfium2 as pdfium
    print(f"wrote {OUT} ({len(pdf) / 1e6:.1f} MB, {len(pdfium.PdfDocument(pdf))} pages)")


if __name__ == "__main__":
    build("--html" in sys.argv)
