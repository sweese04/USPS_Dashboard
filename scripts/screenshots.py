"""Screenshot dashboard pages as different accounts, for visual checks (stdlib only).

    python scripts/serve_check.py            # in another terminal
    python scripts/screenshots.py            # writes screenshots/*.png
    python scripts/screenshots.py my_files   # only shots whose file name contains "my_files"

With the server started with GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / AUTH_MODE=both, set
CHECK_GOOGLE=1 here to take the Google sign-in shots instead (login_google.png, my_files_drive.png).

Signs in through the real login form, hands the session cookie to headless
Chrome over the DevTools protocol, and saves each page to screenshots/.
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.chrome_pdf import find_browser  # noqa: E402

BASE = os.environ.get("CHECK_URL", "http://127.0.0.1:8061")
OUT = ROOT / "screenshots"
PASSWORD = "check-pass-1"

# Paste into Add data's text box (React-controlled, so set it through the native setter) and read it.
PASTE_JS = r"""
const box = document.getElementById('ad-paste');
const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
setter.call(box, 'Total Mail Volume: FY 2023 to 2025\n(Billions of Pieces)\nClass\t2025\nFirst-class mail\t44.0\nMarketing Mail\t59.0\nPeriodical\t4.1');
box.dispatchEvent(new Event('input', {bubbles: true}));
setTimeout(() => document.getElementById('ad-read-paste').click(), 300);
"""
PASTE_MODE_JS = "document.querySelectorAll('#ad-mode input')[1].click();"
# My files: open the seeded folder, then select the chart in it so its preview shows.
OPEN_FOLDER_JS = "[...document.querySelectorAll('#files-table td')].find(td => td.textContent.includes('📁')).click();"
PICK_CHART_JS = "[...document.querySelectorAll('#files-table td')].find(td => td.textContent.includes('📈')).click();"
# Give the AI assistant a task (needs `serve_check.py --ai` and a running model), then wait for it.
ASK_JS = r"""
const box = document.getElementById('ai-input');
const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
setter.call(box, 'Find the published table about total mail volume and chart First-Class Mail and Periodicals over the years.');
box.dispatchEvent(new Event('input', {bubbles: true}));
setTimeout(() => document.getElementById('ai-send').click(), 300);
"""

def pick(store: str, value: str) -> str:
    """Script: choose a picker's value (kept in session storage under its store id) and reload the page with it."""
    return f"sessionStorage.setItem({json.dumps(store)}, {json.dumps(json.dumps(value))}); location.reload();"


SWAP_JS = "document.querySelector('[id$=\"-tg-card-0\"]:not([hidden])').click();"  # Graphs tab: bring the first card up top

# Open the pop-up chat (only if it isn't open already: the tab remembers it, so a plain click could close it again).
OPEN_AIO_JS = "if (!document.getElementById('aio').classList.contains('is-open')) document.getElementById('aio-toggle').click();"


def ask_aio(text: str) -> str:
    """Script: type a question into the pop-up chat and send it."""
    return ("(() => { const box = document.getElementById('aio-input');"
            " const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;"
            f" set.call(box, {json.dumps(text)}); box.dispatchEvent(new Event('input', {{bubbles: true}}));"
            " setTimeout(() => document.getElementById('aio-send').click(), 400); })();")


# What if: type the first example question and build the scenario (the AI model answers in the background).
ASK_WHATIF_JS = ("(() => { const box = document.getElementById('whatif-q');"
                 " const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;"
                 " set.call(box, 'What if USPS becomes the main carrier again and people use the internet less?');"
                 " box.dispatchEvent(new Event('input', {bubbles: true}));"
                 " setTimeout(() => document.getElementById('whatif-go').click(), 600); })();")


# Make a graph: paste a small table, say what to show, and let the AI pick.
_TEXT_SETTER = ("(el, v) => { const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;"
                " Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v); el.dispatchEvent(new Event('input', {bubbles: true})); }")
MG_PASTE_JS = (f"({_TEXT_SETTER})(document.getElementById('mg-paste'), "
               + json.dumps("Mail per household\t2019\t2020\t2021\t2022\t2023\nLetters\t32\t30\t28\t27\t25\n"
                            "Packages\t4.1\t5.6\t6.0\t6.2\t6.4\nAdvertising\t45\t38\t40\t39\t36\n") + ")")
