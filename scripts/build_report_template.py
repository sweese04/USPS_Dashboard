"""Build the report templates people download from the Report Library, and prove they extract cleanly.

    .venv/Scripts/python.exe scripts/build_report_template.py

Writes to dashboard/static/templates/:

- HDS-report-template.docx   a Word report (opens in Word, Google Docs and LibreOffice): title and summary placeholders,
                             a first page with the rules (models/report_template.RULES), and example tables laid out the
                             way the extraction reads them: caption, units in brackets, borders on every cell, a header
                             row with years, a group row, a Source/Note line, one table per page.
- HDS-tables-template.xlsx   the same rules for reports that are mostly tables: one table per sheet.
- HDS-report-example.pdf     the Word template exported to PDF, so people can see what a finished report looks like.

Then it checks the format end to end: it converts both templates to PDF with LibreOffice (found automatically, or set
SOFFICE) and runs the real extraction (models/report_template.check_pdf) on them, failing unless every example table is
found with its units, groups and values. Re-run it after changing the rules or the examples; the results are committed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.report_template import RULES, check_pdf  # noqa: E402

OUT = ROOT / "dashboard" / "static" / "templates"
DOCX, XLSX, EXAMPLE = OUT / "HDS-report-template.docx", OUT / "HDS-tables-template.xlsx", OUT / "HDS-report-example.pdf"

# The example tables both templates carry. A row with no values is a group heading for the rows under it.
TABLES = [
    {"number": "1.1", "title": "Mail Received by Households", "units": "Billions of Pieces",
     "columns": ["Mail class", "2023", "2024", "2025"],
     "rows": [("First-Class Mail", ["46.0", "44.8", "43.1"]), ("Marketing Mail", ["58.1", "56.0", "54.2"]),
              ("Periodicals", ["4.4", "4.2", "4.0"]), ("Packages", ["7.1", "7.4", "7.8"])],
     "note": "Source: [Where these numbers come from, e.g. the 2025 household diary sample]."},
    {"number": "2.1", "title": "How Households Pay Their Bills", "units": "Percent of Bills Paid",
     "columns": ["Method", "2024", "2025"],
     "rows": [("Paper", None), ("Check by mail", ["21%", "19%"]), ("Cash or money order", ["4%", "4%"]),
              ("Electronic", None), ("Online banking", ["38%", "40%"]), ("Automatic deduction", ["31%", "32%"])],
     "note": "Note: [Anything a reader should know, e.g. percentages may not add to 100 because of rounding]."},
]
EXPECTED = {"Table 1.1": ("Billions of Pieces", 12), "Table 2.1": ("Percent of Bills Paid", 8)}

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# --- Word -----------------------------------------------------------------------------------------------------------


def _run(text: str, bold: bool = False, italic: bool = False) -> str:
    props = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
    return f'<w:r>{f"<w:rPr>{props}</w:rPr>" if props else ""}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _p(text: str = "", style: str = "", bold: bool = False, italic: bool = False, keep_next: bool = False) -> str:
    props = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep_next else "")
    return f'<w:p>{f"<w:pPr>{props}</w:pPr>" if props else ""}{_run(text, bold, italic) if text else ""}</w:p>'


PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
BORDER = '<w:{side} w:val="single" w:sz="6" w:space="0" w:color="404040"/>'


def _table(t: dict) -> str:
    n = len(t["columns"])
    first, other = 3600, int((9360 - 3600) / max(n - 1, 1))
    widths = [first] + [other] * (n - 1)
    borders = "".join(BORDER.format(side=s) for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    xml = [f'<w:tbl><w:tblPr><w:tblStyle w:val="HDSTable"/><w:tblW w:w="9360" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders>'
           '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar>'
           '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>',
           "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"]

    def row(cells, header=False, group=False):
        """One table row: a header row repeats on every page; a group row's name is bold and its other cells empty."""
        props = "<w:cantSplit/>" + ("<w:tblHeader/>" if header else "")
        out = [f"<w:tr><w:trPr>{props}</w:trPr>"]
        for i, (text, width) in enumerate(zip(cells, widths)):
            align = '<w:jc w:val="right"/>' if i and not header else ""
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="E7EBF3"/>' if header else ""
            out.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
                       f'<w:p><w:pPr><w:spacing w:before="40" w:after="40"/>{align}</w:pPr>{_run(text, bold=header or group) if text else ""}</w:p></w:tc>')
        out.append("</w:tr>")
        return "".join(out)

    xml.append(row(t["columns"], header=True))
    for label, values in t["rows"]:
        xml.append(row([label] + ([""] * (n - 1) if values is None else values), group=values is None))
    xml.append("</w:tbl>")
    return "".join(xml)


