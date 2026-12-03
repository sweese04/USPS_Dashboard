"""Build "ChallengeX - Technical Deep Dive.pptx": the hour-long technical presentation, in the dashboard's marble-and-bronze look.

    python scripts/deck_screenshots.py          # once, with serve_check.py --live --ai running (screenshots/deck/*.png)
    python scripts/build_deep_dive.py           # numbers from screenshots/deck/deck_data.json (made on first run)
    python scripts/build_deep_dive.py --refresh # work the numbers out again from the live data, git and the logs
    python -m scripts.deep_dive.render          # render every slide to screenshots/deck/render/ for checking

Every chart is a native PowerPoint chart and every number comes from scripts/deep_dive/data.py; speaker notes are on every slide.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.deep_dive import data, slides_1  # noqa: E402
from scripts.deep_dive import style as st  # noqa: E402
from scripts.deep_dive.deck import Ctx  # noqa: E402

OUT = ROOT / "ChallengeX - Technical Deep Dive.pptx"


def slides() -> list:
    """Every slide function, in order (parts not written yet are skipped)."""
    found = list(slides_1.SLIDES)
    for mod in ("slides_2", "slides_3"):
        try:
            found += __import__(f"scripts.deep_dive.{mod}", fromlist=["SLIDES"]).SLIDES
        except ModuleNotFoundError:
            pass
    return found


def build(out: Path = OUT, refresh: bool = False, only: int = 0) -> Path:
    """Build the deck (the first `only` slides, if given) and save it."""
    prs = st.new_deck()
    ctx = Ctx(prs, data.load(refresh))
    todo = slides()
    for fn in todo[:only] if only else todo:
        fn(ctx)
    ctx.write_sections()
    prs.core_properties.title = "ChallengeX Analytics: technical deep dive"
    prs.core_properties.author = "Code Indigo"
    prs.core_properties.subject = "The USPS Household Diary Study dashboard: stack, build, PDF pipeline, dashboard, AI, governance, future"
    prs.save(out)
    print(f"Wrote {out} ({ctx.n} slides)")
    return out


if __name__ == "__main__":
    build(refresh="--refresh" in sys.argv)