MG_WISH_JS = f"({_TEXT_SETTER})(document.getElementById('mg-wish'), 'how packages grew while letters fell')"


SHOTS = {
    "guest": [("/login", "login.png", None)],
    "analyst": [
        ("/dashboard", "dashboard_outlook.png", ["WAIT:8"]),
        ("/dashboard?tab=mine", "dashboard.png", None),
        ("/dashboard?tab=topics", "topics.png", None),
        ("/dashboard?tab=whatif", "dashboard_whatif_built.png", ["WAIT:2", ASK_WHATIF_JS, "WAIT:150"]),
        ("/dashboard?tab=whatif", "dashboard_whatif.png", ["WAIT:3", "document.querySelector('#whatif-assumptions').open = true", "WAIT:1"]),
        ("/dashboard?tab=mine", "dashboard_customise.png", ["WAIT:3", "document.getElementById('dash-customise').click()", "WAIT:3",
                                                   "Array.from(document.querySelectorAll('.dcard-btn')).find(b => b.textContent.includes('Edit')).click()",
                                                   "WAIT:3"]),
        ("/trends?tab=insights", "trends_insights.png", ["WAIT:6"]),
        ("/trends?tab=all", "trends_all_series.png", ["WAIT:6"]),
        ("/dashboard?tab=topics", "nav_expanded.png", ["WAIT:2", "document.getElementById('nav-toggle').click()", "WAIT:2"]),
        ("/topics/mail-received", "topic_detail.png", None),
        ("/topics/mail-received?tab=printed", "topic_printed_converted.png", ["WAIT:3"]),
        ("/dashboard?tab=about", "dashboard_about.png", None),
        ("/quality?tab=revisions", "quality_revisions.png", ["WAIT:3"]),
        ("/trends?tab=printed", "trends_printed.png", None),
        ("/trends", "trends.png", None),
        ("/trends?forecast=on", "trends_forecast.png", None),
        ("/trends?tab=category", "trends_category.png", None),
        ("/trends?tab=printed", "graphs_table_a2_8.png", [pick("tables-table", "FY2015:A2-8"), "WAIT:8"]),
        ("/trends?tab=printed", "graphs_table_a2_8_swapped.png", [pick("tables-table", "FY2015:A2-8"), "WAIT:8",
                                                                               "document.getElementById('tables-tg-card-0').click();", "WAIT:4"]),
        ("/trends?tab=printed", "graphs_table_4_1.png", [pick("tables-table", "FY2010:4.1"), "WAIT:8"]),
        ("/trends", "graphs_trends_a2_8.png", [pick("trends-table", "first class mail industry mail to households"), "WAIT:8"]),
        ("/trends", "graphs_trends_volume.png", [pick("trends-table", "total mail volume"), "WAIT:8"]),
        ("/trends", "trends_card_swapped.png", [pick("trends-table", "total mail volume"), "WAIT:8",
                                                "document.getElementById('trends-tg-card-1').click();", "WAIT:4"]),
        ("/trends?forecast=on", "graphs_forecast_volume.png", [pick("trends-table", "total mail volume"), "WAIT:10"]),
        ("/trends?tab=printed", "aio_open.png", [pick("tables-table", "FY2015:A2-8"), "WAIT:8", OPEN_AIO_JS, "WAIT:2"]),
        ("/trends?tab=printed", "aio_answer.png", [pick("tables-table", "FY2015:A2-8"), "WAIT:8", OPEN_AIO_JS,
                                                  ask_aio("What does the featured graph show for banks?"), "WAIT:240"]),
        ("/reports", "reports.png", None),
        ("/add-data", "add_data_paste.png", [PASTE_MODE_JS, PASTE_JS]),
        ("/builder", "make_a_graph.png", None),
        ("/builder", "make_a_graph_pasted.png", [MG_PASTE_JS, "WAIT:6", MG_WISH_JS, "WAIT:2",
                                                 "document.getElementById('mg-ai').click()", "WAIT:90"]),
        ("/files", "my_files.png", None),
        ("/files", "my_files_chart.png", [OPEN_FOLDER_JS, PICK_CHART_JS, "WAIT:5"]),
        ("/dashboard?tab=topics", "aio_panel.png", ["WAIT:2", OPEN_AIO_JS, "WAIT:1"]),
        ("/assistant", "assistant_empty.png", None),
        ("/assistant", "assistant_chat.png", [ASK_JS, "WAIT:75"]),
    ],
    "reviewer": [("/requests?id=1", "request_review.png", None), ("/requests?id=2", "request_graph.png", None)],
    "admin": [("/versions", "data_versions.png", None), ("/users", "users_root.png", None)],
    "viewer": [("/dashboard", "outlook_viewer.png", ["WAIT:8"]), ("/dashboard?tab=topics", "topics_viewer.png", None),
               ("/topics/bills-paid-by-method", "aio_explain_viewer.png", ["WAIT:2", OPEN_AIO_JS, ask_aio("What does this graph show?"), "WAIT:150"])],
}


