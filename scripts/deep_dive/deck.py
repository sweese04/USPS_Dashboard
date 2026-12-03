"""The deck being built: slide numbering, PowerPoint sections, and the section dividers every part opens with."""
from __future__ import annotations

import uuid

from lxml import etree
from pptx.oxml.ns import qn

from . import style as st

P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"

# The eight parts: roman numeral, title, minutes in a ~60-minute talk.
PARTS = [
    ("I", "The problem & the data", 5), ("II", "What it's built on", 6), ("III", "How it was built", 7),
    ("IV", "The PDF pipeline", 9), ("V", "What the dashboard explains", 13), ("VI", "The AI", 10),
    ("VII", "Governance & security", 5), ("VIII", "Wrap-up & demo", 5),
]


class Ctx:
    """Holds the presentation, the gathered numbers, the running slide number and the sections."""

    def __init__(self, prs, data: dict):
        self.prs, self.d, self.n = prs, data, 0
        self.sections: list[tuple[str, list]] = []

    def section(self, title: str) -> None:
        """Start a PowerPoint section; the slides that follow join it."""
        self.sections.append((title, []))

    def new(self, kind: str = "light", *, footer: bool = True):
        """Add the next slide ('light' marble or 'dark' navy), numbered, in the current section, with the footer."""
        s = st.slide(self.prs, kind)
        self.n += 1
        if self.sections:
            self.sections[-1][1].append(s)
        if footer:
            st.footer(s, self.n, dark=kind == "dark")
        return s

    def write_sections(self) -> None:
        """PowerPoint sections (the slide sorter's groups), one per part."""
        pres = self.prs.part._element  # noqa: SLF001
        ext_lst = pres.find(qn("p:extLst"))
        if ext_lst is None:
            ext_lst = etree.SubElement(pres, qn("p:extLst"))
        ext = etree.SubElement(ext_lst, qn("p:ext"), uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}")
        lst = etree.SubElement(ext, f"{{{P14}}}sectionLst", nsmap={"p14": P14})
        for title, slides in self.sections:
            sec = etree.SubElement(lst, f"{{{P14}}}section", name=title, id="{" + str(uuid.uuid4()).upper() + "}")
            ids = etree.SubElement(sec, f"{{{P14}}}sldIdLst")
            for s in slides:
                etree.SubElement(ids, f"{{{P14}}}sldId", id=str(s.slide_id))


def divider(ctx: Ctx, numeral: str, title: str, promise: str, items: list[str], notes: str) -> None:
    """A part's opening slide: a large brass numeral, the part's title and promise, and what it covers."""
    ctx.section(f"{numeral}. {title}")
    s = ctx.new("dark")
    st.text(s, 0.35, 1.0, 4.6, 4.6, [[(numeral, {"alpha": 0.92})]], size=150 if len(numeral) < 4 else 118, color=st.ENGRAVED,
            font=st.HEAD, align="c", anchor="m", objname="Part numeral")
    st.box(s, 5.05, 1.55, 0.03, 4.4, fill=st.BRASS, radius=0)
    st.plate(s, 5.5, 1.55, 2.0, 0.34, f"Part {numeral}", size=9.5)
    st.text(s, 5.5, 2.05, 7.3, 1.0, title, size=40, color=st.WHITE, font=st.HEAD, objname="Title")
    st.text(s, 5.5, 3.05, 7.2, 0.9, promise, size=17, color=st.MUTED_ON_DARK, line=1.12)
    st.text(s, 5.5, 4.1, 7.2, 0.3, "In this part", size=10, color=st.BRASS_LIGHT, font=st.BODY_BOLD, caps=True, spacing=2)
    cols = 2 if len(items) > 4 else 1
    per = (len(items) + cols - 1) // cols
    for c in range(cols):
        chunk = items[c * per:(c + 1) * per]
        st.text(s, 5.5 + c * 3.7, 4.45, 3.6 if cols == 2 else 7.2, 1.6,
                [{"runs": it, "bullet": "◆", "after": 4, "bullet_color": st.BRASS} for it in chunk], size=13, color=st.WHITE)
    mins = next((m for n, t, m in PARTS if n == numeral), None)
    if mins:
        st.text(s, 5.5, 6.3, 7, 0.3, f"About {mins} minutes", size=10.5, color=st.MUTED_ON_DARK, italic=True)
    st.notes(s, notes)
