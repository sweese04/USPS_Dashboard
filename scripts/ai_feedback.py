"""People's 👍 / 👎 ratings of AI answers, turned into candidate cases for the assistant's test set.

    .venv/Scripts/python.exe scripts/ai_feedback.py                 # thumbs-down from the last 30 days
    .venv/Scripts/python.exe scripts/ai_feedback.py --days 90 --all # every rating from the last 90 days
    .venv/Scripts/python.exe scripts/ai_feedback.py --json out.json # also save the candidates as JSON

A rating is logged ("rate an AI reply", category "ai") with its conversation id, which answer of the conversation it was
(turn), the tools that ran and how many numbers were flagged, never the answer's text. The request it answered is the
conversation's matching "ask the assistant" entry (target = the same conversation id, in order). This script pairs them
and prints each as a candidate for scripts/assistant_eval.py: the question, what went wrong by the numbers, and the tools
used. Write the expected answer yourself (from the data) before adding one as a case.

It reads the activity log's SQLite file directly, read-only (AUDIT_DB_PATH, default data/audit.db), and doesn't print
who rated what: the activity log page has that, for administrators.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


def candidates(db_path: str | Path, days: int = 30, include_up: bool = False) -> list[dict]:
    """The ratings in the last `days` days (thumbs-down only unless `include_up`), each with the request it answered."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        ratings = con.execute("SELECT at, target, detail FROM audit WHERE action = 'rate an AI reply' AND at >= ? ORDER BY at",
                              (since,)).fetchall()
        out = []
        for r in ratings:
            detail = json.loads(r["detail"] or "{}")
            if detail.get("rating") != "down" and not include_up:
                continue
            asks = con.execute("SELECT at, detail FROM audit WHERE action = 'ask the assistant' AND target = ? AND at <= ? ORDER BY at, id",
                               (r["target"], r["at"])).fetchall() if r["target"] else []
            turn = int(detail.get("turn") or 0)
            asked = json.loads(asks[turn - 1]["detail"] or "{}") if 0 < turn <= len(asks) else {}
            out.append({"rated_at": r["at"], "rating": detail.get("rating"), "prompt": asked.get("prompt", ""),
                        "page": asked.get("page"), "model": asked.get("model", ""), "tools": detail.get("tools", []),
                        "unverified": detail.get("unverified", 0), "error": detail.get("error", False)})
        return out
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    """Print the candidates (and optionally save them as JSON)."""
    from dashboard.config import Settings

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--all", action="store_true", help="include thumbs-up too")
    parser.add_argument("--db", default=None, help="the activity log file (default: AUDIT_DB_PATH)")
    parser.add_argument("--json", default=None, help="also write the candidates to this file")
    args = parser.parse_args(argv)
    db = args.db or Settings().audit_db_path
    if not Path(db).exists():
        print(f"No activity log at {db}.")
        return 1
    found = candidates(db, args.days, args.all)
    if not found:
        print(f"No {'ratings' if args.all else 'thumbs-down ratings'} in the last {args.days} days.")
        return 0
    for c in found:
        mark = "👍" if c["rating"] == "up" else "👎"
        flags = ", ".join(x for x in (f"{c['unverified']} number(s) flagged" if c["unverified"] else "", "ended in an error" if c["error"] else "") if x)
        print(f"{mark} {c['rated_at'][:16]}  {c['prompt'][:200] or '(request not found)'}")
        print(f"    tools: {', '.join(c['tools']) or 'none'}" + (f"; {flags}" if flags else ""))
    if args.json:
        Path(args.json).write_text(json.dumps(found, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved {len(found)} candidate(s) to {args.json}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
