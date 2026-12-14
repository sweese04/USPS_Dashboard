"""PDF reports: indicators laid out as a printed report, then printed by headless Chrome.

Layout: a cover page, contents, an AI executive summary (when drafted), one
section per indicator (its write-up, chart, caveats, data table and sources),
then appendices with each forecast's working and how the numbers are put
together. Charts are the same Plotly figures the pages draw (in the chosen
chart type), restyled for white paper and drawn by the offline plotly.js that
ships with the plotly package. Page numbers come from CSS page-margin boxes.
"""
from __future__ import annotations

import html as h
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import plotly
import plotly.graph_objects as go

from ai.writer import NUMBER, Check
from dashboard import forecast_explain
from dashboard import indicator_view as iv
from dashboard.theme import SURFACE
from models import forecast as fc
from models import indicators as ind
from models import table_links
from models.repository import HdsFilters
from utils.chrome_pdf import html_to_pdf

PLOTLY_JS = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
INK, MUTED, GRIDLINE = "#1b2433", "#5b6678", "#e3e8ef"
CHART_W, CHART_H = 680, 330


@dataclass
class Section:
    """One indicator's part of a report: its view, chart type, optional write-up and check, and whether to print the table."""
    view: iv.View
    chart_type: Optional[str] = None
    ai_text: Optional[str] = None
    ai_check: Optional[Check] = None
    include_table: bool = True


def build_pdf(title: str, sections: list[Section], filters: HdsFilters, **kwargs) -> bytes:
    """The report as PDF bytes (HTML built here, printed by headless Chrome; raises PdfError)."""
    return html_to_pdf(build_html(title, sections, filters, **kwargs))


def build_html(
    title: str,
    sections: list[Section],
    filters: HdsFilters,
    *,
    overview: Optional[str] = None,
    overview_check: Optional[Check] = None,
    ai_label: Optional[str] = None,
    include_working: bool = True,
    generated: Optional[datetime] = None,
) -> str:
    """The report as one self-contained HTML document. Every piece of text is escaped; charts are drawn by plotly.js."""
    generated = generated or datetime.now()
    charts: list[tuple[str, go.Figure]] = []
    body = [_cover(title, sections, filters, generated, ai_label), _contents(sections, overview, include_working)]
    if overview:
        body.append(f'<section class="page" id="summary"><div class="eyebrow">Overview</div><h1>Executive summary</h1>'
                    f'{_ai_block(overview, overview_check, ai_label)}</section>')
    for i, section in enumerate(sections):
        body.append(_section(i, section, charts, ai_label))
    if include_working and any(r.ok for s in sections for r in s.view.results.values()):
        body.append(_working(sections))
    body.append(_method())
    scripts = "".join(
        f"(function(f){{Plotly.newPlot('{cid}', f.data, f.layout, {{staticPlot: true, displayModeBar: false}});}})({fig.to_json()});"
        for cid, fig in charts
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{h.escape(title)}</title><style>{CSS}</style>"
        f"<script src='{PLOTLY_JS.as_uri()}'></script></head><body>"
        + "".join(body)
        + f"<script>{scripts}</script></body></html>"
    )


# -- pieces ---------------------------------------------------------------------------


def _cover(title, sections, filters, generated, ai_label) -> str:
    years = f"{filters.year_min}–{filters.year_max}" if filters.year_min and filters.year_max else "all years"
    reports = ", ".join(filters.reports) if filters.reports else "all report editions"
    topics = sorted({s.view.indicator.topic for s in sections})
    facts = [
        ("Graphs", str(len(sections))),
        ("Topics", ", ".join(topics) or "none"),
        ("Data years", years),
        ("Report editions", reports),
        ("Generated", generated.strftime("%d %B %Y, %H:%M")),
    ]
    if ai_label:
        facts.append(("Written summaries", f"Drafted by AI ({h.escape(ai_label)}); every number was checked against the data"))
    # Every value is escaped here except "Written summaries", which was built above from fixed text and an already-escaped
    # model label: escaping it again would print &amp;-style entities in the PDF. Escape anything new added to `facts`.
    rows = "".join(f"<tr><th>{h.escape(k)}</th><td>{h.escape(v) if k != 'Written summaries' else v}</td></tr>" for k, v in facts)
    return (
        "<section class='cover'>"
        "<div class='cover-band'></div>"
        "<div class='eyebrow'>United States Postal Service · Household Diary Study</div>"
        f"<h1 class='cover-title'>{h.escape(title)}</h1>"
        "<p class='cover-sub'>How America's households send and receive mail, drawn from the United States Postal Service's "
        "Household Diary Study reports.</p>"
        f"<table class='cover-facts'>{rows}</table>"
        "<p class='cover-foot'>Prepared with ChallengeX Analytics. Every value is as printed in the Household Diary Study reports, and "
        "where a year was printed in more than one report, the newest report's value is used because it includes any later corrections. "
        "Forecasts, where shown, continue each line's past trend; they are not official Postal Service projections.</p>"
        "</section>"
    )


