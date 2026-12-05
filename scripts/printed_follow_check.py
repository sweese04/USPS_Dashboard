"""Check, in headless Chrome on the live data, that Trends' As printed tab follows the Over time pick and that PDFs open at 100%.

    .venv/Scripts/python.exe scripts/serve_check.py 8063 --live           # in another terminal (a throwaway copy of the live data)
    set CHECK_URL=http://127.0.0.1:8063 && .venv/Scripts/python.exe scripts/printed_follow_check.py

1. Over time on "Age of Head of Household by Recruitment/Retrieval Status" -> As printed shows its newest printing (FY2024:B.7),
   not the first table of the newest report (the bug: FY2025:E.1, "Mail Received and Sent by Households in FY2025").
2. Another Over time pick ("Shares of bills paid by method") -> As printed moves with it.
3. A table named in the address (?table=FY2019:B.7) opens on As printed, and Over time opens its title.
4. The viewer opens a report PDF at 100% (PDF.js scale 1), not fitted to the page width.
Picks are made the way the command hub makes them (dash_clientside.set_props). Screenshots go to screenshots/checks/.
"""
from __future__ import annotations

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

from scripts.screenshots import BASE, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

OUT = ROOT / "screenshots" / "checks"
AGE = "age of head of household by recruitment retrieval status"
BILLS = "bills paid by method"


def evaluate(tools: DevTools, expression: str):
    """The value of a JavaScript expression in the page (promises awaited)."""
    return tools.send("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)["result"].get("value")


def shot(tools: DevTools, name: str) -> None:
    """Save the visible page as screenshots/checks/<name>."""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(base64.b64decode(tools.send("Page.captureScreenshot", format="png")["data"]))


def session_store(tools: DevTools, store_id: str):
    """A session-storage dcc.Store's data (the command hubs keep their picks there)."""
    raw = evaluate(tools, f"window.sessionStorage.getItem({json.dumps(store_id)})")
    return json.loads(raw) if raw else None


def printed_title(tools: DevTools) -> str:
    """The As printed tab's table heading, and the report it was printed in."""
    return evaluate(tools, """(() => { const p = document.querySelector('#tables-meta'); if (!p) return '';
        const lines = p.innerText.split('\\n').map(s => s.trim()).filter(Boolean);
        const where = lines.find(s => /^The FY\\d{4}/.test(s)) || '';
        return lines[0] + ' | ' + where; })()""") or ""


def click_tab(tools: DevTools, label: str) -> None:
    """Click a sub-page tab by its label."""
    evaluate(tools, f"[...document.querySelectorAll('[role=tab]')].find(t => t.innerText.trim() === {json.dumps(label)}).click()")


def main() -> int:
    """Run the checks; exits non-zero on any failure."""
    profile = tempfile.mkdtemp(prefix="cx-chrome-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=9337",
                             f"--user-data-dir={profile}", "--window-size=1440,1000", "about:blank"])
    results: list[tuple[str, bool, str]] = []
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9337/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Page.enable")
        tools.send("Network.enable")
        tools.send("Network.setCookie", name="cx_session", value=login("analyst"), domain="127.0.0.1", path="/")
        tools.send("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)

        # 1. the reported case: pick the table on Over time, then open As printed
        tools.send("Page.navigate", url=BASE + "/trends?tab=chart")
        time.sleep(8)
        evaluate(tools, f"window.dash_clientside.set_props('trends-table', {{data: {json.dumps(AGE)}}})")
        time.sleep(5)
        click_tab(tools, "As printed")
        time.sleep(4)
        title = printed_title(tools)
        results.append(("Over time pick -> As printed shows its newest printing",
                        "Age of Head of Household" in title and "FY2024" in title, title))
        shot(tools, "printed_follows_over_time.png")

        # 2. a different Over time pick moves it again
        evaluate(tools, f"window.dash_clientside.set_props('trends-table', {{data: {json.dumps(BILLS)}}})")
        time.sleep(5)
        title = printed_title(tools)
        results.append(("a new Over time pick -> As printed moves with it", "Bills Paid by Method" in title and "FY2024" in title, title))

        # 3. a table named in the address wins, and Over time opens its title
        tools.send("Page.navigate", url=BASE + "/trends?tab=printed&table=FY2019%3AB.7")
        time.sleep(8)
        title, picked = printed_title(tools), session_store(tools, "trends-table")
        results.append(("?table= opens that printing; Over time opens its title", "FY2019" in title and picked == AGE,
                        f"{title}; Over time: {picked}"))

        # 4. the viewer opens at 100%
        tools.send("Page.navigate", url=BASE + "/viewer?doc=FY2023&page=82")
        time.sleep(8)
        probe = evaluate(tools, """(() => { const f = document.querySelector('iframe.pdf-frame'); if (!f) return 'no frame';
            const app = f.contentWindow.PDFViewerApplication; if (!app || !app.pdfDocument) return 'not loaded';
            return JSON.stringify({page: app.pdfViewer.currentPageNumber, scale: app.pdfViewer.currentScale,
                                   value: app.pdfViewer.currentScaleValue}); })()""")
        info = json.loads(probe) if probe and probe.startswith("{") else {}
        results.append(("the viewer opens a PDF at 100% zoom", info.get("scale") == 1 and info.get("page") == 82, str(probe)))
        shot(tools, "viewer_100.png")
    finally:
        proc.kill()
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    return 0 if results and all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
