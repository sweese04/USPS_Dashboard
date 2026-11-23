"""Download the dashboard's two web fonts once, so pages load them from this server instead of Google.

    .venv/Scripts/python.exe scripts/fetch_fonts.py

Cinzel (titles) and Libre Franklin (body text) are both under the SIL Open Font License, which allows
self-hosting. The script asks Google Fonts for the stylesheet (with a generic browser user agent, so it
gets WOFF2 files), saves every font file it names into dashboard/assets/fonts/, and writes
dashboard/assets/fonts/fonts.css pointing at the local copies. Users' browsers then never contact
Google (no IP address or browser details shared), and the CSP doesn't need Google's domains.
Re-run it only to change weights or refresh the files; the results are committed.
"""
from __future__ import annotations

import hashlib
import re
import urllib.request
from pathlib import Path

FAMILIES = "family=Cinzel:wght@500;600;700&family=Libre+Franklin:wght@400;500;600;700;800&display=swap"
SOURCE = f"https://fonts.googleapis.com/css2?{FAMILIES}"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
OUT = Path(__file__).resolve().parent.parent / "dashboard" / "assets" / "fonts"
URL_RE = re.compile(r"url\((https://fonts\.gstatic\.com/[^)]+)\)")


def fetch(url: str) -> bytes:
    """The body at `url` (fixed Google Fonts addresses only)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310 (fixed https URLs)
        return resp.read()


def main() -> None:
    """Fetch the stylesheet and its font files; write the local stylesheet."""
    OUT.mkdir(parents=True, exist_ok=True)
    css = fetch(SOURCE).decode("utf-8")
    names: dict[str, str] = {}
    for url in sorted(set(URL_RE.findall(css))):
        family = "cinzel" if "/cinzel/" in url else "librefranklin" if "/librefranklin/" in url else "font"
        name = f"{family}-{hashlib.sha256(url.encode()).hexdigest()[:10]}.woff2"
        (OUT / name).write_bytes(fetch(url))
        names[url] = name
    local = URL_RE.sub(lambda m: f"url({names[m.group(1)]})", css)
    header = ("/* Self-hosted web fonts (SIL Open Font License): written by scripts/fetch_fonts.py. Don't edit by hand.\n"
              "   Served from /assets/fonts/ so browsers never contact Google Fonts. */\n")
    (OUT / "fonts.css").write_text(header + local, encoding="utf-8")
    print(f"Saved {len(names)} font files and fonts.css to {OUT}")


if __name__ == "__main__":
    main()
