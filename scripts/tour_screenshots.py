"""Extra screenshots for the dashboard-tour deck (scripts/build_dashboard_tour.py): the tabs the deep dive's shots don't cover.

    python scripts/serve_check.py --live --ai     # in another terminal
    python scripts/tour_screenshots.py            # writes screenshots/deck/tour/*.png
    python scripts/tour_screenshots.py quality    # only shots whose file name contains "quality"

The deck also uses the deep dive's own shots in screenshots/deck/ (scripts/deck_screenshots.py). Shots are 1440 px wide.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import screenshots as shots  # noqa: E402

shots.OUT = shots.ROOT / "screenshots" / "deck" / "tour"

BILLS = "/topics/bills-paid-by-method"
# (account, shots): one browser per entry. The expanded sidebar is remembered by the browser, so it gets one of its own.
TOUR = [
    ("analyst", [("/dashboard?tab=topics", "nav_expanded.png", ["WAIT:3", "document.getElementById('nav-toggle').click()", "WAIT:2"])]),
    ("analyst", [
        ("/dashboard?tab=about", "dashboard_about.png", ["WAIT:2"]),
        (f"{BILLS}?tab=numbers", "topic_numbers.png", ["WAIT:3"]),
        (f"{BILLS}?tab=forecast", "topic_forecast.png", ["WAIT:4"]),
        (f"{BILLS}?tab=write-up", "topic_writeup.png", ["WAIT:3"]),
        ("/trends?tab=all", "trends_all.png", ["WAIT:8"]),
        ("/trends?tab=chart&forecast=on", "trends_over_time.png", [shots.pick("trends-table", "total mail volume"), "WAIT:10"]),
        ("/trends?tab=values", "trends_values.png", [shots.pick("trends-table", "total mail volume"), "WAIT:8"]),
        ("/trends?tab=category", "trends_category.png", ["WAIT:8"]),
        ("/quality", "quality_issues.png", ["WAIT:4"]),
        ("/add-data?tab=data", "add_data.png", [shots.PASTE_MODE_JS, shots.PASTE_JS, "WAIT:4"]),
        ("/requests?tab=mine", "requests_mine.png", ["WAIT:3"]),
        ("/library?tab=user", "library_user.png", ["WAIT:3"]),
        ("/library?tab=template", "library_template.png", ["WAIT:3"]),
        ("/account", "account.png", ["WAIT:2"]),
    ]),
    ("admin", [("/users?tab=locked", "users_locked.png", ["WAIT:3"])]),
    ("root", [("/audit?tab=sessions", "audit_sessions.png", ["WAIT:3"]), ("/audit?tab=integrity", "audit_integrity.png", ["WAIT:3"]),
              ("/versions?tab=rollback", "versions_rollback.png", ["WAIT:3"])]),
    ("viewer", [("/dashboard?tab=topics", "viewer_topics.png", ["WAIT:3"])]),
]


def main() -> None:
    """Take every tour shot, or only those whose file name contains one of the words given on the command line."""
    shots.OUT.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:]
    for user, todo in TOUR:
        todo = [s for s in todo if not wanted or any(w in s[1] for w in wanted)]
        if todo:
            shots.shoot(shots.login(user), todo, width=1440, height=900)


if __name__ == "__main__":
    main()
