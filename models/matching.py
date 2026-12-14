"""Matching new data to what's already published: which table it continues, and which rows are which.

Topics and Compare stitch a series together by table title and row name, so new
data only joins a series when its names match. These suggestions do the
matching; the person adding the data confirms them.

- `suggest_tables`: published titles ranked by how alike the titles are and how
  many row names they share.
- `row_renames`: incoming row names that aren't published under that title,
  with the closest published name.
- `similar_titles`: other titles of the same table (titles drift between
  editions), so the assistant can stitch a Topics line across them.
"""
from __future__ import annotations

from difflib import SequenceMatcher, get_close_matches
from typing import Iterable

from etl.normalize import title_key
from models.repository import AnalyticsRepository

ROW_CUTOFF = 0.75
TITLE_CUTOFF = 0.6


def _rows_by_title(repo: AnalyticsRepository) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for key, series in repo.get_title_rows().iter_rows():
        out.setdefault(key, set()).add(series)
    return out


def suggest_tables(repo: AnalyticsRepository, title: str, row_names: Iterable[str], limit: int = 5) -> list[dict]:
    """Published titles ranked by title similarity and shared row names (best `limit`, score >= 0.3)."""
    key = title_key(title or "")
    wanted = {r.lower() for r in row_names if r}
    rows = _rows_by_title(repo)
    scored = []
    for t in repo.get_title_catalog().iter_rows(named=True):
        title_score = SequenceMatcher(None, key, t["title_key"]).ratio() if key else 0.0
        theirs = {r.lower() for r in rows.get(t["title_key"], ())}
        theirs |= {r.split(" › ", 1)[-1] for r in theirs}
        shared = len(wanted & theirs)
        row_score = shared / len(wanted) if wanted else 0.0
        score = (0.6 * title_score + 0.4 * row_score) if key else row_score
        if score >= 0.3:
            scored.append({**t, "score": round(score, 2), "shared_rows": shared})
    scored.sort(key=lambda t: (-t["score"], -t["reports"]))
    return scored[:limit]


def row_renames(repo: AnalyticsRepository, key: str, row_names: Iterable[str]) -> dict[str, str]:
    """{incoming name: published name} for names that differ only by case or a close spelling."""
    published = sorted(_rows_by_title(repo).get(key, ()))
    by_lower = {p.lower(): p for p in published}
    plain = {p.split(" › ", 1)[-1]: p for p in published}
    out = {}
    for name in row_names:
        if not name or name in published:
            continue
        if name.lower() in by_lower:
            out[name] = by_lower[name.lower()]
            continue
        close = get_close_matches(name, list(plain), n=1, cutoff=ROW_CUTOFF)
        if close and plain[close[0]] != name:
            out[name] = plain[close[0]]
    return out


def similar_titles(repo: AnalyticsRepository, key: str, limit: int = 6) -> list[str]:
    """Other title_keys alike enough to be the same table under a drifted title."""
    keys = repo.get_title_catalog()["title_key"].to_list()
    return [k for k in get_close_matches(key, keys, n=limit + 1, cutoff=TITLE_CUTOFF) if k != key][:limit]


def similar_rows(repo: AnalyticsRepository, keys: Iterable[str], row: str) -> list[str]:
    """`row` and its close spellings among the rows printed under `keys` (row aliases for a line)."""
    rows = _rows_by_title(repo)
    pool = sorted(set().union(*(rows.get(k, set()) for k in keys)))
    plain = row.split(" › ", 1)[-1]
    found = [row] + [p for p in pool if p != row and (p.split(" › ", 1)[-1] == plain or p.lower() == row.lower())]
    found += [p for p in get_close_matches(row, pool, n=4, cutoff=0.88) if p not in found]
    return found
