"""Every number the deck charts, worked out from the live data version, git, the logs and the code (never typed in).

`gather()` writes screenshots/deck/deck_data.json, so a rebuild can reuse it (`load()`) and the numbers on the slides can be
checked later against what they were built from.
"""
from __future__ import annotations

import datetime as dt
import glob
import gzip
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "screenshots" / "deck" / "deck_data.json"

# Topics lines charted on the slides: graph id -> line names (as the Topics graph names them).
TOPIC_LINES = {
    "bills-paid-by-method-detail": ["Mail", "Automatic bank deduction", "Online (computer)", "Online (mobile phone)", "Credit card"],
    "bills-paid-by-method": ["Mail", "Electronic", "In person or by phone"],
    "internet-access": ["With internet access"],
    "online-shopping": ["Made an online purchase"],
    "personal-correspondence": ["Personal letters", "Holiday greeting cards", "Other greeting cards"],
    "packages-by-service": ["All packages"],
    "mail-by-market": ["Advertising", "Transactions", "Correspondence", "Packages", "Periodicals"],
    "household-share-of-mail": ["All mail (Postal Service total)", "Mail received or sent by households"],
    "package-contents": ["Clothing & shoes", "Health & medicine", "Books", "Food", "Checkbooks"],
    "advertising-treatment": ["Usually read it", "Read some", "Usually scan it", "Usually don't read it"],
}


def _repo():
    import sys
    sys.path.insert(0, str(ROOT))
    from models.repository import AnalyticsRepository
    from utils.db import DuckDBManager
    version = (ROOT / "data" / "versions" / "CURRENT").read_text().strip()
    version = version.removesuffix(".duckdb")
    db = DuckDBManager(ROOT / "data" / "versions" / f"{version}.duckdb", read_only=True)
    return version, db, AnalyticsRepository(db)


def _topics(repo) -> dict:
    import dashboard.indicator_view as iv
    import models.indicators as ind
    from models.repository import HdsFilters
    filters = HdsFilters.from_state({})
    out, catalog = {}, {i.id: i for i in ind.catalog(repo)}
    for gid, names in TOPIC_LINES.items():
        view = iv.compute(repo, catalog[gid], None, False, filters)
        lines = view.lines()
        out[gid] = {"title": catalog[gid].title, "unit": getattr(catalog[gid], "unit", ""),
                    "lines": {n: {"years": [int(y) for y in lines[n][0]], "values": [float(v) for v in lines[n][1]]}
                              for n in names if n in lines}}
    topics = Counter(i.topic for i in catalog.values())
    return {"series": out, "graphs": len(catalog), "per_topic": dict(topics)}


def _forecast(series: dict) -> dict:
    from models import forecast as fc
    line = series["bills-paid-by-method"]["lines"]["Mail"]
    years, values = line["years"], line["values"]
    res = fc.forecast(years, values, horizon=10, bounds=fc.classify_bounds(values, "%"))
    scores = {s.key: {"label": s.label, "mae": s.mae, "error_pct": s.error_pct, "holdout": s.holdout_years} for s in res.scores}
    return {"years": years, "values": values, "key": res.key, "label": res.label, "equation": res.equation,
            "f_years": res.years, "f_values": res.values, "lower": res.lower, "upper": res.upper, "scores": scores,
            "holdout": fc.holdout_years(len(years)), "step_error": res.step_error}


def _database(db) -> dict:
    q = lambda sql: db.query(sql, cache=False)  # noqa: E731
    one = lambda sql: db.scalar(sql, cache=False)  # noqa: E731
    reports = q("SELECT report_id, fiscal_year, page_count FROM hds_reports ORDER BY fiscal_year, report_id").to_dicts()
    per_report = {r["report_id"]: r["n"] for r in q("SELECT report_id, COUNT(*) AS n FROM hds_tables GROUP BY 1").to_dicts()}
    cells_per = {r["report_id"]: r["n"] for r in q("SELECT report_id, COUNT(*) AS n FROM hds_values GROUP BY 1").to_dicts()}
    issues = {r["kind"]: r["n"] for r in q("SELECT kind, COUNT(*) AS n FROM hds_issues GROUP BY 1 ORDER BY 2 DESC").to_dicts()}
    return {
        "reports": [{**r, "tables": per_report.get(r["report_id"], 0), "cells": cells_per.get(r["report_id"], 0)} for r in reports],
        "pages": sum(r["page_count"] or 0 for r in reports),
        "tables": one("SELECT COUNT(*) FROM hds_tables"),
        "titles": one("SELECT COUNT(DISTINCT title_key) FROM hds_tables"),
        "titles_multi": one("SELECT COUNT(*) FROM (SELECT title_key FROM hds_tables GROUP BY 1 HAVING COUNT(DISTINCT report_id) > 1)"),
        "cells": one("SELECT COUNT(*) FROM hds_values"),
        "numbers": one("SELECT COUNT(value) FROM hds_values"),
        "year_lo": one("SELECT MIN(period_year) FROM hds_values"), "year_hi": one("SELECT MAX(period_year) FROM hds_values"),
        "issues": issues,
    }


