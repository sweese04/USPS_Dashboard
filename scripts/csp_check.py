"""Check the security and privacy settings don't break the dashboard in a real browser (stdlib only).

    python scripts/serve_check.py            # in another terminal
    python scripts/csp_check.py              # prints each page's result; writes screenshots/activity_log.png, login.png, privacy.png

Opens each main page in headless Chrome as an account that can see it, and reports any Content-Security-Policy
violation the browser raised, whether Dash rendered the page, how many Plotly charts drew, whether the self-hosted
fonts loaded, and any request to another site (there should be none). The analyst pass checks that pages still work
with the callback map trimmed to what that role can open. Finally it checks that signing out empties the tab's
session storage (where the AI chat lives). Exits non-zero on any problem.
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

NOT_DASH = ("/login", "/privacy")  # plain HTML pages: no Dash app to wait for
PAGES = {
    "guest": ["/login", "/privacy"],
    "analyst": ["/dashboard", "/dashboard?tab=topics", "/dashboard?tab=whatif", "/trends", "/assistant", "/requests", "/files"],
    "root": ["/dashboard", "/dashboard?tab=topics", "/topics/mail-received", "/trends?tab=printed", "/trends", "/trends?forecast=on&tab=category", "/reports", "/add-data", "/builder",
             "/requests", "/versions", "/users", "/assistant", "/audit", "/library", "/viewer?doc=FY2024&page=12"],
}
WATCH = ("window.__csp = []; document.addEventListener('securitypolicyviolation', "
         "e => window.__csp.push(e.violatedDirective + ' ' + (e.blockedURI || 'inline') + ' ' + (e.sourceFile || '') + ':' + e.lineNumber));")
PROBE = ("JSON.stringify({csp: window.__csp || [], rendered: !document.querySelector('._dash-loading') "
         "&& document.querySelectorAll('#react-entry-point *').length > 20, charts: document.querySelectorAll('.js-plotly-plot .main-svg').length, "
         "fonts: document.fonts.check('700 16px Cinzel') && document.fonts.check(\"16px 'Libre Franklin'\"), "
         "external: performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin) && !n.startsWith('data:'))})")
SCREENSHOTS = {"/audit": "activity_log.png", "/login": "login.png", "/privacy": "privacy.png"}


def _sign_out_clears_storage(tools: DevTools) -> list[str]:
    """Put something in session storage on a dashboard page, sign out, and check the sign-in page finds it gone."""
    tools.send("Page.navigate", url=BASE + "/dashboard?tab=topics")
    time.sleep(5)
    tools.send("Runtime.evaluate", expression="sessionStorage.setItem('cx-check', 'left behind')")
    tools.send("Page.navigate", url=BASE + "/logout")
    time.sleep(4)
    left = tools.send("Runtime.evaluate", expression="JSON.stringify([location.pathname, sessionStorage.length])")["result"]["value"]
    where, count = json.loads(left)
    ok = where == "/login" and count == 0
    print(f"{'ok ' if ok else 'BAD'} sign-out clears session storage (now on {where}, {count} item(s) left)")
    # Without Clear-Site-Data (plain HTTP on a network address ignores it), the sign-in page's signin.js must do it alone:
    # reloading /login sends no such header.
    tools.send("Runtime.evaluate", expression="sessionStorage.setItem('cx-check', 'left behind')")
    tools.send("Page.navigate", url=BASE + "/login")
    time.sleep(3)
    alone = tools.send("Runtime.evaluate", expression="sessionStorage.length")["result"]["value"]
    print(f"{'ok ' if alone == 0 else 'BAD'} the sign-in page clears session storage by itself ({alone} item(s) left)")
    return [] if ok and alone == 0 else ["sign-out storage"]


def check(cookie: str, paths: list[str], width: int = 1440, height: int = 1000, storage_check: bool = False) -> list[str]:
    """Open `paths` in headless Chrome with `cookie`; print each page's result and return the paths with problems."""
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
            ok = not result["csp"] and (result["rendered"] or path in NOT_DASH) and result["fonts"] and not result["external"]
            print(f"{'ok ' if ok else 'BAD'} {path:<24} charts={result['charts']:<3} fonts={'ok' if result['fonts'] else 'MISSING':<7} "
                  f"external={result['external'] or 'none'} csp={result['csp'] or 'none'}")
            if not ok:
                problems.append(path)
            if path in SCREENSHOTS:
                metrics = tools.send("Page.getLayoutMetrics")
                full = min(int(metrics["cssContentSize"]["height"]), 4000)
                png = tools.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                                 clip={"x": 0, "y": 0, "width": width, "height": full, "scale": 1})["data"]
                (OUT / SCREENSHOTS[path]).write_bytes(base64.b64decode(png))
                print("wrote", OUT / SCREENSHOTS[path])
        if storage_check:
            problems += _sign_out_clears_storage(tools)
    finally:
        proc.kill()
    return problems


def main() -> int:
    """Check every role's pages; non-zero exit on any problem."""
    OUT.mkdir(exist_ok=True)
    problems = [p for user, paths in PAGES.items() for p in check(login(user), paths, storage_check=user == "analyst")]
    print("CSP check:", "all pages clean" if not problems else f"problems on {', '.join(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
