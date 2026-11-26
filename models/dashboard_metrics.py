"""The numbers behind the Dashboard page (dashboard/pages/dashboard.py): headline tiles, plain-language insights, the
biggest risers and fallers, and indexed comparisons, all worked out from Topics series as of a chosen year.

A series is `(years, values)`, oldest first, as `indicator_view.View.lines()` gives it. Reports don't print every year
(2021 is missing from several series), so everything here asks for "the latest value printed in or before" a year and
says which year that was, rather than assuming one row per year. Pure functions over lists: no Dash, no database.

    value_at(series, year)                    the latest (year, value) printed in or before `year`
    combine(*series)                          the sum of several series, in the years all of them were printed
    tile(series, year, percent)               a headline tile's numbers: value, change since the previous printed year and since
                                              the first year, and the sparkline up to `year`
    insights(candidates, year)                up to three plain sentences about what changed (biggest move, longest run, record)
    crossover(a, b, year)                     the first year series `a` rose above series `b` (e.g. online bills overtaking mail)
    movers(lines, year, window)               every line's percent change over `window` years, largest rises and falls first
    indexed(series, base_year)                a series as an index, 100 in `base_year`
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

Series = tuple[Sequence[int], Sequence[float]]


def value_at(series: Series, year: int) -> Optional[tuple[int, float]]:
    """The latest (year, value) printed in or before `year`, or None when the series starts after it."""
    found = None
    for y, v in zip(*series):
        if y <= year and v is not None:
            found = (int(y), float(v))
    return found


def years_upto(series: Series, year: int) -> Series:
    """The series cut at `year` (inclusive)."""
    pairs = [(y, v) for y, v in zip(*series) if y <= year and v is not None]
    return [p[0] for p in pairs], [p[1] for p in pairs]


def combine(*series: Series) -> Series:
    """The sum of several series, in the years every one of them was printed (a year missing from one is left out, so the
    total never silently drops a part)."""
    if not series:
        return [], []
    maps = [dict(zip(*s)) for s in series]
    years = sorted(set.intersection(*(set(m) for m in maps)))
    return years, [sum(m[y] for m in maps) for y in years]


def change(old: float, new: float, percent: bool) -> Optional[float]:
    """The change from `old` to `new`: percentage points for a percent series, else percent of `old` (None from zero)."""
    if percent:
        return new - old
    if old == 0:
        return None
    return 100 * (new - old) / abs(old)


@dataclass
class Tile:
    """A headline tile's numbers for one year."""
    year: Optional[int] = None            # the year of `value` (the latest printed in or before the chosen year)
    value: Optional[float] = None
    previous_year: Optional[int] = None   # the year before `year` that was printed
    previous: Optional[float] = None
    first_year: Optional[int] = None
    first: Optional[float] = None
    percent: bool = False
    spark: Series = field(default_factory=lambda: ([], []))

    @property
    def delta(self) -> Optional[float]:
        """Change since the previous printed year (points for percent series, else percent)."""
        return change(self.previous, self.value, self.percent) if self.previous is not None and self.value is not None else None

    @property
    def since(self) -> Optional[float]:
        """Change since the first year."""
        return change(self.first, self.value, self.percent) if self.first is not None and self.value is not None else None


def tile(series: Series, year: int, percent: bool = False) -> Tile:
    """A headline tile for `series` as of `year`."""
    years, values = years_upto(series, year)
    if not years:
        return Tile(percent=percent)
    out = Tile(year=years[-1], value=values[-1], first_year=years[0], first=values[0], percent=percent, spark=(years, values))
    if len(years) > 1:
        out.previous_year, out.previous = years[-2], values[-2]
    return out


def signed(value: Optional[float], percent: bool) -> str:
    """"+4.2%", "−3 pts" (a real minus sign), or "" for None."""
    if value is None:
        return ""
    text = f"{abs(value):.0f} pts" if percent else f"{abs(value):.1f}%"
    return ("+" if value >= 0 else "−") + text


def compact(value: Optional[float], percent: bool = False) -> str:
    """A headline number: "47%", "93.9", "6.4", "1,250"."""
    if value is None:
        return "—"
    if percent:
        return f"{value:.0f}%"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:,.1f}" if abs(value) < 100 else f"{value:,.0f}"


# --- insights ------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    """A series the insights may talk about: its name in a sentence ("Packages"), unit words ("billion pieces"), and where
    to read more (a Topics graph id)."""
    name: str
    series: Series
    unit: str = ""
    percent: bool = False
    graph_id: str = ""


@dataclass(frozen=True)
class Insight:
    """One sentence about the data, how notable it is (for picking the top few), and the Topics graph it's about."""
    text: str
    score: float
    graph_id: str = ""
    kind: str = ""


def run(series: Series, year: int) -> tuple[int, int]:
    """(direction, length) of the run of same-direction year-to-year moves ending at the latest value up to `year`:
    (-1, 6) means it has fallen six printed years in a row. (0, 0) without two values."""
    _years, values = years_upto(series, year)
    if len(values) < 2:
        return 0, 0
    direction = (values[-1] > values[-2]) - (values[-1] < values[-2])
    if direction == 0:
        return 0, 0
    length = 0
    for a, b in zip(reversed(values[:-1]), reversed(values[1:])):
        if (b > a) - (b < a) != direction:
            break
        length += 1
    return direction, length


