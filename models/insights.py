"""Insights: what moved most when new data arrived, across every series of every table, like a market's movers.

Each time a new data version is live (a report imported, any approved change), `InsightService` scans every series in the
background (`scan`): every table title, row and column, one value per year (the newest printing, linked tables included:
`AnalyticsRepository.get_series_points`), plus every Topics graph line. For each it works out

    move      the newest value against the one printed before it ("−17.9% from 48.5 in 2024")
    surprise  the newest value against what the forecast, fitted to the years before it, expected (and whether it fell
              outside the forecast's 80% range): the "beat or miss"
    outlook   the forecast for the year after the newest (from every year), and its change from the newest value
    revision  how far that outlook moved since the previous data version's scan (the forecast "re-rated")

and saves the scan, one gzipped JSON file per data version (`<folder>/insights-vNNNN.json.gz`, the newest KEEP kept), so
pages read it instantly and the next scan can compare outlooks. `rank` orders the series for a page: by move, surprise or
revision, rises, falls or both, every table or only Topics lines, leaving out by default the series that need a person's
eye first (FLAGS: a tenfold jump, a tiny base, a series that stopped years ago).

Columns of percentage change ("% Change 2014-2024", "Growth") are left out: they are changes already, not values. Nothing
is written to the database; the forecasts are the ones Trends draws (models/forecast.py, "Auto").
"""
from __future__ import annotations

import gzip
import json
import logging
import math
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import urlencode

import polars as pl

from models import forecast as fc
from models import table_guide
from models.repository import AnalyticsRepository

logger = logging.getLogger(__name__)

KEEP = 5                    # scans kept on disk (one per data version)
# The shape of a saved scan's rows. Bump it whenever `scan` adds or changes a field the pages read: a scan saved in an older
# format is redone in the background (`InsightService.ensure`), so a code update never leaves a page reading rows without
# the fields it needs (the first live scan predated the Outlook's projections, which left the Dashboard's Outlook empty).
# 1: moves, surprises and next-year outlook. 2: adds the ten-year projection and its class (`path`, `outlook_class`).
FORMAT = 2
HISTORY = 12                # years of each series kept in the scan (for sparklines)
STALE_YEARS = 3             # a series whose newest value is this many years older than the data's newest is "stale"
TENFOLD = 10.0              # a jump this many times over (or under) is usually two printings in different units: "check"
SMALL_BASE = 0.5            # a previous value this close to zero makes percentage changes meaningless: "small base"
CHANGE_RE = re.compile(r"(%|percent(age)?|pct\.?)\s*(change|chg)|\bchange\b|\bgrowth\b|\bdifference\b", re.I)
PERCENT_RE = re.compile(r"%|percent|share|rate\b", re.I)
RANKINGS = {"move": "Biggest move since the previous figure", "surprise": "Biggest surprise against the forecast",
            "revision": "Biggest change in the outlook since the last update"}
DIRECTIONS = {"both": "Rises and falls", "up": "Rises", "down": "Falls"}
SCOPES = {"all": "Every table", "topics": "Topics graphs only"}
FLAGS = {"check": "A tenfold jump or more, or a count that turned negative: usually two printings in different units, or a "
                  "change column read as a value. Check both printings.",
         "small base": "The previous figure is close to zero, so a percentage change says little.",
         "stale": f"The series stopped more than {STALE_YEARS} years before the newest data."}


def series_href(title_key: str, measure: str, series: str) -> str:
    """The Trends address that opens this series (table, column, row) on the Over time tab."""
    return "/trends?" + urlencode({"tab": "chart", "pick": title_key, "measure": measure, "row": series})


def _pct(new: Optional[float], old: Optional[float]) -> Optional[float]:
    if new is None or old is None or old == 0:
        return None
    return (new - old) / abs(old) * 100


HORIZON = 10  # years the outlook runs: from the year after the newest data, so every series' path covers the same calendar years