def _contents(sections, overview, include_working) -> str:
    items = ["<li><a href='#summary'>Executive summary</a></li>"] if overview else []
    topic = None
    for i, s in enumerate(sections):
        if s.view.indicator.topic != topic:
            topic = s.view.indicator.topic
            items.append(f"<li class='toc-topic'>{h.escape(topic)}</li>")
        items.append(f"<li><a href='#s{i}'>{h.escape(s.view.indicator.title)}</a></li>")
    if include_working and any(r.ok for s in sections for r in s.view.results.values()):
        items.append("<li class='toc-topic'>Appendices</li><li><a href='#working'>How the forecasts are calculated</a></li>")
    else:
        items.append("<li class='toc-topic'>Appendix</li>")
    items.append("<li><a href='#method'>How these numbers are put together</a></li>")
    return f"<section class='page toc'><h1>Contents</h1><ol>{''.join(items)}</ol></section>"


def _section(i: int, s: Section, charts: list, ai_label) -> str:
    ind_, view = s.view.indicator, s.view
    parts = [f"<section class='page' id='s{i}'><div class='eyebrow'>{h.escape(ind_.topic)}</div>",
             f"<h1>{h.escape(ind_.title)}</h1><p class='question'>{h.escape(ind_.question)}</p>"]
    about = ind.about(ind_)
    if about.get("why") or about.get("read"):
        parts.append("<div class='about'>" + "".join(f"<p><b>{label}</b> {h.escape(about[key])}</p>"
                                                    for key, label in (("why", "Why this graph:"), ("read", "How to read it:")) if about.get(key))
                     + "</div>")
    if s.ai_text:
        parts.append(_ai_block(s.ai_text, s.ai_check, ai_label))
    if view.chosen:
        cid = f"chart{i}"
        charts.append((cid, _print_figure(iv.figure(view, s.chart_type))))
        parts.append(f"<figure class='chart'><div id='{cid}' class='chart-box'></div>"
                     f"<figcaption>Measured in {h.escape(iv.unit_phrase(ind_.unit))}. Each year shows the value printed by the "
                     "newest report that covered it."
                     f"{' Dashed lines are forecasts, and the shaded bands show the range each is 80% likely to fall within.' if view.forecast else ''}"
                     "</figcaption></figure>")
    else:
        parts.append("<p class='empty'>There is no data for this graph within the years and report editions chosen for this report.</p>")
    notes = ([table_links.WARNING] if view.linked else []) + view.caveats + view.notes  # carried-over numbers say so in print too
    if notes:
        parts.append("<div class='note'>" + "".join(f"<p>{h.escape(n)}</p>" for n in notes) + "</div>")
    if s.include_table and view.chosen:
        parts.append(_table(view))
    if view.sources:
        parts.append("<h3>Sources</h3><ul class='sources'>" + "".join(_source_item(src) for src in view.sources) + "</ul>")
    elif iv.source_rows(view.df):  # a view built without its sources: at least name the tables
        items = "".join(
            f"<li><b>Table {h.escape(str(n))}</b>: years {y0}–{y1}, from "
            f"{h.escape(reports[0] if len(reports) == 1 else f'{reports[0]}–{reports[-1]} ({len(reports)} reports)')}</li>"
            for n, y0, y1, reports in iv.source_rows(view.df)
        )
        parts.append(f"<h3>Sources</h3><ul class='sources'>{items}</ul>")
    parts.append("</section>")
    return "".join(parts)