def _amount(value: float, c: Candidate) -> str:
    return f"{value:.0f}%" if c.percent else f"{compact(value)} {c.unit}".strip()


def _move(c: Candidate, year: int) -> Optional[Insight]:
    t = tile(c.series, year, c.percent)
    if t.delta is None or t.year != year:
        return None
    verb = "rose" if t.delta > 0 else "fell" if t.delta < 0 else "held steady"
    by = signed(t.delta, c.percent).lstrip("+−")
    text = (f"{c.name} {verb} {by} in {t.year}, from {_amount(t.previous, c)} in {t.previous_year} to {_amount(t.value, c)}."
            if t.delta else f"{c.name} held steady at {_amount(t.value, c)} in {t.year}.")
    return Insight(text, abs(t.delta) * (3 if c.percent else 1), c.graph_id, "move")


def _run(c: Candidate, year: int) -> Optional[Insight]:
    direction, length = run(c.series, year)
    years, _values = years_upto(c.series, year)
    if length < 3 or not years or years[-1] != year:  # like the other sentences: only about a series printed in the chosen year
        return None
    verb = "risen" if direction > 0 else "fallen"
    return Insight(f"{c.name} has {verb} in each of the last {length} printed years, through {year}.", length * 4.0, c.graph_id, "run")


def _record(c: Candidate, year: int) -> Optional[Insight]:
    years, values = years_upto(c.series, year)
    if len(values) < 5 or years[-1] != year:
        return None
    if values[-1] >= max(values[:-1]):
        word = "a record high"
    elif values[-1] <= min(values[:-1]):
        word = "a record low"
    else:
        return None
    return Insight(f"{c.name} reached {word} in {year}: {_amount(values[-1], c)}, the {'highest' if 'high' in word else 'lowest'} "
                   f"since the series began in {years[0]}.", 30.0, c.graph_id, "record")


def insights(candidates: Iterable[Candidate], year: int, extra: Iterable[Insight] = (), limit: int = 3) -> list[Insight]:
    """Up to `limit` sentences about what changed as of `year`: at most one per series (a record or a long run beats a plain
    move of the same series) and, so they don't all say the same thing, one of each kind (record, run, move, and any
    `extra`, such as a crossover) before a kind repeats; most notable first within that."""
    best: dict[str, Insight] = {}
    for c in candidates:
        for found in (_record(c, year), _run(c, year), _move(c, year)):
            if found is not None and (c.name not in best or found.score > best[c.name].score):
                best[c.name] = found
    ranked = sorted([*best.values(), *extra], key=lambda i: -i.score)
    picked, kinds = [], set()
    for item in ranked:  # one of each kind first...
        if item.kind not in kinds:
            picked.append(item)
            kinds.add(item.kind)
    picked += [i for i in ranked if i not in picked]  # ...then the rest by score
    return sorted(picked[:limit], key=lambda i: -i.score)


def crossover_insight(text: str, year: Optional[int], graph_id: str = "") -> Optional[Insight]:
    """A crossover as an insight (`text` is the sentence, written by the caller who knows what crossed what)."""
    return Insight(text, 25.0, graph_id, "crossover") if year is not None else None


def crossover(a: Series, b: Series, year: int) -> Optional[int]:
    """The first year, up to `year`, in which `a` was above `b` after being at or below it (None if it never crossed)."""
    shared = sorted(set(years_upto(a, year)[0]) & set(years_upto(b, year)[0]))
    ma, mb = dict(zip(*a)), dict(zip(*b))
    was_below = False
    for y in shared:
        if ma[y] <= mb[y]:
            was_below = True
        elif was_below:
            return y
    return None


# --- movers and indexes ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Mover:
    """One line's change over a window: its name, the Topics graph it's on, and its start and end."""
    name: str
    graph_id: str
    graph_title: str
    start_year: int
    start: float
    end_year: int
    end: float

    @property
    def pct(self) -> float:
        """Percent change from start to end."""
        return 100 * (self.end - self.start) / abs(self.start)


def movers(lines: Iterable[tuple[str, str, str, Series]], year: int, window: int = 5, minimum: float = 0.0) -> list[Mover]:
    """Each (name, graph id, graph title, series)'s percent change from the latest value at or before `year - window` to the
    latest at or before `year`, largest first. Lines without both ends, from a zero (or below `minimum`) start, or no longer
    printed (latest value more than a year before `year`) are left out; the same line on several graphs (same name and
    values) counts once."""
    out, seen = [], set()
    for name, graph_id, title, series in lines:
        end = value_at(series, year)
        start = value_at(series, year - window)
        if end is None or start is None or end[0] <= start[0] or end[0] < year - 1 or abs(start[1]) <= minimum:
            continue
        key = (name, round(start[1], 6), round(end[1], 6))
        if key in seen:
            continue
        seen.add(key)
        out.append(Mover(name, graph_id, title, start[0], start[1], end[0], end[1]))
    return sorted(out, key=lambda m: -m.pct)


def indexed(series: Series, base_year: int) -> Series:
    """`series` as an index: 100 in `base_year` (or the first year after it that was printed), the rest relative to it."""
    years, values = series
    base = next(((y, v) for y, v in zip(years, values) if y >= base_year and v), None)
    if base is None:
        return [], []
    pairs = [(y, 100 * v / base[1]) for y, v in zip(years, values) if y >= base[0]]
    return [p[0] for p in pairs], [p[1] for p in pairs]