def score(years: list[int], values: list[float], *, percent: bool, start_year: Optional[int] = None) -> dict:
    """Move, surprise and outlook for one series (years oldest first, one value each). Pure; empty fields stay None.

    The outlook is a HORIZON-year forecast starting at `start_year` (the year after the data's newest year, so every series'
    path covers the same years), or the year after the series' own last year: `path_years`, `path` and its likely range
    (`path_low`, `path_high`), `next_*` (its first year), `outlook_pct` (that first year against the newest value),
    `outlook10_pct` (the last year against it) and `error_pct` (how far off the chosen formula was on the series' own recent
    years, which the confidence comes from)."""
    out: dict = {"last_year": years[-1], "last": values[-1], "prev_year": None, "prev": None, "move_abs": None, "move_pct": None,
                 "expected": None, "expected_low": None, "expected_high": None, "surprise_pct": None, "outside": False,
                 "next_year": None, "next": None, "next_low": None, "next_high": None, "outlook_pct": None, "formula": None,
                 "path_years": None, "path": None, "path_low": None, "path_high": None, "outlook10_pct": None, "error_pct": None}
    if len(years) >= 2:
        out.update(prev_year=years[-2], prev=values[-2], move_abs=values[-1] - values[-2], move_pct=_pct(values[-1], values[-2]))
    bounds = fc.PERCENT if percent else fc.classify_bounds(values)
    if len(years) >= fc.MIN_POINTS + 1:  # what the earlier years expected for the newest one
        earlier = fc.forecast(years[:-1], values[:-1], horizon=max(1, years[-1] - years[-2]), bounds=bounds)
        if earlier.ok and years[-1] in earlier.years:
            i = earlier.years.index(years[-1])
            out.update(expected=earlier.values[i], expected_low=earlier.lower[i], expected_high=earlier.upper[i],
                       surprise_pct=_pct(values[-1], earlier.values[i]),
                       outside=not (earlier.lower[i] <= values[-1] <= earlier.upper[i]))
    if len(years) >= fc.MIN_POINTS:  # where every year points next, for HORIZON years
        ahead = fc.forecast(years, values, horizon=HORIZON, bounds=bounds, start_year=start_year)
        if ahead.ok:
            chosen = next((sc for sc in ahead.scores if sc.key == ahead.key), None)
            out.update(next_year=ahead.years[0], next=ahead.values[0], next_low=ahead.lower[0], next_high=ahead.upper[0],
                       outlook_pct=_pct(ahead.values[0], values[-1]), formula=ahead.key,
                       path_years=list(ahead.years), path=[round(v, 4) for v in ahead.values],
                       path_low=[round(v, 4) for v in ahead.lower], path_high=[round(v, 4) for v in ahead.upper],
                       outlook10_pct=_pct(ahead.values[-1], values[-1]), error_pct=chosen.error_pct if chosen else None)
    return out


def flags(row: dict, newest_year: Optional[int]) -> list[str]:
    """Why a series needs a person's eye before its move is taken at face value (FLAGS keys)."""
    out = []
    last, prev = row.get("last"), row.get("prev")
    if last is not None and prev is not None and last and prev:
        ratio = abs(last / prev)
        if ratio >= TENFOLD or ratio <= 1 / TENFOLD or ((last > 0) != (prev > 0) and not row.get("percent_change_ok")):
            out.append("check")  # a volume or share doesn't change sign: a change column filed under a value heading
    if prev is not None and abs(prev) < SMALL_BASE and not row.get("percent"):
        out.append("small base")
    if newest_year is not None and row.get("last_year") is not None and row["last_year"] < newest_year - STALE_YEARS:
        out.append("stale")
    return out


def _clean(v: Optional[float]) -> Optional[float]:
    return None if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else round(float(v), 4)


@dataclass
class Scan:
    """One data version's insights: when and for which version they were worked out, and one row per series."""
    version: int
    generated_at: str
    rows: list[dict]
    newest_year: Optional[int] = None
    previous_version: Optional[int] = None
    seconds: float = 0.0
    format: int = FORMAT

    def to_json(self) -> bytes:
        """The scan as gzipped JSON."""
        return gzip.compress(json.dumps(self.__dict__, separators=(",", ":")).encode("utf-8"))

    @classmethod
    def from_file(cls, path: Path) -> "Scan":
        """A scan saved by `to_json`."""
        data = json.loads(gzip.decompress(path.read_bytes()))
        found = cls(**{k: data.get(k) for k in ("version", "generated_at", "rows", "newest_year", "previous_version", "seconds")})
        found.format = int(data.get("format") or 1)  # scans saved before formats were recorded are format 1
        return found


