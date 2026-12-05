"""Check, in headless Chrome on the live data, that clicking links in the dashboard stays in the same tab.

    .venv/Scripts/python.exe scripts/serve_check.py 8063 --live           # in another terminal (a throwaway copy of the live data)
    set CHECK_URL=http://127.0.0.1:8063 && .venv/Scripts/python.exe scripts/same_tab_check.py

1. Trends -> All series: clicking a series in the table opens it in this tab (Dash's DataTable used to open a new one).
2. Trends -> Values: a "Printed on" page link in the values table opens the viewer in this tab.
For each, a click must not create a new browser tab (Target.targetCreated) and must change this tab's address.
Screenshots go to screenshots/checks/.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.printed_follow_check import evaluate, shot  # noqa: E402
from scripts.screenshots import BASE, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

PORT = 9338


def tab_count() -> int:
    """How many page tabs the browser has open."""
    return sum(1 for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")


def click_link(tools: DevTools, selector: str) -> str:
    """Click the first link matching `selector` (a real mouse click at its centre); returns its text and href."""
    box = evaluate(tools, f"""(() => {{ const a = document.querySelector({json.dumps(selector)}); if (!a) return null;
        a.scrollIntoView({{block: 'center'}}); const r = a.getBoundingClientRect();
        return JSON.stringify({{x: r.left + r.width / 2, y: r.top + r.height / 2, text: a.innerText, href: a.getAttribute('href'),
                                target: a.getAttribute('target')}}); }})()""")
    if not box:
        return ""
    info = json.loads(box)
    for kind in ("mousePressed", "mouseReleased"):
        tools.send("Input.dispatchMouseEvent", type=kind, x=info["x"], y=info["y"], button="left", clickCount=1)
    return f"{info['text']!r} -> {info['href']} (target={info['target']})"


def check(tools: DevTools, results: list, name: str, url: str, open_tab: str, selector: str, shot_name: str) -> None:
    """Load `url`, open `open_tab`, click the first `selector` link; record whether it stayed in this tab and moved."""
    tools.send("Page.navigate", url=BASE + url)
    time.sleep(9)
    if open_tab:
        evaluate(tools, f"[...document.querySelectorAll('[role=tab]')].find(t => t.innerText.trim() === {json.dumps(open_tab)}).click()")
        time.sleep(3)
    before_tabs, before_url = tab_count(), evaluate(tools, "location.href")
    clicked = click_link(tools, selector)
    time.sleep(5)
    after_tabs, after_url = tab_count(), evaluate(tools, "location.href")
    ok = bool(clicked) and after_tabs == before_tabs and after_url != before_url
    results.append((name, ok, f"{clicked}; tabs {before_tabs}->{after_tabs}; now at {after_url.replace(BASE, '')}"))
    shot(tools, shot_name)


def main() -> int:
    """Run the checks; exits non-zero on any failure."""
    profile = tempfile.mkdtemp(prefix="cx-chrome-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--remote-debugging-port={PORT}",
                             f"--user-data-dir={profile}", "--window-size=1440,1000", "about:blank"])
    results: list[tuple[str, bool, str]] = []
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Page.enable")
        tools.send("Network.enable")
        tools.send("Network.setCookie", name="cx_session", value=login("analyst"), domain="127.0.0.1", path="/")
        tools.send("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
        check(tools, results, "Trends -> All series: a series link stays in this tab", "/trends?tab=all", "",
              "#ins-table .dash-cell a", "same_tab_all_series.png")
        check(tools, results, "Trends -> Values: a PDF page link stays in this tab", "/trends?tab=values", "",
              "#trends-values .dash-cell a", "same_tab_values.png")
    finally:
        proc.kill()
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    return 0 if results and all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