def build_docx(path: Path) -> None:
    """The Word template (written as Office Open XML directly: no extra library needed)."""
    body = [
        _p("[Report title]", "Title"),
        _p("[Author] · [Organization] · [Month Year]", "Subtitle"),
        _p("How to use this template", "Heading1"),
        _p("Write your report on the pages after this one, then delete this page. Follow these rules for every table, so the "
           "dashboard can read the numbers straight from your PDF and link each table to its page:", italic=True),
    ]
    for i, (rule, why) in enumerate(RULES, start=1):
        body.append(f'<w:p><w:pPr><w:pStyle w:val="Rule"/></w:pPr>{_run(f"{i}. ", bold=True)}{_run(rule)}{_run("  " + why, italic=True)}</w:p>')
    body.append(_p("The example tables on the next pages already follow every rule: copy one (select the table with its caption, "
                   "units and note) and change the words and numbers.", italic=True))
    body += [PAGE_BREAK, _p("1. Summary", "Heading1"),
             _p("[A short summary of what the report found, in plain sentences. Text outside tables can be anything you like.]"),
             _p("2. Findings", "Heading1"),
             _p("[Explain the numbers. Refer to tables by their number, e.g. “Table 1.1 shows …”.]")]
    for k, t in enumerate(TABLES):
        if k:
            body.append(PAGE_BREAK)
        body += [_p(f"Table {t['number']} {t['title']}", "TableCaption", keep_next=True),
                 _p(f"({t['units']})", "TableUnits", keep_next=True),
                 _table(t), _p(t["note"], "TableNote")]
    body += [_p("3. Notes", "Heading1"), _p("[Methods, definitions and anything else a reader needs.]")]
    section = ('<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1260" w:right="1440" w:bottom="1260" w:left="1440" '
               'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="{W}"><w:body>'
                + "".join(body) + section + "</w:body></w:document>")
    styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="1200" w:after="120"/></w:pPr><w:rPr><w:b/><w:color w:val="1B2A4E"/><w:sz w:val="48"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="600"/></w:pPr><w:rPr><w:color w:val="4A5263"/><w:sz w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="360" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1B2A4E"/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Rule"><w:name w:val="Template rule"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="360" w:hanging="360"/><w:spacing w:after="80"/></w:pPr><w:rPr><w:sz w:val="19"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableCaption"><w:name w:val="Table Caption"/><w:basedOn w:val="Normal"/><w:next w:val="TableUnits"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="20"/></w:pPr><w:rPr><w:b/><w:color w:val="1B2A4E"/><w:sz w:val="23"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableUnits"><w:name w:val="Table Units"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:after="80"/></w:pPr><w:rPr><w:sz w:val="19"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="TableNote"><w:name w:val="Table Note"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="60" w:after="240"/></w:pPr><w:rPr><w:sz w:val="17"/><w:color w:val="4A5263"/></w:rPr></w:style>
