"""The PDF.js viewer's files, served at /pdfjs/ for the in-dashboard PDF viewer (pages/viewer.py embeds it in a frame).

PDF.js (Mozilla, Apache-2.0) is unpacked and configured by scripts/fetch_pdfjs.py into dashboard/static/pdfjs/: PDF
scripting off, no browser storage, no default document. It lives outside dashboard/assets/ on purpose, because Dash loads
every stylesheet and script under assets/ into every page.

Like everything but the sign-in pages, /pdfjs/ needs a session (auth.require_login). Files are served from that folder
only (Flask's send_from_directory refuses paths that leave it). These are the only pages that may be framed, and only by
the dashboard itself (dashboard/security.py: X-Frame-Options SAMEORIGIN and frame-ancestors 'self' for /pdfjs/); every
other page still refuses all framing. The viewer opens files by URL, and only same-origin URLs (PDF.js refuses others),
so it can show only what the signed-in person could download anyway: the routes behind those URLs do the access checks.
"""
from __future__ import annotations

from pathlib import Path

from dash import Dash
from flask import Response, abort, send_from_directory
from werkzeug.security import safe_join

PDFJS_DIR = Path(__file__).resolve().parent / "static" / "pdfjs"
ROUTE = "/pdfjs/"
VIEWER = ROUTE + "web/viewer.html"


def init_app(app: Dash) -> None:
    """Register /pdfjs/<path> (the viewer's own files)."""

    @app.server.get(ROUTE + "<path:filename>")
    def pdfjs(filename: str):
        """One of PDF.js's files (404 when it isn't installed: run scripts/fetch_pdfjs.py)."""
        if not PDFJS_DIR.is_dir():
            abort(404)
        if filename.endswith(".html"):
            # A normal (not streamed) response, so dashboard/security.py can give it the full Content-Security-Policy.
            page = safe_join(str(PDFJS_DIR), filename)
            if page is None or not Path(page).is_file():
                abort(404)
            return Response(Path(page).read_text(encoding="utf-8"), mimetype="text/html")
        mimetype = "text/javascript" if filename.endswith(".mjs") else None
        return send_from_directory(PDFJS_DIR, filename, mimetype=mimetype, max_age=3600)


def installed() -> bool:
    """Whether PDF.js is in place (the viewer page falls back to the browser's own PDF viewer otherwise)."""
    return (PDFJS_DIR / "web" / "viewer.html").is_file()