def _table(view: iv.View) -> str:
    rows, columns = iv.table(view)
    unit = "%" if view.indicator.percent else ""
    head = "".join(f"<th>{h.escape(c['name'].replace(' (%)', ''))}</th>" for c in columns)
    body = []
    for row in rows:
        cells = []
        for c in columns:
            v = row.get(c["id"])
            cells.append(f"<td>{v}</td>" if c["id"] == "data_year" else f"<td>{'' if v is None else fc.num(v) + unit}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<h3>The numbers</h3><table class='data'><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _ai_block(text: str, check: Optional[Check], ai_label: Optional[str]) -> str:
    flagged = set(check.unverified) if check else set()
    blocks = []
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        lines = para.splitlines()
        if all(l.strip().startswith("- ") for l in lines):
            blocks.append("<ul>" + "".join(f"<li>{_marked(l.strip()[2:], flagged)}</li>" for l in lines) + "</ul>")
        else:
            blocks.append(f"<p>{_marked(' '.join(lines), flagged)}</p>")
    if check:
        n_ok, n_bad = len(check.verified), len(check.unverified)
        matched = f"{n_ok} number{'s' if n_ok != 1 else ''} match{'es' if n_ok == 1 else ''} the data"
        status = (f"All {matched.replace(' match', ' checked; all match', 1)}." if check.ok and n_ok else
                  "No numbers to check." if check.ok else
                  f"{matched}; {n_bad} couldn't be matched and {'is' if n_bad == 1 else 'are'} highlighted.")
    else:
        status = ""
    who = f"AI-drafted with {h.escape(ai_label)}" if ai_label else "Written summary"
    return f"<div class='ai'><div class='ai-head'>{who}. {h.escape(status)}</div>{''.join(blocks)}</div>"


def _marked(text: str, flagged: set[str]) -> str:
    out, at = [], 0
    for m in NUMBER.finditer(text):
        out.append(h.escape(text[at:m.start()]))
        tokens = {(m.group(g) or "").rstrip(",") for g in (1, 2)} - {""}
        out.append(f"<mark>{h.escape(m.group(0))}</mark>" if tokens & flagged else h.escape(m.group(0)))
        at = m.end()
    out.append(h.escape(text[at:]))
    return "".join(out)


def _working(sections) -> str:
    parts = ["<section class='page' id='working'><div class='eyebrow'>Appendix</div><h1>How the forecasts are calculated</h1>",
             f"<p>{h.escape(forecast_explain.INTRO)}</p>"]
    for s in sections:
        results = {n: r for n, r in s.view.results.items() if r.ok or r.note}
        if not s.view.forecast or not results:
            continue
        parts.append(f"<h2>{h.escape(s.view.indicator.title)}</h2>")
        for name, r in results.items():
            parts.append(render(forecast_explain.series_section(name, r, percent=s.view.indicator.percent, open_=True)))
    parts.append("</section>")
    return "".join(parts)


def _source_item(src) -> str:
    """One source line: report, table, title, pages and years, and the PDF file it's in (every value escaped)."""
    where = src.pages if src.from_pdf else (f"added through change request #{src.request_id}" if src.request_id else "added to the data later")
    bits = [f"{src.report_id} report", where, f"years {src.year_span}" if src.years else ""]
    file = f" <span class='source-file'>({h.escape(src.source_file)})</span>" if src.from_pdf and src.source_file else ""
    title = f" “{h.escape(src.title)}”" if src.title else ""
    return f"<li><b>{h.escape(src.label)}</b>{title}: {h.escape(', '.join(b for b in bits if b))}{file}</li>"


def _method() -> str:
    return (
        "<section class='page' id='method'><div class='eyebrow'>Appendix</div><h1>How these numbers are put together</h1>"
        "<ul class='sources'>"
        "<li>Every value comes from the tables printed in the United States Postal Service's Household Diary Study annual reports. "
        "The tables were extracted from the published PDF reports, and any later corrections went through a documented review. "
        "Each section's Sources list names the report and the PDF pages every table is printed on, so any number can be checked "
        "against the original; the dashboard can open each report at that page.</li>"
        "<li>Over the years the Postal Service renamed some mail classes (Standard Mail became Marketing Mail in 2017, for example) "
        "and retitled some tables. Each graph joins every name its measure was printed under into one continuous line. When a year "
        "was printed in more than one report, the newest report's value is used, because later reports include corrections.</li>"
        "<li>Nothing is rescaled or averaged. Forecasts, where shown, continue each line's past trend using whichever of five simple "
        "formulas predicted that line's recent years most accurately; the appendix shows the equations and the numbers used.</li>"
        "<li>Written summaries marked as drafted by AI were generated from the numbers in this report only. Every number in them was "
        "checked against the data, and any that couldn't be matched are highlighted.</li>"
        "</ul></section>"
    )


# -- helpers ---------------------------------------------------------------------------


def _print_figure(fig: go.Figure) -> go.Figure:
    """The dark on-screen chart restyled for white paper, at a fixed print size."""
    fig = go.Figure(fig)
    axis = dict(gridcolor=GRIDLINE, linecolor="#c5ccd8", zerolinecolor="#c5ccd8", tickfont=dict(color=MUTED), title_font=dict(color=MUTED))
    fig.update_layout(
        template="plotly_white", paper_bgcolor="white", plot_bgcolor="white", width=CHART_W, height=CHART_H,
        font=dict(family="Segoe UI, Arial, sans-serif", color=INK, size=11), transition={"duration": 0},
        legend=dict(font=dict(color=INK, size=11)), xaxis=axis, yaxis=axis,
    )
    for annotation in fig.layout.annotations or ():
        annotation.font.color = INK
    for trace in fig.data:
        marker = getattr(trace, "marker", None)
        if marker is None:
            continue
        # On screen these match the dark card: forecast markers are filled with it, history markers rimmed with it.
        if marker.color == SURFACE:
            marker.color = "white"
        if marker.line is not None and marker.line.color == SURFACE:
            marker.line.color = "white"
    return fig


def render(component: Any) -> str:
    """A Dash html component tree as static HTML (details shown open; links as plain text)."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return h.escape(str(component))
    if isinstance(component, (list, tuple)):
        return "".join(render(c) for c in component)
    data = component.to_plotly_json()
    props = data.get("props", {})
    tag = {"Details": "div", "Summary": "div", "Link": "span"}.get(data["type"], data["type"].lower())
    attrs = ""
    classes = props.get("className")
    if data["type"] == "Summary":
        classes = f"{classes or ''} fx-summary-print".strip()
    if classes:
        attrs += f" class='{h.escape(classes)}'"
    style = props.get("style")
    if style:
        css = ";".join(f"{re.sub('([A-Z])', lambda m: '-' + m.group(1).lower(), k)}:{v}" for k, v in style.items())
        attrs += f" style='{h.escape(css)}'"
    return f"<{tag}{attrs}>{render(props.get('children'))}</{tag}>"


CSS = """
@page { size: Letter; margin: 0.7in 0.65in 0.75in;
  @bottom-left { content: "Household Diary Study · ChallengeX Analytics"; font: 8.5pt 'Segoe UI', Arial, sans-serif; color: #8a93a3; }
  @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 8.5pt 'Segoe UI', Arial, sans-serif; color: #8a93a3; } }
@page :first { margin: 0; @bottom-left { content: none; } @bottom-right { content: none; } }
* { box-sizing: border-box; }
body { margin: 0; font: 10.5pt/1.5 'Segoe UI', Arial, sans-serif; color: #1b2433; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
h1 { font-size: 21pt; line-height: 1.15; margin: 2px 0 6px; color: #0b1f3a; letter-spacing: -0.01em; }
h2 { font-size: 13.5pt; margin: 18px 0 6px; color: #0b1f3a; break-after: avoid; }
h3 { font-size: 10pt; margin: 16px 0 6px; color: #0b1f3a; text-transform: uppercase; letter-spacing: 0.08em; break-after: avoid; }
p { margin: 0 0 8px; }
.page { break-before: page; }
.eyebrow { font-size: 8.5pt; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase; color: #6e5122; }
.question { color: #5b6678; font-size: 11pt; margin-bottom: 12px; }
.about { margin: 0 0 12px; font-size: 9.5pt; color: #33415a; }
.about p { margin: 0 0 6px; }
.cover { position: relative; height: 11in; padding: 2.4in 0.9in 0.8in; background: linear-gradient(170deg, #1b2a4e 0%, #14203f 100%); color: #f8efd8; }
.cover-band { position: absolute; left: 0.9in; right: 0.9in; top: 1.7in; height: 4px; border-top: 1px solid #d3a956; border-bottom: 1px solid #d3a956; }
.cover .eyebrow { color: #e2c47e; }
.cover-title { font-size: 34pt; color: #fff; margin: 14px 0 10px; }
.cover-sub { font-size: 13pt; color: #e0d3b2; max-width: 5.6in; }
.cover-facts { margin-top: 0.6in; border-collapse: collapse; font-size: 10.5pt; }
.cover-facts th { text-align: left; color: #d3b46e; font-weight: 600; padding: 5px 22px 5px 0; vertical-align: top; }
.cover-facts td { color: #fff; padding: 5px 0; }
.cover-foot { position: absolute; left: 0.9in; right: 0.9in; bottom: 0.8in; font-size: 9pt; color: #c7b48a; }
.toc ol { list-style: none; padding: 0; margin: 14px 0 0; }
.toc li { padding: 4px 0; border-bottom: 1px solid #edf0f5; }
.toc li.toc-topic { border: 0; margin-top: 12px; font-size: 8.5pt; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: #0e7490; }
.toc a { color: #1b2433; text-decoration: none; }
.chart { margin: 6px 0 4px; break-inside: avoid; }
.chart-box { width: 680px; height: 330px; }
figcaption { font-size: 8.5pt; color: #5b6678; margin-top: 2px; }
.note { margin: 10px 0; padding: 8px 12px; border-left: 3px solid #0e7490; background: #f2f8fb; font-size: 9.5pt; color: #33415a; break-inside: avoid; }
.note p:last-child { margin: 0; }
.ai { margin: 6px 0 14px; padding: 12px 16px; border: 1px solid #b9e2ee; border-radius: 8px; background: #f5fbfd; break-inside: avoid; }
.ai-head { font-size: 8.5pt; font-weight: 700; color: #0e7490; margin-bottom: 6px; letter-spacing: 0.02em; }
.ai p:first-of-type { font-weight: 700; color: #0b1f3a; }
.ai ul { margin: 4px 0 8px 18px; padding: 0; }
mark { background: #fde68a; padding: 0 2px; border-radius: 2px; }
table.data { border-collapse: collapse; width: 100%; font-size: 8.5pt; font-variant-numeric: tabular-nums; }
table.data thead { display: table-header-group; }
table.data th { text-align: right; padding: 4px 6px; border-bottom: 1.5px solid #0b1f3a; color: #0b1f3a; font-weight: 700; }
table.data th:first-child, table.data td:first-child { text-align: left; }
table.data td { text-align: right; padding: 3px 6px; border-bottom: 1px solid #edf0f5; }
table.data tr { break-inside: avoid; }
.sources { padding-left: 18px; font-size: 9.5pt; color: #33415a; }
.source-file { color: #6b7385; font-size: 8.5pt; }
.empty { color: #5b6678; font-style: italic; }
/* forecast working (dashboard/forecast_explain.py, rendered static) */
.fx-series { margin: 10px 0; padding: 10px 14px; border: 1px solid #dde4ee; border-radius: 8px; }
.fx-heading, .fx-summary-print { break-after: avoid; }
.fx-equation, .fx-table, .fx-params { break-inside: avoid; }
.fx-summary-print { font-weight: 700; color: #0b1f3a; margin-bottom: 4px; }
.fx-name { margin-right: 8px; }
.fx-badge { display: inline-block; margin-right: 6px; padding: 1px 7px; border-radius: 999px; font-size: 8pt; border: 1px solid #9fd3e3; color: #0e7490; font-weight: 600; }
.fx-badge-soft { color: #5b6678; border-color: #d3dae5; }
.fx-heading { margin: 10px 0 4px; font-size: 8pt; letter-spacing: 0.1em; text-transform: uppercase; color: #5b6678; }
.fx-equation { display: block; padding: 6px 10px; border-radius: 6px; background: #f2f8fb; border: 1px solid #cfe7ef; font: 9pt Consolas, 'Courier New', monospace; color: #0b1f3a; white-space: pre-wrap; }
.fx-params { display: grid; grid-template-columns: max-content 1fr; gap: 3px 12px; margin: 6px 0 0; font-size: 9pt; }
.fx-params dt { color: #5b6678; font-weight: 600; }
.fx-params dd { margin: 0; }
.fx-values { font-size: 8.5pt; color: #33415a; }
.fx-table { border-collapse: collapse; font-size: 8.5pt; }
.fx-table th { text-align: left; padding: 3px 12px 3px 0; color: #5b6678; font-size: 7.5pt; text-transform: uppercase; letter-spacing: 0.06em; }
.fx-table td { padding: 2px 12px 2px 0; border-top: 1px solid #edf0f5; }
.fx-table tr.fx-used td { font-weight: 700; }
.guide-text, .guide-list { font-size: 9pt; color: #33415a; }
"""
