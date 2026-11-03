"""Print an HTML file to PDF with headless Chrome (or Edge / Chromium).

Uses the browser's built-in `--print-to-pdf`, so no extra Python packages. The
page's scripts (Plotly drawing the charts) run first: `--virtual-time-budget`
lets the page settle before printing. Set CHROME_PATH to pick the browser;
otherwise the usual install locations are tried.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]
NAMES = ["chrome", "google-chrome", "chromium", "chromium-browser", "msedge", "microsoft-edge"]


class PdfError(RuntimeError):
    """Printing failed; the message is shown to the user."""


def find_browser() -> Optional[str]:
    """CHROME_PATH if it exists, else the first Chrome/Edge/Chromium found in the usual places or on PATH."""
    configured = os.getenv("CHROME_PATH")
    if configured and Path(configured).exists():
        return configured
    for path in CANDIDATES:
        if Path(path).exists():
            return path
    for name in NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


def html_to_pdf(html: str, *, timeout: float = 120.0, settle_ms: int = 15000) -> bytes:
    """The PDF bytes for a complete HTML document (which may load local files by file:// URL)."""
    browser = find_browser()
    if not browser:
        raise PdfError("No Chrome, Edge or Chromium found to print the PDF. Install one, or set CHROME_PATH.")
    with tempfile.TemporaryDirectory(prefix="cx-report-") as tmp:
        page, out = Path(tmp) / "report.html", Path(tmp) / "report.pdf"
        page.write_text(html, encoding="utf-8")
        cmd = [
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--allow-file-access-from-files", f"--user-data-dir={Path(tmp) / 'profile'}",
            "--no-pdf-header-footer", f"--virtual-time-budget={settle_ms}", f"--print-to-pdf={out}", page.as_uri(),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise PdfError(f"The browser took longer than {timeout:.0f} s to print the PDF.") from exc
        if not out.exists() or out.stat().st_size == 0:
            raise PdfError("The browser didn't produce a PDF.")
        return out.read_bytes()