<w:style w:type="table" w:styleId="HDSTable"><w:name w:val="HDS Table"/><w:tblPr><w:tblBorders>{"".join(BORDER.format(side=s) for s in ("top", "left", "bottom", "right", "insideH", "insideV"))}</w:tblBorders></w:tblPr></w:style>
</w:styles>'''
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": document,
        "word/styles.xml": styles,
        "docProps/core.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title>Household Diary Study report template</dc:title><dc:creator>ChallengeX Analytics</dc:creator>'
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>',
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("[Content_Types].xml", "_rels/.rels", "docProps/core.xml", "word/_rels/document.xml.rels", "word/styles.xml", "word/document.xml"):
            archive.writestr(name, parts[name])


# --- Excel ----------------------------------------------------------------------------------------------------------


def build_xlsx(path: Path) -> None:
    """The Excel template: the rules on the first sheet, then one example table per sheet, bordered and print-ready."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    book = Workbook()
    guide = book.active
    guide.title = "How to use"
    guide["A1"] = "How to use this template"
    guide["A1"].font = Font(bold=True, size=14, color="1B2A4E")
    guide["A2"] = "Put each table on its own sheet, laid out like the example sheets. Then save the workbook as a PDF (File > Export / Save as > PDF)."
    for i, (rule, why) in enumerate(RULES, start=1):
        guide.cell(row=3 + i, column=1, value=f"{i}. {rule}  {why}").alignment = Alignment(wrap_text=True, vertical="top")
    guide.column_dimensions["A"].width = 120
    thin = Side(style="thin", color="404040")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    for t in TABLES:
        sheet = book.create_sheet(f"Table {t['number']}")
        sheet["A1"] = f"Table {t['number']} {t['title']}"
        sheet["A1"].font = Font(bold=True, size=12, color="1B2A4E")
        sheet["A2"] = f"({t['units']})"
        header = 4
        for c, heading in enumerate(t["columns"], start=1):
            cell = sheet.cell(row=header, column=c, value=heading)
            cell.font, cell.border, cell.fill = Font(bold=True), box, PatternFill("solid", fgColor="E7EBF3")
        for r, (label, values) in enumerate(t["rows"], start=header + 1):
            cells = [label] + ([""] * (len(t["columns"]) - 1) if values is None else values)
            for c, value in enumerate(cells, start=1):
                cell = sheet.cell(row=r, column=c, value=value if value != "" else None)
                cell.border = box
                if values is None and c == 1:
                    cell.font = Font(bold=True)
                if c > 1:
                    cell.alignment = Alignment(horizontal="right")
        sheet.cell(row=header + len(t["rows"]) + 2, column=1, value=t["note"]).font = Font(size=9, color="4A5263")
        sheet.column_dimensions["A"].width = 34
        for c in range(2, len(t["columns"]) + 1):
            sheet.column_dimensions[chr(64 + c)].width = 14
        sheet.page_setup.orientation = "portrait"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    book.save(path)


# --- checking ---------------------------------------------------------------------------------------------------------


def find_soffice() -> str | None:
    """LibreOffice's command-line converter (SOFFICE, the usual install places, or PATH)."""
    for candidate in (os.environ.get("SOFFICE"), r"C:\Program Files\LibreOffice\program\soffice.exe",
                      r"C:\Program Files (x86)\LibreOffice\program\soffice.exe", "/usr/bin/soffice", "/usr/bin/libreoffice",
                      "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if candidate and Path(candidate).exists():
            return candidate
    return shutil.which("soffice") or shutil.which("libreoffice")


def to_pdf(soffice: str, source: Path, folder: Path) -> Path:
    """`source` converted to PDF by LibreOffice (headless, its own temporary profile)."""
    profile = Path(tempfile.mkdtemp(prefix="cx-lo-"))
    subprocess.run([soffice, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(source)],
                   capture_output=True, timeout=180, check=False)
    out = folder / (source.stem + ".pdf")
    if not out.exists():
        raise RuntimeError(f"LibreOffice didn't convert {source.name}")
    return out


def verify(pdf: Path, label: str) -> list[str]:
    """Problems if `pdf` doesn't extract exactly the example tables (with units, groups and values)."""
    report = check_pdf(pdf)
    found = {t["table"]: t for t in report["tables"]}
    problems = [f"{label}: {p['message']}" for p in report["problems"] if p["serious"]]
    for name, (units, values) in EXPECTED.items():
        t = found.get(name)
        if t is None:
            problems.append(f"{label}: {name} wasn't found")
            continue
        if t["units"] != units or t["values"] != values or t["read_from"] != "borders":
            problems.append(f"{label}: {name} read as units={t['units']!r}, values={t['values']}, from {t['read_from']}")
    print(f"{label}: {len(report['tables'])} tables on {report['pages']} pages: "
          + "; ".join(f"{t['table']} p.{t['pages']} {t['values']} values ({t['units']})" for t in report["tables"]))
    return problems


def main() -> int:
    """Build the templates, export the example, and check both templates extract cleanly."""
    OUT.mkdir(parents=True, exist_ok=True)
    build_docx(DOCX)
    build_xlsx(XLSX)
    soffice = find_soffice()
    if soffice is None:
        print("LibreOffice wasn't found (set SOFFICE): the templates were written but not checked, and no example PDF was made.", file=sys.stderr)
        return 1
    work = Path(tempfile.mkdtemp(prefix="cx-template-"))
    problems = verify(to_pdf(soffice, DOCX, work), "Word template") + verify(to_pdf(soffice, XLSX, work), "Excel template")
    if problems:
        print("The templates don't extract cleanly:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    shutil.copyfile(work / (DOCX.stem + ".pdf"), EXAMPLE)
    print(f"Templates written to {OUT} and checked: every example table extracts with its units, groups and values.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
