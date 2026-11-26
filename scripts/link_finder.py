"""Find which older tables a newer report's series continue: a dry-run helper for models/table_links.py.

For every series (table title, row, measure) printed by the newest reports (FY2024 on by default), this looks for a series
in the older reports whose values, in the years both printed, agree once one of the known conversions is applied:

    same        the same number (a renamed table, row or column)
    hh_billions billions of pieces nationally  ->  pieces per household per year  (÷ households in millions × 1000)
    hh_millions millions of pieces nationally  ->  pieces per household per year  (÷ households in millions)
    week        pieces per household per week  ->  pieces per household per year  (× 52)

Years in the newer reports' column headings ("2019 All Households") are read back with `table_links.repair_year`. Household counts
come from `models.table_links.households`. Nothing is written: it prints candidates, best first, for a person to check
and copy into the link registry.

    .venv/Scripts/python.exe scripts/link_finder.py                 # every FY2024+ series
    .venv/Scripts/python.exe scripts/link_finder.py --from 2025     # only FY2025's
    .venv/Scripts/python.exe scripts/link_finder.py --title "bill"  # titles containing "bill"
"""
from __future__ import annotations

import argparse
import bisect
import difflib
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dashboard.config import DATA_DIR, DB_PATH  # noqa: E402
from models.repository import AnalyticsRepository  # noqa: E402
from models.table_links import households, repair_year  # noqa: E402
from utils.db import DuckDBManager  # noqa: E402
from utils.versions import DataVersions  # noqa: E402

TOLERANCE = 0.03  # relative; printed values are rounded, and household counts are rounded to 0.1 million


def cells(repo: AnalyticsRepository):
    """(fiscal_year, report_id, table_number, title_key, series, measure, year, value) for every numeric cell, years repaired."""
    df = repo.db.query("""
        SELECT fiscal_year, report_id, table_number, title_key, row_group, row_label, column_group, column_label, period_year,
               data_year, value
        FROM v_hds_values WHERE value IS NOT NULL AND row_label IS NOT NULL AND title_key IS NOT NULL""")
    for r in df.iter_rows(named=True):
        measure, year = r["column_group"] or "Value", None  # the stored measure is what every query matches on
        repaired = repair_year(r["column_group"], r["period_year"], r["fiscal_year"])
        if repaired:
            measure, year = repaired
        series = r["row_label"] if r["row_group"] is None else f"{r['row_group']} › {r['row_label']}"
        yield (r["fiscal_year"], r["report_id"], r["table_number"], r["title_key"], series, measure, year or r["data_year"], r["value"])


def main() -> None:
    """Print link candidates."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="since", type=int, default=2024, help="first fiscal year counted as 'newer' (default 2024)")
    ap.add_argument("--title", default="", help="only newer titles containing this text")
    ap.add_argument("--min-years", type=int, default=2, help="years that must agree (default 2)")
    args = ap.parse_args()
    versions = DataVersions(DB_PATH, DATA_DIR / "versions")
    repo = AnalyticsRepository(DuckDBManager(versions.current().path, read_only=True))
    hh = {y: h.millions for y, h in households(repo).items()}
    old_by_year: dict[int, list[tuple[float, tuple]]] = defaultdict(list)
    new_series: dict[tuple, dict[int, float]] = defaultdict(dict)
    for fy, rid, tn, key, series, measure, year, value in cells(repo):
        if fy >= args.since:
            if args.title.lower() in key:
                new_series[(rid, tn, key, series, measure)].setdefault(year, value)
        else:
            old_by_year[year].append((value, (key, series, measure)))
    index = {y: (sorted(v for v, _ in vals), sorted(vals, key=lambda t: t[0])) for y, vals in old_by_year.items()}
    to_old = {  # what the old value must be for a given new value in year y
        "same": lambda v, y: v,
        "hh_billions": lambda v, y: v * hh[y] / 1000 if y in hh else None,
        "hh_millions": lambda v, y: v * hh[y] if y in hh else None,
        "week": lambda v, y: v / 52,
    }
    for (rid, tn, key, series, measure), points in sorted(new_series.items()):
        back = {y: v for y, v in points.items() if v not in (0, None)}
        if len(back) < args.min_years:
            continue
        found: dict[tuple, dict] = {}
        for name, conv in to_old.items():
            hits: dict[tuple, set] = defaultdict(set)
            for y, v in back.items():
                want = conv(v, y)
                if want is None or y not in index:
                    continue
                values, rows = index[y]
                lo, hi = sorted((want * (1 - TOLERANCE), want * (1 + TOLERANCE)))
                for i in range(bisect.bisect_left(values, lo), bisect.bisect_right(values, hi)):
                    hits[rows[i][1]].add(y)
            for target, years in hits.items():
                if len(years) >= args.min_years:
                    label = difflib.SequenceMatcher(None, series.lower(), target[1].lower()).ratio()
                    title = difflib.SequenceMatcher(None, key, target[0]).ratio()
                    score = len(years) + label + title
                    if score > found.get(target, {}).get("score", 0):
                        found[target] = {"score": score, "conv": name, "years": sorted(years), "label": label, "title": title}
        best = sorted(found.items(), key=lambda kv: -kv[1]["score"])[:3]
        best = [b for b in best if b[1]["label"] > 0.3 or b[1]["title"] > 0.5]
        if best:
            print(f"\n{rid} {tn} [{key}] {series} | {measure}  ({len(back)} yrs)")
            for (okey, oseries, omeasure), info in best:
                print(f"    {info['conv']:11s} {okey} :: {oseries} | {omeasure}   years={info['years']} "
                      f"label={info['label']:.2f} title={info['title']:.2f}")


if __name__ == "__main__":
    main()
