"""The Outlook: where every series is heading over the next ten years, read from the insights scan (models/insights.py).

The scan forecasts every series with enough history for HORIZON years (models/forecast.py, the same formulas Trends uses)
and sorts each into a class (`insights.classify`): coming up, in decline, holding steady, or too uncertain to call. This
module ranks them for the Dashboard's Outlook tab and writes its summary:

    rank        the series of one class, the biggest projected change first (a confident projection ahead of a shaky one),
                each set of numbers shown once
    counts      how many series fall in each class
    facts       the numbers the summary may use, as plain lines (what the AI is given, and what its numbers are checked against)
    plain       the summary written by code (used whenever the AI isn't available, or its numbers don't check out)
    narrate     the summary written by the configured AI model (ai/providers.py), from `facts` only, its numbers checked
                (ai/verify.py); None when the model isn't ready or gets a number wrong

Projections continue each series' own past pattern: they're a sense of direction, not a promise, and every view of them
says so (CAVEAT).
"""
from __future__ import annotations

import logging
from typing import Iterable, Optional

from models import insights as ins

logger = logging.getLogger(__name__)

CLASSES = ins.CLASSES
CONFIDENCE_WEIGHT = {"high": 1.0, "medium": 0.8, "low": 0.5}
CAVEAT = ("These projections continue each series' own past pattern, the same formulas the Trends forecasts use, ten years "
          "ahead. They can't foresee new events such as price changes, new technology or a recession, so read them as a sense of "
          "direction, not a promise. The shaded band is the range each value is 80% likely to fall within if the pattern holds.")
SUMMARY_SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}
SYSTEM = ("You write two to four plain sentences for the managers of a national postal service about where household mail is "
          "heading. Use only the facts you are given, quote numbers exactly as given, and say they are projections if the past "
          "pattern continues. Name each series the way the facts name it (its row, column and table), and never guess what a "
          "row label means: a label such as '12-17' or 'Less than 12' is a band of whatever its column or table counts (pieces of "
          "mail a week, for example), not an age unless the facts say so. No headings, no bullet points, no advice, no numbers "
          "that aren't in the facts.")


def change(row: dict) -> float:
    """The projected change over the horizon: percentage points for a share, else percent."""
    if row.get("percent") and row.get("path"):
        return row["path"][-1] - row["last"]
    return row.get("outlook10_pct") or 0.0


def rank(rows: Iterable[dict], cls: str, *, scope: str = "all", query: str = "", limit: Optional[int] = None) -> list[dict]:
    """The series of class `cls` (CLASSES), biggest projected change first, confident projections ahead of shaky ones.
    Flagged series (a printing to check) are left out; the same numbers printed under two names are shown once, a Topics
    line first. `scope` "topics" keeps only Topics lines. Inputs may come from the browser: unknown values fall back."""
    cls = cls if isinstance(cls, str) and cls in CLASSES else "rising"
    scope = scope if scope in ("all", "topics") else "all"
    words = [w for w in str(query or "").lower().split() if w][:8]
    picked = []
    for row in rows:
        if row.get("outlook_class") != cls or (set(row.get("flags") or []) - {"carried"}):
            continue
        if scope == "topics" and row.get("kind") != "topic":
            continue
        if words and not all(w in f"{row.get('title', '')} {row.get('series', '')}".lower() for w in words):
            continue
        picked.append(row)
    weight = lambda r: abs(change(r)) * CONFIDENCE_WEIGHT[ins.confidence(r)] * (1.15 if r.get("kind") == "topic" else 1.0)  # noqa: E731
    picked.sort(key=lambda r: (-weight(r), r.get("key")))
    out, seen = [], set()
    for row in picked:
        # The same printed numbers (a Topics line and the table it reads, or a table printed under two names), even where a
        # carried-over year gives the two slightly different forecasts.
        twin = (row.get("last_year"), tuple(round(v, 2) for v in (row.get("values") or [row.get("last")])[-3:]))
        if twin in seen:
            continue
        seen.add(twin)
        out.append(row)
        if limit and len(out) >= limit:
            break
    return out


