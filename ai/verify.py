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

Pure functions over strings; ai/writer.py does the stricter, per-year check for AI write-ups.
"""
from __future__ import annotations

import re
from typing import Iterable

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