def _insights(repo, version: str) -> dict:
    """The insights scan of the live version: the saved one if it's in the current format, else scanned here (about 25 s), as the
    app itself does at start-up."""
    import os
    import sys
    sys.path.insert(0, str(ROOT))
    from models import insights as ins
    from models import outlook
    path = os.environ.get("DECK_INSIGHTS") or str(ROOT / "data" / "insights" / f"insights-{version}.json.gz")
    scan = ins.Scan.from_file(Path(path)) if Path(path).is_file() else None
    if scan is None or scan.format != ins.FORMAT:
        scan = ins.scan(repo, int(version.lstrip("v")))
    rows = scan.rows
    return {"series": len(rows), "seconds": scan.seconds, "counts": outlook.counts(rows),
            "kinds": dict(Counter(r.get("kind") for r in rows))}


def _git() -> dict:
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    by_area: dict[str, int] = defaultdict(int)
    for f in files:
        if not f.endswith(".py"):
            continue
        parts = f.split("/")
        area = "dashboard/pages" if f.startswith("dashboard/pages/") else (parts[0] if len(parts) > 1 else "root")
        try:
            by_area[area] += sum(1 for _ in open(ROOT / f, encoding="utf-8", errors="ignore"))
        except OSError:
            pass
    for f in [f for f in files if f.startswith("dashboard/assets/") and f.endswith((".js", ".css"))]:
        by_area["assets (JS + CSS)"] += sum(1 for _ in open(ROOT / f, encoding="utf-8", errors="ignore"))
    by_area["docs (Markdown)"] = sum(sum(1 for _ in open(ROOT / f, encoding="utf-8", errors="ignore"))
                                     for f in files if f.endswith(".md") and "pdfjs" not in f)
    log = subprocess.run(["git", "log", "--reverse", "--date=short", "--pretty=@%ad", "--numstat"], cwd=ROOT,
                         capture_output=True, text=True).stdout.splitlines()
    day, growth, commits = None, defaultdict(int), Counter()
    for line in log:
        if line.startswith("@"):
            day = line[1:]
            commits[day] += 1
        elif line.strip() and day:
            add, rem, name = line.split("\t", 2)
            if name.endswith(".py") and add != "-":
                growth[day] += int(add) - int(rem)
    total, cumulative = 0, []
    for d in sorted(growth):
        total += growth[d]
        cumulative.append([d, total])
    import sys
    import unittest
    sys.path.insert(0, str(ROOT / "tests"))
    tests = unittest.defaultTestLoader.discover(str(ROOT / "tests")).countTestCases()
    return {"lines": dict(sorted(by_area.items(), key=lambda kv: -kv[1])), "growth": cumulative, "commits": dict(commits),
            "n_commits": sum(commits.values()), "tests": tests,
            "test_files": sum(1 for f in files if f.startswith("tests/test_") and f.endswith(".py"))}


