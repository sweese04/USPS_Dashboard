"""Screenshot outside web pages for design reference (stdlib only; reuses the screenshot script's DevTools client).

    .venv/Scripts/python.exe scripts/reference_shots.py NAME URL [WAIT_SECONDS] [--links PATTERN]

Opens URL in headless Chrome (no cookies, no account), waits for it to draw, and saves screenshots/reference/NAME.png
(the full page, up to 6000 px tall) and NAME_top.png (the first screen). With --links, also prints the page's links whose
address contains PATTERN, to pick pages to look at next. Only for public pages; nothing is sent but the page request.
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
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

from screenshots import DevTools  # noqa: E402
from utils.chrome_pdf import find_browser  # noqa: E402

OUT = ROOT / "screenshots" / "reference"


def main(argv: list[str]) -> None:
    """Take the screenshots (and list matching links) for one page."""
    pattern = argv[argv.index("--links") + 1] if "--links" in argv else None
    args = [a for i, a in enumerate(argv) if a != "--links" and (i == 0 or argv[i - 1] != "--links")]
    name, url = args[0], args[1]
    wait = float(args[2]) if len(args) > 2 else 12
    OUT.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="cx-ref-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=9340",
                             f"--user-data-dir={profile}", "--window-size=1440,1000", "about:blank"])
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9340/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
        tools.send("Page.navigate", url=url)
        time.sleep(wait)
        for y in range(0, 6000, 900):  # scroll through once so lazy images load
            tools.send("Runtime.evaluate", expression=f"window.scrollTo(0, {y})")
            time.sleep(0.6)
        tools.send("Runtime.evaluate", expression="window.scrollTo(0, 0)")
        time.sleep(1.5)
        top = tools.send("Page.captureScreenshot", format="png")["data"]
        (OUT / f"{name}_top.png").write_bytes(base64.b64decode(top))
        metrics = tools.send("Page.getLayoutMetrics")
        height = min(int(metrics["cssContentSize"]["height"]), 6000)
        full = tools.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                          clip={"x": 0, "y": 0, "width": 1440, "height": height, "scale": 1})["data"]
        (OUT / f"{name}.png").write_bytes(base64.b64decode(full))
        print(f"wrote {OUT / name}.png ({height}px) and {name}_top.png")
        if pattern:
            links = tools.send("Runtime.evaluate", returnByValue=True, expression=(
                "JSON.stringify([...new Set([...document.querySelectorAll('a')].map(a => a.href + ' | ' + a.innerText.trim().slice(0, 80))"
                f".filter(t => t.includes({json.dumps(pattern)})))])"))
            for line in json.loads((links.get("result") or {}).get("value") or "[]")[:40]:
                print(line)
    finally:
        proc.kill()


if __name__ == "__main__":
    main(sys.argv[1:])
