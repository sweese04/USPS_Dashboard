"""Check the report PDFs' text against the AI safeguard's patterns (ai/guard.py), page by page.

    .venv/Scripts/python.exe scripts/scan_report_text.py [pdf ...]      # default: every PDF in pdf/

The assistant's read_report tool and the explain pop-up give a model the text of report pages. Honest report prose must
never look like a prompt injection, so run this after adding a report or changing a pattern: it prints every page
where a pattern matches, and how many pages it read.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai import guard  # noqa: E402
from models import report_text  # noqa: E402


def main(paths: list[str]) -> int:
    """Scan the given PDFs (or every PDF in pdf/); returns the number of pages with a match."""
    files = [Path(p) for p in paths] or sorted((ROOT / "pdf").glob("*.pdf"))
    read = flagged = 0
    for path in files:
        for number, text in enumerate(report_text.pages(path), start=1):
            read += 1
            found = guard.find(text)
            if found:
                flagged += 1
                for f in found:
                    lock = "LOCK" if f["why"] in guard.LOCKING else "warn"
                    print(f"{path.name} p.{number} [{lock}] {f['why']}: {f['line'][:160]}")
    print(f"{read} pages in {len(files)} file(s); {flagged} with a match.")
    return flagged


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