def scan(repo: AnalyticsRepository, version: int, previous: Optional[Scan] = None, progress: Optional[Callable[[int, int], None]] = None,
         topics: bool = True) -> Scan:
    """Score every series of the data `repo` serves (see the module docstring). `previous` is the last version's scan, for
    the outlook revision; `progress(done, total)` is called as it goes."""
    started = time.perf_counter()
    points = repo.get_series_points()
    catalog = repo.get_title_catalog()
    titles = {r["title_key"]: r for r in catalog.iter_rows(named=True)} if not catalog.is_empty() else {}
    work: list[dict] = []
    if not points.is_empty():
        grouped = (points.filter(pl.col("measure").str.contains(CHANGE_RE.pattern).not_() & pl.col("series").str.contains(CHANGE_RE.pattern).not_())
                   .group_by("title_key", "series", "measure", maintain_order=True)
                   .agg("data_year", "value", pl.col("unit").drop_nulls().first().alias("unit"), pl.col("linked").tail(2).alias("linked")))
        for r in grouped.iter_rows(named=True):
            info = titles.get(r["title_key"], {})
            if CHANGE_RE.search(info.get("title") or ""):  # a whole table of changes ("Advertising Spending Growth by Medium")
                continue
            units = info.get("units") or ""
            try:
                section = table_guide.topic(int(info.get("last_year") or 0), str(info.get("table_number") or ""), info.get("title") or "")
            except Exception:  # noqa: BLE001 (an odd table number never stops the scan)
                section = "Other"
            work.append({"key": f"t|{r['title_key']}|{r['series']}|{r['measure']}", "kind": "table", "title": info.get("title") or r["title_key"],
                         "table_number": info.get("table_number"), "series": r["series"], "measure": r["measure"], "units": units, "section": section,
                         "percent": bool(r["unit"] == "%" or PERCENT_RE.search(units) or PERCENT_RE.search(r["measure"] or "")),
                         "href": series_href(r["title_key"], r["measure"], r["series"]), "linked": any(r["linked"] or []),
                         "years": [int(y) for y in r["data_year"]], "values": [float(v) for v in r["value"]]})
    if topics:
        from models import indicators as ind
        for graph in ind.catalog(repo):
            df = ind.load(repo, graph)
            if df.is_empty():
                continue
            for (line,), part in df.sort("data_year").group_by(["line"], maintain_order=True):
                work.append({"key": f"g|{graph.id}|{line}", "kind": "topic", "title": graph.title, "table_number": None, "series": line,
                             "section": graph.topic,
                             "measure": "", "units": graph.unit, "percent": graph.percent, "href": f"/topics/{graph.id}", "graph": graph.id,
                             "linked": bool(part["link_how"].tail(2).is_not_null().any()),
                             "years": [int(y) for y in part["data_year"]], "values": [float(v) for v in part["value"]]})
    newest = max((w["years"][-1] for w in work if w["years"]), default=None)
    start = newest + 1 if newest else None
    before = {r["key"]: r for r in (previous.rows if previous else [])}
    rows = []
    for n, w in enumerate(work):
        if progress and n % 250 == 0:
            progress(n, len(work))
        years, values = w.pop("years"), w.pop("values")
        try:
            result = score(years, values, percent=w["percent"], start_year=start)
        except Exception:  # noqa: BLE001 (one odd series never stops the scan)
            logger.exception("Couldn't score %s", w["key"])
            continue
        row = {**w, **{k: (_clean(v) if isinstance(v, float) else v) for k, v in result.items()},
               "outlook_class": None,
               "years": years[-HISTORY:], "values": [round(v, 4) for v in values[-HISTORY:]], "points": len(years)}
        old = before.get(w["key"])
        row["was_next"] = old.get("next") if old else None
        row["revision_pct"] = _clean(_pct(row["next"], row["was_next"])) if old and old.get("next_year") == row["next_year"] else None
        row["flags"] = flags(row, newest)
        row["outlook_class"] = classify({**row, "newest_year": newest})
        rows.append(row)
    if progress:
        progress(len(work), len(work))
    return Scan(version=version, generated_at=time.strftime("%Y-%m-%d %H:%M"), rows=rows, newest_year=newest,
                previous_version=previous.version if previous else None, seconds=round(time.perf_counter() - started, 1))