# Google mode (CHECK_GOOGLE=1): the sign-in page with its Google button, and My files' Google Drive panel.
GOOGLE_SHOTS = {"guest": [("/login", "login_google.png", None)], "analyst": [("/files", "my_files_drive.png", None)]}


def login(user: str) -> str:
    """Sign in as `user` (password PASSWORD) and return its session cookie value; "guest" returns a cookie that isn't valid."""
    if user == "guest":
        return "signed-out"  # not a valid session: pages redirect to the login form
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    html = opener.open(BASE + "/login").read().decode()
    csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    opener.open(BASE + "/login", urllib.parse.urlencode({"csrf": csrf, "username": user, "password": PASSWORD, "next": "/"}).encode())
    return next(c.value for c in jar if c.name == "cx_session")


class DevTools:
    """Just enough of a WebSocket client to send DevTools commands."""

    def __init__(self, url: str):
        u = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port))
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(1)
        self.n = 0

    def _recv(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            out += self.sock.recv(n - len(out))
        return out

    def send(self, method: str, **params) -> dict:
        """Send one DevTools command over the WebSocket (masked, as clients must) and return its result, skipping events."""
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        size = len(data)
        head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size) if size < 65536
                                 else bytes([0x80 | 127]) + struct.pack(">Q", size))
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        while True:
            msg = self._read()
            if msg.get("id") == self.n:
                return msg.get("result", msg)

    def _read(self) -> dict:
        data = b""
        while True:
            b1, b2 = self._recv(2)
            size = b2 & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._recv(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._recv(8))[0]
            data += self._recv(size)
            if b1 & 0x80:
                return json.loads(data)


def shoot(cookie: str, shots: list, width: int = 1440, height: int = 1000) -> None:
    """Open headless Chrome with the session cookie and save each (path, file name, actions) in `shots` under screenshots/."""
    profile = tempfile.mkdtemp(prefix="cx-chrome-")
    proc = subprocess.Popen([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=9333",
                             f"--user-data-dir={profile}", f"--window-size={width},{height}", "about:blank"])
    try:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json"))
                break
            except OSError:
                time.sleep(0.2)
        tools = DevTools(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        tools.send("Network.enable")
        tools.send("Network.setCookie", name="cx_session", value=cookie, domain="127.0.0.1", path="/")
        tools.send("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        for path, name, scripts in shots:
            tools.send("Page.navigate", url=BASE + path)
            time.sleep(6)
            for js in scripts or []:
                if js.startswith("WAIT:"):  # let a slow step (the AI model) finish
                    time.sleep(float(js[5:]))
                    continue
                tools.send("Runtime.evaluate", expression=js)
                time.sleep(2.5)
            metrics = tools.send("Page.getLayoutMetrics")
            full = min(int(metrics["cssContentSize"]["height"]), 4000)
            png = tools.send("Page.captureScreenshot", format="png", captureBeyondViewport=True,
                             clip={"x": 0, "y": 0, "width": width, "height": full, "scale": 1})["data"]
            (OUT / name).write_bytes(base64.b64decode(png))
            print("wrote", OUT / name)
    finally:
        proc.kill()


def main() -> None:
    """Take every shot, or only those whose file name contains one of the words given on the command line."""
    OUT.mkdir(exist_ok=True)
    wanted = sys.argv[1:]
    for user, shots in (GOOGLE_SHOTS if os.environ.get("CHECK_GOOGLE") else SHOTS).items():
        shots = [s for s in shots if not wanted or any(w in s[1] for w in wanted)]
        if shots:
            shoot(login(user), shots)


if __name__ == "__main__":
    main()
