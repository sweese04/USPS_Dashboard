"""HTTP hardening: security headers, cross-site request refusal and request size limits.

- Content-Security-Policy: scripts only from this server, plus the page's own
  inline scripts by hash (Dash's start-up script). An injected <script> or
  event handler doesn't run, and nothing can be sent to another site
  (connect-src, form-action). Plotly needs 'unsafe-eval'; styles need
  'unsafe-inline' because the dropdowns inject <style> elements.
- frame-ancestors 'none' / X-Frame-Options: no other site can frame the
  dashboard and trick a click on "Approve" or "Delete account" (clickjacking).
- Cross-site requests: a POST whose Origin is another site, or that the browser
  marks Sec-Fetch-Site: cross-site, is refused (CSRF, on top of SameSite cookies).
- MAX_REQUEST_MB: bigger requests are refused before they're read into memory
  (the upload widgets' size limits only run in the browser).
- Pages and data are marked no-store, so a shared computer's cache doesn't keep them.
- Nothing is loaded from other sites: fonts are self-hosted (assets/fonts/), so the CSP names only 'self'.
"""
from __future__ import annotations

import base64
import hashlib
import re
from urllib.parse import urlsplit

from flask import Flask, Response, request
from werkzeug.middleware.proxy_fix import ProxyFix

from dashboard.auth import audit
from dashboard.config import Settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CACHEABLE = ("/assets/", "/_dash-component-suites/", "/_favicon.ico")
# The report PDFs (public USPS documents, but served only to signed-in people): kept in the person's own browser cache for an
# hour, never in a shared cache, so reopening a 400-page report at another table's page doesn't download it again.
PRIVATE_CACHE = ("/source-pdf/", "/pdfjs/", "/library/")
# The PDF.js viewer (dashboard/viewer_route.py) is shown in a frame on the dashboard's own /viewer page: only its pages may be
# framed, and only by this site. Every other page refuses all framing.
FRAMEABLE = ("/pdfjs/",)
INLINE_SCRIPT = re.compile(rb"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.S | re.I)
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-eval' {hashes}; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "worker-src 'self' blob:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


def init_app(server: Flask, cfg: Settings) -> None:
    """Install the size limit, proxy handling, cross-site refusal, 413 handler and security headers on `server`."""
    server.config["MAX_CONTENT_LENGTH"] = cfg.max_request_mb * 1024 * 1024
    if cfg.behind_proxy:
        server.wsgi_app = ProxyFix(server.wsgi_app, x_for=1, x_proto=1, x_host=1)

    @server.before_request
    def refuse_cross_site():
        """Refuse state-changing requests that another site started (CSRF), and log them."""
        if request.method in SAFE_METHODS:
            return None
        origin = request.headers.get("Origin")
        cross = request.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and origin != "null" and urlsplit(origin).netloc != request.host)
        if cross or origin == "null":
            audit("cross-site request", category="security", target=request.path, outcome="denied", detail={"origin": origin or ""})
            return Response("Cross-site requests aren't accepted.", status=403, mimetype="text/plain")
        return None

    @server.errorhandler(413)
    def too_large(_exc):
        """Answer requests over MAX_REQUEST_MB with a plain message, and log them."""
        audit("oversized request", category="security", target=request.path, outcome="denied",
              detail={"bytes": request.content_length, "limit_mb": cfg.max_request_mb})
        return Response(f"That's more than {cfg.max_request_mb} MB; send a smaller file.", status=413, mimetype="text/plain")

    @server.after_request
    def headers(resp: Response) -> Response:
        """Add the security headers to every response, and a CSP with this page's inline-script hashes to HTML."""
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "SAMEORIGIN" if request.path.startswith(FRAMEABLE) else "DENY")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()")
        if cfg.secure_cookies:
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.path.startswith(PRIVATE_CACHE) and resp.status_code in (200, 206, 304):
            h["Cache-Control"] = "private, max-age=3600"
        elif not request.path.startswith(CACHEABLE):
            h["Cache-Control"] = "no-store"
            h["Pragma"] = "no-cache"
        h.pop("Server", None)
        if resp.mimetype == "text/html" and not resp.direct_passthrough:
            policy = CSP.format(hashes=" ".join(_script_hashes(resp.get_data())))
            if request.path.startswith(FRAMEABLE):
                policy = policy.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
            h["Content-Security-Policy"] = policy
        return resp


def _script_hashes(body: bytes) -> list[str]:
    """CSP hashes for the page's own inline scripts; everything in them comes from the server's template."""
    return sorted({"'sha256-" + base64.b64encode(hashlib.sha256(script).digest()).decode() + "'"
                   for script in INLINE_SCRIPT.findall(body) if script.strip()})
