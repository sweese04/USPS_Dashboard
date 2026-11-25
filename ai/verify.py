"""Checking an assistant reply's numbers against the data the assistant actually read.

Every number in a reply should come from a tool result in the same task (published values, forecasts, the calculate
tool's arithmetic), from the conversation, or from what the user typed. `unverified(reply, pool)` lists the numbers in
a reply that match none of them, so the agent (ai/agent.py) can ask the model to correct itself once and, failing that,
show the reply with a clear note.

Kept deliberately forgiving of honest writing and strict about invented figures:

- A number matches a known value when they agree at the precision the reply wrote ("30.2%" matches -30.1887, "4.2"
  matches 4.2, "41,687" matches 41687); the sign is ignored ("fell by 30%" vs a change of -30) and so is a factor of
  1,000 (millions written as billions).
- Years (1950-2100 written as four plain digits), small counts (whole numbers up to 20 with no unit) and identifiers
  (table numbers such as A2-8 or Table 4.1, request numbers such as #12, report ids such as FY2015) aren't checked.

On top of that, tools can say where each value came from (`cites`: value, year, row, and the report page it was printed
on). Two more checks use them:

- `misplaced(reply, cites, free)`: a value that is real but quoted against the wrong year or row ("0.74 in 1987" when
  0.74 is the 2015 value) is caught, sentence by sentence, as ai/writer.py does for write-ups. It stays lenient: only a
  sentence that names years (or exactly one row) is checked, and a number that also matches something uncited (a
  calculation, a forecast range, the user's own words) passes.
- `cited(reply, cites)`: the printed page behind each number the reply uses, so the chat can link it.

Pure functions over strings; ai/writer.py does the stricter, per-year check for AI write-ups.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# A number not glued to letters, other digits, "#", "/" or a hyphenated identifier ("A2-8", "FY2015", "#12", "1/2").
NUMBER = re.compile(rf"(?<![\w.#/])(?<![A-Za-z]-)(-?(?:{_NUM}))(?![\w/]|\.\d|-[A-Za-z\d])(\s?(?:%|percent|per ?cent|points?|pts|million|billion|thousand))?",
                    re.IGNORECASE)
_IDENTIFIER_BEFORE = re.compile(r"(table|tables|request|requests|version|step|page|pages|part|no\.|number)\s*$", re.IGNORECASE)
SCALES = (1.0, 1000.0, 0.001)


def _value(token: str) -> float:
    return float(token.replace(",", ""))


def pool(texts: Iterable[str]) -> list[float]:
    """Every number in `texts` (tool results, the conversation, the user's words), as values to check replies against."""
    values: set[float] = set()
    for text in texts:
        for m in re.finditer(rf"-?(?:{_NUM})", text or ""):
            try:
                values.add(abs(_value(m.group(0))))
            except ValueError:
                continue
    return sorted(values)


def numbers(reply: str) -> list[tuple[str, float, int, str]]:
    """The checkable numbers in a reply: (as written, value, decimals written, unit word or "")."""
    found = []
    for m in NUMBER.finditer(reply or ""):
        token, unit = m.group(1), (m.group(2) or "").strip().lower()
        try:
            value = abs(_value(token))
        except ValueError:
            continue
        plain = token.lstrip("-")
        if not unit and "." not in plain and "," not in plain:
            if 1950 <= value <= 2100 and len(plain) == 4:  # a year
                continue
            if value <= 20:  # a small count: "3 tables", "step 2", list numbering
                continue
        if _IDENTIFIER_BEFORE.search(reply[max(0, m.start() - 12):m.start()]):  # "Table 4.1", "request 12"
            continue
        decimals = len(plain.split(".")[1]) if "." in plain else 0
        found.append((token + (m.group(2) or ""), value, decimals, unit))
    return found


def matches(value: float, decimals: int, unit: str, known: list[float]) -> bool:
    """Whether `value` (written with `decimals` decimal places) agrees with one of `known` at that precision."""
    tolerance = 0.5 * 10 ** -decimals + 1e-9
    targets = [value * s for s in SCALES]
    if unit in ("million", "billion", "thousand"):
        factor = {"thousand": 1e3, "million": 1e6, "billion": 1e9}[unit]
        targets += [value * factor, value * factor / 1e3, value * factor / 1e6]
    for target in targets:
        tol = tolerance * (target / value if value else 1)
        for k in known:
            if abs(k - target) <= max(tol, 1e-9):
                return True
    return False


def unverified(reply: str, known: list[float]) -> list[str]:
    """The numbers in `reply` that match nothing in `known`, as written, without repeats."""
    out: list[str] = []
    for written, value, decimals, unit in numbers(reply):
        if not matches(value, decimals, unit, known) and written not in out:
            out.append(written)
    return out


# --- where the numbers came from ---------------------------------------------------------------------------------------

SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
YEAR = re.compile(r"(?<![\w.])(19[5-9]\d|20\d\d|2100)(?!\w|\.\d)")
GENERIC_ROWS = {"total", "all", "other", "others", "overall", "none", "average", "mean", "value", "values", "number"}


def cite(value: float, year: Optional[int] = None, row: str = "", href: str = "", label: str = "") -> dict:
    """One value a tool returned and where it came from: its year and row, and the report page it was printed on
    (`href`, a viewer link, and `label`, e.g. "FY2015 report, page 45"; both empty for a forecast or a computed value)."""
    return {"value": float(value), "year": int(year) if year is not None else None, "row": str(row or ""), "href": href, "label": label}


def uncited(text: str, cites: list[dict]) -> list[float]:
    """The numbers in a tool result that none of its own cites account for (calculations, forecast ranges, counts)."""
    values = [abs(c["value"]) for c in cites]
    return [n for n in pool([text]) if not any(abs(n - v) <= 1e-9 for v in values)]


def _row_name(row: str) -> str:
    return str(row or "").split(" › ")[-1].strip().lower()


def _candidates(value: float, decimals: int, unit: str, cites: list[dict]) -> list[dict]:
    return [c for c in cites if matches(value, decimals, unit, [abs(c["value"])])]


def misplaced(reply: str, cites: list[dict], free: Iterable[float] = ()) -> list[str]:
    """Numbers that match a cited value, but only for a year or row other than the one their sentence names, as
    "0.74 (the value for 2015, not 1987)". Numbers that also match something uncited in `free` pass."""
    free = sorted(set(free))
    rows = {_row_name(c["row"]) for c in cites if c.get("row")}
    rows = {r for r in rows if len(r) >= 4 and r not in GENERIC_ROWS}
    out: list[str] = []
    for sentence in SENTENCE.split(reply or ""):
        years = {int(y) for y in YEAR.findall(sentence)}
        lowered = sentence.lower()
        named = {r for r in rows if re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", lowered)}
        for written, value, decimals, unit in numbers(sentence):
            found = _candidates(value, decimals, unit, cites)
            if not found or matches(value, decimals, unit, free):
                continue
            note = ""
            dated = [c for c in found if c["year"] is not None]
            if years and dated and len(dated) == len(found) and not any(c["year"] in years for c in found):
                theirs = sorted({c["year"] for c in found})
                note = (f"{written} (the value for {', '.join(map(str, theirs[:3]))}, not "
                        f"{', '.join(map(str, sorted(years)[:3]))})")
            elif len(named) == 1:
                pool_ = [c for c in found if not years or c["year"] in years] or found
                if all(c.get("row") for c in pool_) and not any(_row_name(c["row"]) in named for c in pool_):
                    note = f"{written} ({pool_[0]['row'].split(' › ')[-1]}'s value, not {next(iter(named))}'s)"
            if note and note not in out:
                out.append(note)
    return out


def cited(reply: str, cites: list[dict], limit: int = 12) -> list[dict]:
    """The printed source of each number in the reply that matches a cited value with a page, as
    {"number", "href", "label"}; a sentence's years pick between printings of the same value."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for sentence in SENTENCE.split(reply or ""):
        years = {int(y) for y in YEAR.findall(sentence)}
        for written, value, decimals, unit in numbers(sentence):
            found = [c for c in _candidates(value, decimals, unit, cites) if c.get("href")]
            if not found:
                continue
            best = next((c for c in found if c["year"] in years), found[0])
            key = (written, best["href"])
            if key not in seen:
                seen.add(key)
                out.append({"number": written, "href": best["href"], "label": best["label"]})
            if len(out) >= limit:
                return out
    return out
