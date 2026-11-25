"""Drive the AI chat in headless Chrome against the real model and check its newer features (stdlib only).

    .venv/Scripts/python.exe scripts/serve_check.py --ai      # in another terminal (mock data, the model in .env)
    .venv/Scripts/python.exe scripts/ai_features_check.py      # writes screenshots/ai_*.png and prints each check

As the analyst on the AI assistant page: a question about published values (its answer streams in; under it, the report
pages its numbers were printed on, a rating and follow-ups), 👍, a follow-up sent by clicking it and then stopped, and a
change it prepares (saved only by "Save as draft"). As the viewer: the explain pop-up on a report page in the viewer.
Content-Security-Policy violations are collected on every page. A local model takes a few minutes for the whole run.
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
sys.path.insert(0, str(ROOT / "scripts"))

try:
    sys.stdout.reconfigure(encoding="utf-8")  # the checks print emoji; the Windows console defaults to cp1252
except AttributeError:
    pass

from screenshots import BASE, OUT, DevTools, login  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

WATCH = ("window.__csp = []; document.addEventListener('securitypolicyviolation', "
         "e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));")
results: list[tuple[bool, str]] = []


def check(ok: bool, what: str) -> None:
    """Record and print one check."""
    results.append((bool(ok), what))
    print(("PASS " if ok else "FAIL ") + what, flush=True)


class Browser:
    """One headless Chrome signed in as `user`."""

    def __init__(self, user: str, port: int):
        self.profile = tempfile.mkdtemp(prefix="cx-chrome-")
        self.proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--remote-debugging-port={port}",
                                      f"--user-data-dir={self.profile}", "--window-size=1440,1000", "about:blank"])
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                break
            except OSError:
                time.sleep(0.2)
        self.tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        self.tools.send("Network.enable")
        self.tools.send("Network.setCookie", name="cx_session", value=login(user), domain="127.0.0.1", path="/")
        self.tools.send("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
        self.tools.send("Page.enable")
        self.tools.send("Page.addScriptToEvaluateOnNewDocument", source=WATCH)

    def go(self, path: str, settle: float = 5) -> None:
        """Open a page and let Dash draw it."""
        self.tools.send("Page.navigate", url=BASE + path)
        time.sleep(settle)

    def js(self, expression: str):
        """Evaluate `expression` in the page and return its value."""
        out = self.tools.send("Runtime.evaluate", expression=expression, returnByValue=True)
        return (out.get("result") or {}).get("value")

    def wait(self, expression: str, seconds: float, every: float = 1.0) -> bool:
        """Wait until `expression` is truthy in the page (or give up after `seconds`)."""
        end = time.time() + seconds
        while time.time() < end:
            if self.js(expression):
                return True
            time.sleep(every)
        return False

    def type_and_send(self, box: str, button: str, text: str) -> None:
        """Type into a React-controlled textarea and press its Send button."""
        self.js(f"""(() => {{ const box = document.getElementById({json.dumps(box)});
            const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
            set.call(box, {json.dumps(text)}); box.dispatchEvent(new Event('input', {{bubbles: true}}));
            setTimeout(() => document.getElementById({json.dumps(button)}).click(), 300); }})()""")

    def shot(self, name: str) -> None:
        """Save the page as screenshots/<name>."""
        png = self.tools.send("Page.captureScreenshot", format="png")["data"]
        (OUT / name).write_bytes(base64.b64decode(png))
        print("wrote", OUT / name, flush=True)

    def csp(self) -> list:
        """CSP violations reported on this page so far."""
        return self.js("window.__csp || []") or []

    def close(self) -> None:
        """Quit Chrome."""
        self.proc.kill()


LAST = "document.querySelector('#ai-log .ai-row:last-child')"


def analyst() -> None:
    """The full assistant page: sources, rating, follow-ups, Stop, and a prepared change."""
    b = Browser("analyst", 9334)
    try:
        b.go("/assistant")
        b.type_and_send("ai-input", "ai-send", "What were the Periodicals values by year in the total mail volume table? Look them up with get_values.")
        streamed = b.wait("!!document.querySelector('#ai-log .ai-partial')", 240, every=0.5)
        if streamed:
            b.shot("ai_streaming.png")
        check(streamed, "the answer streams into the chat while it's written")
        done = b.wait(f"!!document.querySelector('#ai-log .ai-rating')", 420)
        check(done, "the answer arrived with a rating row")
        b.shot("ai_answer_sources.png")
        sources = b.js("[...document.querySelectorAll('#ai-log .ai-source')].map(a => a.getAttribute('href'))") or []
        check(bool(sources) and all(s.startswith("/viewer?doc=") for s in sources), f"checked numbers link to their report pages: {sources[:3]}")
        follows = b.js("[...document.querySelectorAll('#ai-log .ai-follow')].map(x => x.textContent)") or []
        check(bool(follows), f"follow-up buttons under the answer: {follows}")
        b.js("document.querySelector('#ai-log .ai-rate[title^=\"This answer was helpful\"]').click()")
        check(b.wait("!!document.querySelector('#ai-log .ai-rate.is-chosen')", 10), "👍 is remembered on the answer")
        if follows:
            b.js("document.querySelector('#ai-log .ai-follow').click()")
            check(b.wait("!!document.querySelector('#ai-log .ai-stop')", 30), "a follow-up click sends itself (a task starts, with Stop)")
            time.sleep(2)
            b.js("document.querySelector('#ai-log .ai-stop').click()")
            check(b.wait("document.querySelector('#ai-log').innerText.includes('You stopped this task')", 20), "Stop ends the task with a notice")
            b.shot("ai_stopped.png")
        b.type_and_send("ai-input", "ai-send", "Add a new table typed here as a draft request: title 'Check table', report FY2030, fiscal year 2030, "
                        "table number 9.9, one column '2030', rows Letters = 12 and Cards = 3. Don't submit it.")
        card = b.wait("!!document.querySelector('#ai-log .ai-proposal')", 480)
        check(card, "the change is prepared as a card with Save / Submit")
        if card:
            b.shot("ai_proposal.png")
            b.js("[...document.querySelectorAll('#ai-log .ai-prop-btn')].find(x => x.textContent.includes('Save as draft')).click()")
            check(b.wait("document.querySelector('#ai-log .ai-proposal').innerText.includes('Saved as draft request')", 20),
                  "Save as draft saves it (and the card says which request)")
            b.shot("ai_proposal_saved.png")
        check(not b.csp(), f"no CSP violations on the assistant page: {b.csp()}")
    finally:
        b.close()


def viewer() -> None:
    """The explain pop-up on a report page open in the viewer."""
    b = Browser("viewer", 9335)
    try:
        b.go("/library", 4)
        report = b.js("(document.querySelector('a[href^=\"/viewer?doc=\"]') || {}).getAttribute && "
                      "document.querySelector('a[href^=\"/viewer?doc=\"]').getAttribute('href')") or "/viewer?doc=FY2024&page=12"
        page = report.split("&page=")[0] + "&page=12"
        b.go(page, 6)
        b.js("if (!document.getElementById('aio').classList.contains('is-open')) document.getElementById('aio-toggle').click();")
        time.sleep(1)
        b.type_and_send("aio-input", "aio-send", "What does this page say?")
        done = b.wait("!!document.querySelector('#aio-log .ai-rating')", 420)
        check(done, f"explain answered about the report page ({page})")
        text = b.js("document.querySelector('#aio-log').innerText") or ""
        check("page 12" in text.lower() or "12" in text, "its answer is about page 12")
        b.shot("ai_explain_report_page.png")
        check(not b.csp(), f"no CSP violations on the viewer: {b.csp()}")
    finally:
        b.close()


def main() -> int:
    """Run both walkthroughs; exit 1 if any check failed."""
    OUT.mkdir(exist_ok=True)
    analyst()
    viewer()
    failed = [w for ok, w in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
