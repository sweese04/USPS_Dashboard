"""Screenshots for the technical deep-dive deck (scripts/build_deep_dive.py), taken from the live data.

    python scripts/serve_check.py --live --ai     # in another terminal (the AI shots need a running model)
    python scripts/deck_screenshots.py            # writes screenshots/deck/*.png
    python scripts/deck_screenshots.py outlook    # only shots whose file name contains "outlook"

Reuses scripts/screenshots.py (real sign-in, headless Chrome) with its own list and folder, so the documentation's
screenshots are left as they are. Shots are 1440 px wide; the deck builder crops them.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import screenshots as shots  # noqa: E402

shots.OUT = shots.ROOT / "screenshots" / "deck"

OPEN = shots.OPEN_AIO_JS
DECK = {
    "guest": [("/login", "login.png", None), ("/privacy", "privacy.png", None)],
    "analyst": [
        ("/dashboard", "outlook.png", ["WAIT:10"]),
        ("/dashboard?tab=mine", "mine.png", ["WAIT:4"]),
        ("/dashboard?tab=topics", "topics.png", ["WAIT:3"]),
        ("/dashboard?tab=mine", "customise.png", ["WAIT:3", "document.getElementById('dash-customise').click()", "WAIT:3"]),
        ("/trends?tab=insights", "insights.png", ["WAIT:8"]),
        ("/trends?forecast=on", "forecast.png", [shots.pick("trends-table", "total mail volume"), "WAIT:10"]),
        ("/trends?tab=printed", "printed.png", [shots.pick("tables-table", "FY2023:A8-6"), "WAIT:8"]),
        ("/topics/bills-paid-by-method", "topic_bills.png", ["WAIT:3"]),
        ("/topics/mail-received?tab=printed", "topic_printed.png", ["WAIT:4"]),
        ("/quality?tab=revisions", "revisions.png", ["WAIT:4"]),
        ("/library", "library.png", ["WAIT:3"]),
        ("/viewer?doc=FY2023&page=82", "viewer.png", ["WAIT:6"]),
        ("/files", "files.png", ["WAIT:3"]),
        ("/reports", "reports.png", ["WAIT:3"]),
        ("/dashboard?tab=whatif", "whatif.png", ["WAIT:2", shots.ASK_WHATIF_JS, "WAIT:170"]),
        ("/builder", "make_graph.png", [shots.MG_PASTE_JS, "WAIT:6", shots.MG_WISH_JS, "WAIT:2",
                                         "document.getElementById('mg-ai').click()", "WAIT:100"]),
        ("/topics/bills-paid-by-method", "aio_answer.png",
         ["WAIT:3", OPEN, shots.ask_aio("How has the share of bills paid by mail changed since 2010? Give the numbers."), "WAIT:170"]),
        ("/assistant", "assistant.png", [shots.ASK_JS, "WAIT:170"]),
    ],
    "reviewer": [("/requests?id=1", "request_review.png", ["WAIT:3"])],
    "admin": [("/users", "users.png", ["WAIT:3"])],
    "root": [("/versions", "versions.png", ["WAIT:3"]), ("/audit", "activity.png", ["WAIT:4"])],
    "viewer": [("/topics/internet-access", "explain.png", ["WAIT:3", OPEN, shots.ask_aio("What does this graph show?"), "WAIT:150"])],
}


def main() -> None:
    """Take every deck shot, or only those whose file name contains one of the words given on the command line."""
    shots.OUT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:]
    for user, todo in DECK.items():
        todo = [s for s in todo if not wanted or any(w in s[1] for w in wanted)]
        if todo:
            shots.shoot(shots.login(user), todo, width=1440, height=900)


if __name__ == "__main__":
    main()
