"""Check the security headers don't break the dashboard in a real browser (stdlib only).

    python scripts/serve_check.py            # in another terminal
    python scripts/csp_check.py              # prints each page's result; writes screenshots/activity_log.png

Opens each main page in headless Chrome as an account that can see it, and
reports any Content-Security-Policy violation the browser raised, whether Dash
rendered the page, and how many Plotly charts drew. Exits non-zero on a violation.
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

from scripts.screenshots import BASE, OUT, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

PAGES = {
    "guest": ["/login"],
    "root": ["/", "/topics", "/topics/mail-received", "/overview", "/tables", "/compare", "/insights", "/reports", "/add-data", "/builder",
             "/requests", "/versions", "/users", "/assistant", "/audit"],
}
WATCH = ("window.__csp = []; document.addEventListener('securitypolicyviolation', "
         "e => window.__csp.push(e.violatedDirective + ' ' + (e.blockedURI || 'inline') + ' ' + (e.sourceFile || '') + ':' + e.lineNumber));")
PROBE = ("JSON.stringify({csp: window.__csp || [], rendered: !document.querySelector('._dash-loading') "
         "&& document.querySelectorAll('#react-entry-point *').length > 20, charts: document.querySelectorAll('.js-plotly-plot .main-svg').length})")


def check(cookie: str, paths: list[str], width: int = 1440, height: int = 1000) -> list[str]:
    problems = []
    profile = tempfile.mkdtemp(prefix="cx-chrome-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=9334",
                             f"--user-data-dir={profile}", f"--window-size={width},{height}", "about:blank"])
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9334/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Network.enable")
        tools.send("Page.enable")
        tools.send("Network.setCookie", name="cx_session", value=cookie, domain="127.0.0.1", path="/")
        tools.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
        tools.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        for path in paths:
            tools.send("Page.navigate", url=BASE + path)
            time.sleep(7)
            result = json.loads(tools.send("Runtime.evaluate", expression=PROBE)["result"]["value"])
            ok = not result["csp"] and (result["rendered"] or path == "/login")
            print(f"{'ok ' if ok else 'BAD'} {path:<24} charts={result['charts']:<3} csp={result['csp'] or 'none'}")
            if not ok:
                problems.append(path)
            if path == "/audit":
                metrics = tools.send("Page.getLayoutMetrics")
                full = min(int(metrics["cssContentSize"]["height"]), 4000)
                png = tools.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                                 clip={"x": 0, "y": 0, "width": width, "height": full, "scale": 1})["data"]
                (OUT / "activity_log.png").write_bytes(base64.b64decode(png))
                print("wrote", OUT / "activity_log.png")
    finally:
        proc.kill()
    return problems


def main() -> int:
    OUT.mkdir(exist_ok=True)
    problems = [p for user, paths in PAGES.items() for p in check(login(user), paths)]
    print("CSP check:", "all pages clean" if not problems else f"problems on {', '.join(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