RISE_PCT = 15.0   # a projected change of at least this much over the HORIZON (or POINTS for shares) counts as a move
POINTS = 4.0
MIN_HISTORY = 6   # years of history a ten-year outlook needs before it's called (fewer: too uncertain)
RECENT = 2        # the series must have a figure within this many years of the newest data
BEYOND = 300.0    # a projected rise of more than this (fourfold) is further than any history here supports
# Tables about how the survey was run (who was recruited, weights, strata) and rows of non-answers describe the survey, not
# the mail: their outlook isn't called.
SURVEY_RE = re.compile(r"recruit|retrieval|\bsampl|\bweight|stratum|strata|diary-completing|DK/RF|don.t know|refused|rather not say", re.I)
CLASSES = {"rising": "Coming up", "declining": "In decline", "steady": "Holding steady", "uncertain": "Too uncertain to call"}


def confidence(row: dict) -> str:
    """"high", "medium" or "low": how close the chosen formula came on the series' own recent years (models/forecast.py's
    back-test), so a projection from a series it couldn't predict is shown as such."""
    err = row.get("error_pct")
    if err is None:
        return "low"
    return "high" if err <= 5 else "medium" if err <= 15 else "low"


def classify(row: dict) -> Optional[str]:
    """Where a series is heading over the HORIZON (CLASSES): coming up (a rise of RISE_PCT or more, or POINTS for a share, that
    the forecast is confident of, or whose whole likely range ends above today), in decline (the same, falling), holding steady
    (a smaller change either way), or too uncertain to call: a big move the formula couldn't back up, from fewer than
    MIN_HISTORY years, a series with nothing recent, a survey-method table or non-answer row (SURVEY_RE), or one that runs
    within 10% of zero, into a share's 0 or 100, or past BEYOND. None
    without a path."""
    path, last = row.get("path"), row.get("last")
    if not path or last is None:
        return None
    pct = row.get("outlook10_pct")
    pts = path[-1] - last
    big = abs(pts) >= POINTS if row.get("percent") else (pct is not None and abs(pct) >= RISE_PCT)
    if not big:
        return "steady"
    if (row.get("points") or 0) < MIN_HISTORY or (row.get("newest_year") and row["last_year"] < row["newest_year"] - RECENT):
        return "uncertain"
    if SURVEY_RE.search(f"{row.get('title') or ''} {row.get('series') or ''}"):
        return "uncertain"
    # A straight line run into zero (or a share run into 0 or 100), or a rise beyond BEYOND, is the formula's limit, not a call.
    floor = path[-1] <= abs(last) * 0.10 if last > 0 else False
    ceiling = bool(row.get("percent")) and (path[-1] >= 99.5 or path[-1] <= 0.5)
    if floor or ceiling or (pct is not None and pct > BEYOND):
        return "uncertain"
    sure = confidence(row) != "low"
    if pts > 0 and (sure or row["path_low"][-1] > last):
        return "rising"
    if pts < 0 and (sure or row["path_high"][-1] < last):
        return "declining"
    return "uncertain"


def _measure(row: dict, by: str) -> Optional[float]:
    return {"move": row.get("move_pct"), "surprise": row.get("surprise_pct"), "revision": row.get("revision_pct")}.get(by)


