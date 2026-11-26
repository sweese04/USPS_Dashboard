"""Click through every page's sub-page tabs in headless Chrome and check each one works (stdlib only).

    .venv/Scripts/python.exe scripts/serve_check.py          # in another terminal
    .venv/Scripts/python.exe scripts/subpages_check.py       # every page as root; --role analyst to check another role

For each page: every tab shows exactly its own panel and marks itself selected, the address bar keeps ?tab=<key>
(the first tab leaves it out), charts in a newly shown tab are drawn at their full width, a deep link (?tab=<last>)
opens on that tab, and no script error or failed request happens along the way. Writes a screenshot of each tab to
screenshots/tabs/. Exits non-zero on any problem.
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.screenshots import BASE, OUT, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

PAGES = ["/dashboard", "/topics", "/topics/mail-received", "/reports", "/library", "/files", "/overview", "/tables", "/trends", "/quality",
         "/requests", "/builder", "/add-data", "/versions", "/users", "/audit", "/account"]
# Script errors and failed Dash requests, collected in the page.
WATCH = """
window.__errs = [];
window.addEventListener('error', e => window.__errs.push('error: ' + e.message));
window.addEventListener('unhandledrejection', e => window.__errs.push('rejection: ' + (e.reason && e.reason.message || e.reason)));
const _err = console.error; console.error = function (...a) { window.__errs.push('console: ' + a.map(x => (x && x.message) || (typeof x === 'object' ? (() => { try { return JSON.stringify(x); } catch (e) { return String(x); } })() : String(x))).join(' ').slice(0, 400)); _err.apply(console, a); };
const _fetch = window.fetch; window.fetch = function (...a) { return _fetch.apply(this, a).then(r => { if (r.status >= 500) window.__errs.push('HTTP ' + r.status + ' ' + r.url); return r; }); };
"""
# Logged by Dash's renderer on every page since before the sub-pages existed (checked against commit 180697d); harmless.
KNOWN = ("console: Circular Dependencies",)
TABS = "JSON.stringify([...document.querySelectorAll('.cx-tabs [role=tab]')].map(t => t.dataset.tab))"
STATE = """JSON.stringify({
  visible: [...document.querySelectorAll('.cx-panel')].filter(p => !p.hidden).map(p => JSON.parse(p.id).tab),
  selected: [...document.querySelectorAll('.cx-tabs [role=tab][aria-selected=true]')].map(t => t.dataset.tab),
  search: location.search,
  narrowCharts: [...document.querySelectorAll('.cx-panel:not([hidden]) .js-plotly-plot .main-svg')].filter(s => s.getBoundingClientRect().width < 200).length,
  charts: document.querySelectorAll('.cx-panel:not([hidden]) .js-plotly-plot .main-svg').length,
  errs: window.__errs || [],
})"""


def evaluate(tools: DevTools, expression: str):
    """The value of a JavaScript expression in the page."""
    return tools.send("Runtime.evaluate", expression=expression, awaitPromise=True)["result"].get("value")


def shoot(tools: DevTools, name: str, width: int) -> None:
    """A full-page screenshot to screenshots/tabs/<name>.png."""
    folder = OUT / "tabs"
    folder.mkdir(parents=True, exist_ok=True)
    height = min(int(tools.send("Page.getLayoutMetrics")["cssContentSize"]["height"]), 5000)
    png = tools.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                     clip={"x": 0, "y": 0, "width": width, "height": height, "scale": 1})["data"]
    (folder / f"{name}.png").write_bytes(base64.b64decode(png))


def check_page(tools: DevTools, path: str, width: int, wait: float) -> list[str]:
    """Click every tab of one page and check it; returns the problems found."""
    problems = []
    tools.send("Page.navigate", url=BASE + path)
    time.sleep(wait)
    tabs = json.loads(evaluate(tools, TABS) or "[]")
    if not tabs:
        return [f"{path}: no tabs"]
    for i, tab in enumerate(tabs):
        evaluate(tools, f"document.querySelector('.cx-tabs [data-tab=\"{tab}\"]').click()")
        time.sleep(2.5)
        state = json.loads(evaluate(tools, STATE))
        state["errs"] = [e for e in state["errs"] if e not in KNOWN]
        expect_search = "" if i == 0 else f"tab={tab}"
        bad = []
        if state["visible"] != [tab]:
            bad.append(f"visible panels {state['visible']}")
        if state["selected"] != [tab]:
            bad.append(f"selected tabs {state['selected']}")
        if expect_search not in state["search"] or (i == 0 and "tab=" in state["search"]):
            bad.append(f"address {state['search'] or '(none)'}")
        if state["narrowCharts"]:
            bad.append(f"{state['narrowCharts']} chart(s) drawn too narrow")
        if state["errs"]:
            bad.append(f"errors {state['errs']}")
        print(f"{'ok ' if not bad else 'BAD'} {path:<24} {tab:<14} charts={state['charts']:<3} {'; '.join(bad)}")
        problems += [f"{path} {tab}: {b}" for b in bad]
        shoot(tools, f"{path.strip('/').replace('/', '_') or 'home'}__{tab}", width)
    last = tabs[-1]
    tools.send("Page.navigate", url=f"{BASE}{path}?tab={last}")
    time.sleep(wait)
    state = json.loads(evaluate(tools, STATE))
    state["errs"] = [e for e in state["errs"] if e not in KNOWN]
    ok = state["visible"] == [last] and not state["errs"]
    print(f"{'ok ' if ok else 'BAD'} {path:<24} deep link ?tab={last} -> {state['visible']} {state['errs'] or ''}")
    if not ok:
        problems.append(f"{path}: deep link to {last} showed {state['visible']} {state['errs']}")
    return problems


def _visible(tools: DevTools) -> list[str]:
    return json.loads(evaluate(tools, STATE))["visible"]


def _set_text(selector: str, text: str) -> str:
    """JS that types `text` into a React-controlled textarea/input, as a person would."""
    proto = "HTMLTextAreaElement" if "textarea" in selector or "paste" in selector else "HTMLInputElement"
    return (f"(() => {{ const el = document.querySelector({json.dumps(selector)}); "
            f"Object.getOwnPropertyDescriptor(window.{proto}.prototype, 'value').set.call(el, {json.dumps(text)}); "
            "el.dispatchEvent(new Event('input', {bubbles: true})); })()")


def check_flows(tools: DevTools, wait: float) -> list[str]:
    """Interactions that tie tabs to the rest of the page (root's view of the mock data from scripts/serve_check.py)."""
    problems = []

    def report(name: str, ok: bool, detail: str = "") -> None:
        """Print one flow's result and remember a failure."""
        print(f"{'ok ' if ok else 'BAD'} flow: {name} {detail}")
        if not ok:
            problems.append(f"flow {name}: {detail}")

    # Requests: the list tabs change which requests are listed.
    tools.send("Page.navigate", url=BASE + "/requests?tab=all")
    time.sleep(wait)
    listed = lambda: evaluate(tools, "document.querySelector('#req-table') ? document.querySelector('#req-table').innerText : ''")  # noqa: E731
    all_text = listed()
    evaluate(tools, "document.querySelector('.cx-tabs [data-tab=\"mine\"]').click()")
    time.sleep(3)
    mine_text = listed()
    report("requests tabs change the list", "Add FY2025 total mail volume" in all_text and "Add FY2025 total mail volume" not in mine_text,
           f"(all lists it: {'Add FY2025' in all_text}; root's own list doesn't: {'Add FY2025' not in mine_text})")
    evaluate(tools, "document.querySelector('.cx-tabs [data-tab=\"all\"]').click()")
    time.sleep(3)
    evaluate(tools, "[...document.querySelectorAll('#req-table td')].find(td => td.innerText.includes('Add FY2025')).click()")
    time.sleep(3)
    detail = evaluate(tools, "document.querySelector('#req-detail').innerText")
    report("selecting a request opens it", "What would change" in (detail or ""))

    # Trends: selecting a Category tracker row opens it on the Over time tab, with Forecast ticked.
    tools.send("Page.navigate", url=BASE + "/trends?tab=category")
    time.sleep(wait + 2)
    evaluate(tools, "document.querySelector('#trends-cat-tracker td.dash-cell').click()")
    time.sleep(4)
    state = json.loads(evaluate(tools, STATE))
    forecast_on = evaluate(tools, "!!document.querySelector('#trends-forecast input:checked')")
    report("tracker row opens Over time with Forecast on", state["visible"] == ["chart"] and "tab=" not in state["search"] and forecast_on,
           str(state["visible"]))

    # Add data: reading a pasted table fills the grid and moves on to step 2.
    tools.send("Page.navigate", url=BASE + "/add-data")
    time.sleep(wait)
    evaluate(tools, "document.querySelector('#ad-mode input[value=\"paste\"]').click()")
    time.sleep(1.5)
    evaluate(tools, _set_text("#ad-paste", "Household test volumes\nRow\t2024\t2025\nFirst-Class Mail\t44\t43\nPeriodicals\t3\t2.8\n"))
    time.sleep(1)
    evaluate(tools, "document.querySelector('#ad-read-paste').click()")
    time.sleep(4)
    rows = evaluate(tools, "document.querySelectorAll('#ad-grid td.dash-cell').length")
    report("reading a paste fills the grid and opens step 2", _visible(tools) == ["data"] and rows and rows > 0,
           f"(on {_visible(tools)}, {rows} grid cells)")
    msg = evaluate(tools, "document.querySelector('#ad-read-msg').innerText")
    report("the read message shows above the steps", "Read 2 rows" in (msg or ""), repr((msg or "")[:80]))

    # Graph builder: Next and Back move between steps.
    tools.send("Page.navigate", url=BASE + "/builder")
    time.sleep(wait)
    evaluate(tools, "document.querySelector('.cx-panel:not([hidden]) .step-next').click()")
    time.sleep(2)
    after_next = _visible(tools)
    evaluate(tools, "[...document.querySelectorAll('.cx-panel:not([hidden]) .step-nav button')].find(b => b.innerText.includes('Back')).click()")
    time.sleep(2)
    report("step Next and Back", after_next == ["lines"] and _visible(tools) == ["start"], f"(next -> {after_next}, back -> {_visible(tools)})")
    # Sources: the Table Explorer links its table to the report PDF at the right page, and the link serves the PDF.
    tools.send("Page.navigate", url=BASE + "/tables")
    time.sleep(wait)
    links = json.loads(evaluate(tools, "JSON.stringify([...document.querySelectorAll('.source-printed a.source-link')].map(a => a.href))") or "[]")
    opener = next((h for h in links if "/viewer?" in h), "")
    download = next((h for h in links if "download=1" in h), "")
    fetched = evaluate(tools, f"fetch({json.dumps(download)}).then(r => r.status + ' ' + r.headers.get('content-type'))") if download else ""
    report("a table's source links open the viewer at its page and download its PDF",
           "doc=FY2024" in opener and "page=12" in opener and fetched == "200 application/pdf",
           f"({opener.replace(BASE, '')}; {download.replace(BASE, '')} -> {fetched})")
    # The viewer: PDF.js in the dashboard, at the requested page, with PDF scripting off and nothing kept in browser storage.
    probe = """(() => { const f = document.querySelector('iframe.pdf-frame'); if (!f) return 'no frame';
        const app = f.contentWindow.PDFViewerApplication; if (!app || !app.pdfDocument) return 'not loaded';
        return JSON.stringify({page: app.pdfViewer.currentPageNumber, pages: app.pagesCount,
            scripting: f.contentWindow.PDFViewerApplicationOptions.get('enableScripting'),
            stored: Object.keys(window.localStorage).filter(k => k.startsWith('pdfjs'))}); })()"""
    for label, path, page in (("a source report at its page", "/viewer?doc=FY2024&page=12", 12),
                              ("a Report Library report", "/viewer?pub=1", 1)):  # serve_check.py seeds report 1
        tools.send("Page.navigate", url=BASE + path)
        time.sleep(wait + 4)
        raw = evaluate(tools, probe)
        try:
            state = json.loads(raw)
        except (TypeError, ValueError):
            report(f"the viewer opens {label}", False, f"({path}: {raw})")
            continue
        report(f"the viewer opens {label}", state["page"] == page and state["pages"] > 0 and state["scripting"] is False and not state["stored"],
               f"({path}: page {state['page']} of {state['pages']}, scripting {state['scripting']}, stored {state['stored']})")
    errs = [e for e in json.loads(evaluate(tools, STATE))["errs"] if e not in KNOWN]
    report("no errors during the flows", not errs, str(errs))
    return problems


def main() -> int:
    """Check every page's tabs for one role."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", default="root")
    parser.add_argument("--pages", nargs="*", default=PAGES)
    parser.add_argument("--wait", type=float, default=6.0, help="seconds to let a page load")
    parser.add_argument("--flows", action="store_true", help="also run the interaction flows (root only)")
    parser.add_argument("--flows-only", action="store_true", help="run only the interaction flows")
    args = parser.parse_args()
    width, height = 1440, 1000
    profile = tempfile.mkdtemp(prefix="cx-chrome-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=9335",
                             f"--user-data-dir={profile}", f"--window-size={width},{height}", "about:blank"])
    problems: list[str] = []
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9335/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Page.enable")
        tools.send("Network.enable")
        tools.send("Network.setCookie", name="cx_session", value=login(args.role), domain="127.0.0.1", path="/")
        tools.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
        tools.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        for path in ([] if args.flows_only else args.pages):
            problems += check_page(tools, path, width, args.wait)
        if args.flows or args.flows_only:
            problems += check_flows(tools, args.wait)
    finally:
        proc.kill()
    print("Sub-page check:", "all tabs work" if not problems else f"{len(problems)} problem(s)")
    for p in problems:
        print("  -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
