"""ChallengeX Analytics - application entry point.

    python app.py                    # waitress on HOST:PORT (Dash dev server when DEBUG=true)
    USE_MOCK_DB=true python app.py   # synthetic data in a throwaway temp folder, no files needed
    gunicorn app:server              # production WSGI
"""
from __future__ import annotations

import logging

from dashboard.config import settings
from dashboard.factory import create_app

logging.basicConfig(level=logging.DEBUG if settings.debug else logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = create_app(settings)
server = app.server


LOOPBACK = {"127.0.0.1", "localhost", "::1"}
SERVER_IDENT = ""  # waitress's Server header: empty sends none, so responses don't name the server software


def main() -> None:
    """Serve the app: waitress in production, Dash's dev server (with the debugger) only for DEBUG on loopback."""
    debug = settings.debug
    if debug and settings.host not in LOOPBACK:
        # The debugger runs any Python typed into an error page: never offer it to the network.
        logging.getLogger(__name__).error("DEBUG=true needs HOST=127.0.0.1; serving without the debugger on %s.", settings.host)
        debug = False
    if not debug:
        try:
            from waitress import serve
        except ImportError:
            pass
        else:
            # Production server (gunicorn doesn't run on Windows); 8 threads serve a page's parallel callbacks.
            logging.getLogger(__name__).info("Serving on http://%s:%s (waitress)", settings.host, settings.port)
            # channel_timeout: a PDF with AI write-ups from a local model can take minutes to answer.
            # ident="": no "Server: waitress" header (waitress adds one whenever the app doesn't, so removing the
            # header in dashboard/security.py alone isn't enough).
            serve(server, host=settings.host, port=settings.port, threads=8, channel_timeout=900, ident=SERVER_IDENT)
            return
    app.run(host=settings.host, port=settings.port, debug=debug)


if __name__ == "__main__":
    main()