def rank(rows: Iterable[dict], *, by: str = "move", direction: str = "both", scope: str = "all", flagged: bool = False,
         stale: bool = False, query: str = "", latest_only: bool = False, newest_year: Optional[int] = None,
         limit: Optional[int] = None) -> list[dict]:
    """The series ordered by the size of their `by` change (RANKINGS), largest first. Inputs may come from the browser: an
    unknown `by`, `direction` or `scope` falls back to the default. The same numbers printed under two names (an executive
    summary repeating a chapter's table, a Topics line drawn from a table) are shown once, the Topics line first."""
    by = by if isinstance(by, str) and by in RANKINGS else "move"
    direction = direction if isinstance(direction, str) and direction in DIRECTIONS else "both"
    scope = scope if isinstance(scope, str) and scope in SCOPES else "all"
    words = [w for w in str(query or "").lower().split() if w][:8]
    picked = []
    for row in rows:
        value = _measure(row, by)
        if value is None or (scope == "topics" and row.get("kind") != "topic"):
            continue
        if (direction == "up" and value <= 0) or (direction == "down" and value >= 0):
            continue
        marks = set(row.get("flags") or [])
        if (not flagged and marks - {"stale"}) or (not stale and "stale" in marks):
            continue
        if latest_only and newest_year is not None and row.get("last_year") != newest_year:
            continue
        if words:
            text = f"{row.get('title', '')} {row.get('series', '')} {row.get('measure', '')} {row.get('table_number') or ''}".lower()
            if not all(w in text for w in words):
                continue
        picked.append(row)
    picked.sort(key=lambda r: (-abs(_measure(r, by)), r.get("kind") != "topic", r.get("key")))
    out, seen = [], set()
    for row in picked:
        twin = (row.get("last_year"), row.get("prev_year"), row.get("last"), row.get("prev"))
        if twin in seen:
            continue
        seen.add(twin)
        out.append(row)
        if limit and len(out) >= limit:
            break
    return out


def headline(row: dict, by: str = "move") -> str:
    """One sentence for a series' change ("Packages per household: 39.8 in 2025, down 17.9% from 48.5 in 2024.")."""
    name = f"{row.get('title')}: {row.get('series')}"
    unit = "%" if row.get("percent") and (row.get("units") or "").strip().startswith("%") else ""
    fmt = lambda v: f"{v:,.1f}{unit}" if abs(v) < 1000 else f"{v:,.0f}{unit}"  # noqa: E731
    if by == "surprise" and row.get("expected") is not None:
        word = "above" if row["surprise_pct"] > 0 else "below"
        return (f"{name}: {fmt(row['last'])} in {row['last_year']}, {abs(row['surprise_pct']):.1f}% {word} the {fmt(row['expected'])} the "
                f"forecast expected" + (" (outside its likely range)." if row.get("outside") else "."))
    if by == "revision" and row.get("revision_pct") is not None:
        word = "raised" if row["revision_pct"] > 0 else "lowered"
        return (f"{name}: the {row['next_year']} forecast was {word} {abs(row['revision_pct']):.1f}%, from {fmt(row['was_next'])} to "
                f"{fmt(row['next'])}.")
    if row.get("move_pct") is None:
        return f"{name}: {fmt(row['last'])} in {row['last_year']}."
    word = "up" if row["move_pct"] > 0 else "down"
    return f"{name}: {fmt(row['last'])} in {row['last_year']}, {word} {abs(row['move_pct']):.1f}% from {fmt(row['prev'])} in {row['prev_year']}."


@dataclass
class State:
    """Where the background scan is: running or not, how far it got, for which version."""
    running: bool = False
    writing: bool = False   # the scan is saved; the Outlook summary is being written
    done: int = 0
    total: int = 0
    version: Optional[int] = None
    error: str = ""
    started: float = field(default_factory=time.monotonic)