def _evals() -> list[dict]:
    out = []
    for f in sorted(glob.glob(str(ROOT / "logs" / "assistant_eval" / "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        res = d.get("results") or []
        out.append({"label": d.get("label") or Path(f).stem, "file": Path(f).name, "cases": len(res),
                    "passed": sum(1 for r in res if r.get("passed")),
                    "avg_seconds": round(sum(r.get("seconds") or 0 for r in res) / max(len(res), 1), 1),
                    "seconds": [round(r.get("seconds") or 0, 1) for r in res], "cases_named": [r.get("case") for r in res]})
    return out


def _code() -> dict:
    import sys
    sys.path.insert(0, str(ROOT))
    from auth.users import PERMISSIONS, ROLES
    import ai.guard as guard
    import dashboard.assistant as assistant
    import re
    source = Path(assistant.__file__).read_text(encoding="utf-8")
    tools = list(dict.fromkeys(re.findall(r'Tool\(\s*"([a-z_]+)"', source)))
    return {"roles": list(ROLES), "permissions": {k: sorted(v) for k, v in PERMISSIONS.items()},
            "tools": tools, "actions": sorted(getattr(guard, "ACTIONS", {}) or [])}


def _audit() -> dict:
    lines = []
    for f in sorted(glob.glob(str(ROOT / "logs" / "audit.log*"))):
        lines += open(f, encoding="utf-8", errors="ignore").read().splitlines()
    outcomes = Counter()
    for line in lines:
        for word in ("OK", "FAILED", "DENIED"):
            if f" {word} " in line:
                outcomes[word] += 1
                break
    return {"events": len(lines), "outcomes": dict(outcomes)}


def _checks(db) -> dict:
    """Cross-edition agreement (cells printed in two or more editions under a key that is unique in each report, as the coding
    log measured it), a sample of hds_values rows, and the linked-table counts."""
    import sys
    sys.path.insert(0, str(ROOT))
    from models import table_links as tl
    n, eq = db.query("""
        WITH v AS (SELECT t.title_key, v.row_label, v.column_label, v.period_year, v.report_id, v.value
                   FROM hds_values v JOIN hds_tables t USING (table_id) WHERE v.value IS NOT NULL AND v.period_year IS NOT NULL),
             u AS (SELECT title_key, row_label, column_label, period_year, report_id, any_value(value) AS value
                   FROM v GROUP BY ALL HAVING COUNT(*) = 1),
             p AS (SELECT a.value AS a, b.value AS b FROM u a JOIN u b ON a.title_key = b.title_key AND a.row_label = b.row_label
                   AND a.column_label = b.column_label AND a.period_year = b.period_year AND a.report_id < b.report_id)
        SELECT COUNT(*) AS n, SUM(CASE WHEN abs(a - b) < 0.0001 THEN 1 ELSE 0 END) AS eq FROM p""", cache=False).row(0)
    sample = db.query("""
        SELECT t.report_id, t.table_number, v.row_group, v.row_label, v.column_label, v.period_year, v.raw_text, v.value, v.unit
        FROM hds_values v JOIN hds_tables t USING (table_id)
        WHERE t.report_id = 'FY2023' AND t.table_number = 'A8-6' AND v.row_label IN ('Mail', 'Internet using Mobile Phone')
          AND v.period_year IN (2010, 2023) ORDER BY v.row_idx, v.col_idx""", cache=False).to_dicts()
    conversions = Counter()
    for link in tl.LINKS:
        for src in link.sources:
            for part in (src.parts if isinstance(src, tl.Sum) else (src,)):
                conversions[part.convert] += 1
            if isinstance(src, tl.Sum):
                conversions["sum"] += 1
    return {"pairs": int(n), "agree": int(eq), "agree_pct": round(100 * float(eq) / float(n), 1), "sample": sample, "links": len(tl.LINKS),
            "conversions": dict(conversions)}


def gather() -> dict:
    """Work everything out and cache it."""
    version, db, repo = _repo()
    topics = _topics(repo)
    data = {"built": dt.date.today().isoformat(), "version": version, "db": _database(db), "topics": topics,
            "forecast": _forecast(topics["series"]), "insights": _insights(repo, version), "git": _git(), "evals": _evals(),
            "code": _code(), "audit": _audit(), "checks": _checks(db)}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    return data


def load(refresh: bool = False) -> dict:
    """The cached numbers, or freshly gathered ones."""
    if refresh or not CACHE.exists():
        return gather()
    return json.loads(CACHE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    d = gather()
    print(json.dumps({k: d[k] for k in ("version", "insights", "audit")}, indent=1))
    print({k: v for k, v in d["db"].items() if k != "reports"})
    print(d["git"]["lines"], d["git"]["n_commits"], d["git"]["tests"], d["git"]["test_files"])
    print(d["forecast"]["key"], d["forecast"]["equation"], d["forecast"]["scores"])
    print(len(d["code"]["tools"]), d["code"]["tools"][:5], d["topics"]["graphs"], d["topics"]["per_topic"])