def counts(rows: Iterable[dict]) -> dict[str, int]:
    """How many unflagged series fall in each class."""
    out = {k: 0 for k in CLASSES}
    for row in rows:
        if row.get("outlook_class") in out and not (set(row.get("flags") or []) - {"carried"}):
            out[row["outlook_class"]] += 1
    return out


def _num(v: float) -> str:
    return f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"


def name(row: dict) -> str:
    """A series named so it can't be misread: the row, the column it was printed under (unless it's only "Value"), and the table
    or Topics graph with its units: "Less than 12 · Median Annual Household Income (Table 2.2, Characteristics of Higher- and
    Lower-Mail-Volume Households)". A bare row label such as "12-17" says nothing about what it counts."""
    series, measure = str(row.get("series") or ""), str(row.get("measure") or "")
    label = f"{series} · {measure}" if measure and measure.lower() != "value" and measure != series else series
    where = [f"Table {row['table_number']}"] if row.get("table_number") else []
    where.append(str(row.get("title") or ""))
    units = str(row.get("units") or "")
    if units and units.lower() not in measure.lower():
        where.append(units.lower() if row.get("kind") == "topic" else units)
    return f"{label} ({', '.join(w for w in where if w)})"


def describe(row: dict) -> str:
    """One series' projection in a line: "Packages (Packages households receive, pieces per household per year): 39.8 in 2025,
    59.0 by 2035 (likely 45.1 to 73.0), up 48.2%"."""
    path, end = row["path"], row["path_years"][-1]
    pct = change(row)
    unit = " points" if row.get("percent") else "%"
    word = "up" if pct > 0 else "down"
    return (f"{name(row)}: {_num(row['last'])} in {row['last_year']}, {_num(path[-1])} by {end} "
            f"(likely {_num(row['path_low'][-1])} to {_num(row['path_high'][-1])}), {word} {abs(pct):.1f}{unit}")


def facts(rising: list[dict], declining: list[dict], tally: dict[str, int]) -> str:
    """The facts the summary may use, as plain lines."""
    lines = [f"Series projected: {sum(tally.values()):,}. Coming up: {tally['rising']:,}. In decline: {tally['declining']:,}. "
             f"Holding steady: {tally['steady']:,}. Too uncertain to call: {tally['uncertain']:,}."]
    lines += ["Coming up: " + describe(r) for r in rising[:5]]
    lines += ["In decline: " + describe(r) for r in declining[:5]]
    return "\n".join(lines)


def plain(rising: list[dict], declining: list[dict], tally: dict[str, int]) -> str:
    """The summary written by code (no AI): the counts, and the biggest rise and fall."""
    if not (rising or declining):
        return "Nothing stands out yet: every series with enough history is holding steady or too uncertain to call."
    parts = [f"Of {sum(tally.values()):,} series with a ten-year projection, {tally['rising']:,} are coming up, "
             f"{tally['declining']:,} are in decline and {tally['steady']:,} are holding steady, if their past patterns continue."]
    if rising:
        parts.append(f"The biggest rise ahead: {describe(rising[0])}.")
    if declining:
        parts.append(f"The steepest fall ahead: {describe(declining[0])}.")
    return " ".join(parts)


def narrate(provider, rising: list[dict], declining: list[dict], tally: dict[str, int]) -> Optional[str]:
    """The summary written by the AI model from `facts` only, or None if the model isn't ready, fails, or writes a number
    that isn't in the facts (the page then shows `plain`)."""
    from ai import verify

    if provider is None or not provider.status().ready or not (rising or declining):
        return None
    known = facts(rising, declining, tally)
    try:
        text = str(provider.complete_json(SYSTEM, f"Facts:\n{known}\n\nWrite the summary.", SUMMARY_SCHEMA).get("summary", "")).strip()
    except Exception:  # noqa: BLE001 (any model failure: the page falls back to the plain summary)
        logger.exception("The Outlook summary couldn't be written")
        return None
    if not text or verify.unverified(text, verify.pool([known])):
        return None
    return text[:1200]
