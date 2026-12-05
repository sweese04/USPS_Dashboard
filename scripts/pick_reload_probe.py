"""Probe: after a full page load, with another pick already in session storage, does /trends?pick=<title> open that table on
Over time, and does /trends?tab=printed&table=<id> open that table's title there? (The race in docs/DEVELOPMENT.md §10: the
shell's refresh can reach the table picker before its own first call.)

    .venv/Scripts/python.exe scripts/serve_check.py --live      # in another terminal
    .venv/Scripts/python.exe scripts/pick_reload_probe.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.printed_follow_check import AGE, BILLS, evaluate, session_store  # noqa: E402
from scripts.screenshots import BASE, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402


def main() -> int:
    """Load Trends with one pick, then reload it with ?pick=, then with ?table=; print what Over time ends up on each time."""
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--remote-debugging-port=9338",
                             f"--user-data-dir={tempfile.mkdtemp(prefix='cx-chrome-')}", "about:blank"])
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9338/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Page.enable")
        tools.send("Network.setCookie", name="cx_session", value=login("analyst"), domain="127.0.0.1", path="/")
        tools.send("Page.navigate", url=BASE + "/trends?tab=chart")
        time.sleep(8)
        evaluate(tools, f"window.dash_clientside.set_props('trends-table', {{data: {json.dumps(BILLS)}}})")
        time.sleep(3)
        print("before:", session_store(tools, "trends-table"))
        tools.send("Page.navigate", url=f"{BASE}/trends?tab=chart&pick={quote(AGE)}")
        time.sleep(8)
        got = session_store(tools, "trends-table")
        print("after full load with ?pick=:", got, "OK" if got == AGE else "(the address pick was ignored)")
        evaluate(tools, f"window.dash_clientside.set_props('trends-table', {{data: {json.dumps(BILLS)}}})")
        time.sleep(3)
        tools.send("Page.navigate", url=f"{BASE}/trends?tab=printed&table=FY2019%3AB.7")
        prev = 0
        for second in (2, 4, 6, 9, 12):
            time.sleep(second - (0 if second == 2 else prev))
            prev = second
            named = evaluate(tools, "(document.getElementById('trends-cat-table') || {}).innerText")
            print(f"  {second:>2}s after ?table=: stored {session_store(tools, 'trends-table')!r}; Category tracker names {named!r}")
        last = session_store(tools, "trends-table")
        return 0 if got == AGE and last == AGE else 1
    finally:
        proc.kill()


if __name__ == "__main__":
    sys.exit(main())