class InsightService:
    """The scans on disk, and the background scan of the live data version (one at a time, started by `ensure`)."""

    def __init__(self, folder: str | Path, repo: AnalyticsRepository, version: Callable[[], int]):
        self.folder = Path(folder)
        self.repo = repo
        self.version = version  # the live data version (DataService.version)
        self.state = State()
        self._lock = threading.Lock()
        self._cache: dict[int, Scan] = {}
        self._thread: Optional[threading.Thread] = None

    def _path(self, version: int) -> Path:
        return self.folder / f"insights-v{int(version):04d}.json.gz"

    def _versions(self) -> list[int]:
        found = []
        for p in self.folder.glob("insights-v*.json.gz"):
            m = re.fullmatch(r"insights-v(\d+)\.json\.gz", p.name)
            if m:
                found.append(int(m.group(1)))
        return sorted(found)

    def load(self, version: int) -> Optional[Scan]:
        """One version's scan, or None (kept in memory once read)."""
        if version in self._cache:
            return self._cache[version]
        path = self._path(version)
        if not path.is_file():
            return None
        try:
            found = Scan.from_file(path)
        except (OSError, ValueError, TypeError):
            logger.exception("Couldn't read %s", path)
            return None
        self._cache = {version: found}  # one in memory at a time: the newest one pages ask for
        return found

    def latest(self) -> Optional[Scan]:
        """The scan of the live version if it's done, else the newest one there is (pages say which version it's for)."""
        live = self.version()
        return self.load(live) or next((self.load(v) for v in reversed(self._versions()) if v < live), None)

    def current(self, version: int) -> bool:
        """Whether `version` has a scan saved in this code's FORMAT (an older one is still shown until it's redone)."""
        found = self.load(version)
        return found is not None and found.format == FORMAT

    def ensure(self) -> bool:
        """Start scanning the live version in the background unless it's scanned (in the current FORMAT) or being scanned.
        True if it started."""
        live = self.version()
        with self._lock:
            if self.state.running or self.current(live):
                return False
            if self._path(live).is_file():
                logger.info("The insights for data version %s were saved in an older format: scanning again", live)
            self.state = State(running=True, version=live)
        self._thread = threading.Thread(target=self._run, args=(live,), name="cx-insights", daemon=True)
        self._thread.start()
        return True

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Wait for a running scan (and its Outlook summary) to finish (scripts and tests). True when none is running any more."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return not (self.state.running or self.state.writing)

    def _run(self, version: int) -> None:
        try:
            previous = next((self.load(v) for v in reversed(self._versions()) if v < version), None)

            def progress(done, total):
                """Keep the page's status line up to date."""
                self.state.done, self.state.total = done, total

            result = scan(self.repo, version, previous, progress)
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self._path(version).with_suffix(".tmp")
            tmp.write_bytes(result.to_json())
            tmp.replace(self._path(version))
            self._cache = {version: result}  # replaces an older-format scan of the same version already read
            for old in self._versions()[:-KEEP]:
                self._path(old).unlink(missing_ok=True)
                self._summary_path(old).unlink(missing_ok=True)
            logger.info("Insights for data version %s: %s series in %.0f s", version, len(result.rows), result.seconds)
            self.state.running, self.state.writing = False, True  # the scan is in use from here; the summary follows
            self._write_summary(result)
        except Exception as exc:  # noqa: BLE001 (reported on the page; the previous scan stays in use)
            logger.exception("The insights scan failed")
            self.state.error = str(exc)
        finally:
            self.state.running = False
            self.state.writing = False

    # -- the Outlook's summary (models/outlook.py), written once per scan beside it -------------------------------------------

    def _summary_path(self, version: int) -> Path:
        return self.folder / f"summary-v{int(version):04d}.json"

    def _write_summary(self, scan_: Scan) -> None:
        """The Outlook summary for a scan, by the AI model when it's ready and its numbers check out, kept beside the scan."""
        from ai import providers
        from models import outlook

        rising, declining = outlook.rank(scan_.rows, "rising", limit=5), outlook.rank(scan_.rows, "declining", limit=5)
        tally = outlook.counts(scan_.rows)
        try:
            provider = providers.get_provider()
        except Exception:  # noqa: BLE001
            provider = None
        text = outlook.narrate(provider, rising, declining, tally)
        data = {"text": text, "by": getattr(provider, "description", "") if text else "", "generated_at": time.strftime("%Y-%m-%d %H:%M")}
        try:
            self._summary_path(scan_.version).write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            logger.exception("Couldn't keep the Outlook summary")

    def summary(self, version: int) -> Optional[dict]:
        """The AI-written Outlook summary of one version's scan ({"text", "by", "generated_at"}; text None when the model
        wasn't ready or got a number wrong), or None while it's still being written."""
        path = self._summary_path(version)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
