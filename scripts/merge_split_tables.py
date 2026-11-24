"""Join printed tables that the PDF extraction split into pieces (`FY2002:A3-71` + `FY2002:A3-71#2`) back into one table.

A one-off data clean-up, run by an operator: it publishes the result as a new data version (utils/versions.py), so the
running dashboard switches to it on its own and the previous version stays on disk for a rollback. It doesn't go through
a change request; the log line and the hds_changes row record it as "merge-split-tables".

Only two clean shapes are joined, and only when every piece has the same title and units and some cells:

  columns  every piece has the same row labels in the same order (a wide table cut down the middle): the pieces'
           columns are placed side by side, rows lined up by position.
  rows     every piece has the same column labels in the same order (a long table cut across): the pieces' rows
           are stacked, columns lined up by position.

Anything else (labels differ both ways, identical pieces, a repeated column label) is listed for a person to check
and left as it is. Cell values and text are never changed, only their table id and row/column positions.

    .venv/Scripts/python.exe scripts/merge_split_tables.py            # dry run: what would be joined, and the review list
    .venv/Scripts/python.exe scripts/merge_split_tables.py --apply    # publish the joined tables as the next version
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dashboard.config import DATA_DIR, DB_PATH  # noqa: E402
from models import changes  # noqa: E402
from utils.versions import DataVersions  # noqa: E402

CHANGE_ID = "merge-split-tables"
TITLE = "Joined tables the extraction split into pieces"


def plan(con: duckdb.DuckDBPyConnection) -> tuple[list[dict], list[dict]]:
    """Every split table: (joins to make, groups to review). A join is {kind, pieces: [table_id...], rows, cols} maps."""
    groups = con.execute("""
        SELECT report_id, table_number, list(table_id ORDER BY part), list(title ORDER BY part), list(units ORDER BY part),
               list(page_start ORDER BY part), list(page_end ORDER BY part)
        FROM hds_tables GROUP BY 1, 2 HAVING count(*) > 1 ORDER BY 1, 2""").fetchall()
    cells = {}
    for tid, r, c, rlabel, rgroup, clabel, cgroup in con.execute("""
            SELECT table_id, row_idx, col_idx, row_label, row_group, column_label, column_group FROM hds_values
            WHERE table_id IN (SELECT table_id FROM hds_tables WHERE table_id IN
                (SELECT table_id FROM hds_tables t JOIN (SELECT report_id, table_number FROM hds_tables GROUP BY 1, 2 HAVING count(*) > 1)
                 USING (report_id, table_number)))""").fetchall():
        piece = cells.setdefault(tid, {"rows": {}, "cols": {}})
        piece["rows"].setdefault(r, rlabel or "")
        piece["cols"].setdefault(c, (cgroup or "", clabel or ""))
    joins, review = [], []
    for report_id, number, ids, titles, units, starts, ends in groups:
        info = {"report_id": report_id, "table_number": number, "title": titles[0], "pieces": ids,
                "pages": f"{min(p for p in starts if p is not None)}-{max(p for p in ends if p is not None)}" if any(starts) else "?"}
        reason = _why_not(ids, titles, units, cells)
        if reason is None:
            rsig = [[cells[t]["rows"][r] for r in sorted(cells[t]["rows"])] for t in ids]
            csig = [[cells[t]["cols"][c] for c in sorted(cells[t]["cols"])] for t in ids]
            same_rows, same_cols = all(s == rsig[0] for s in rsig), all(s == csig[0] for s in csig)
            if same_rows and same_cols:
                reason = "the pieces have the same rows and columns (a repeat, or a table per group?)"
            elif same_rows:
                every = [label for s in csig for label in s]
                reason = "a column label appears in more than one piece" if len(set(every)) < len(every) else None
                kind = "columns"
            elif same_cols:
                kind = "rows"
            else:
                reason = "both the rows and the columns differ between pieces"
        if reason:
            review.append({**info, "reason": reason})
            continue
        joins.append({**info, "kind": kind, **_maps(kind, ids, cells)})
    return joins, review


def _why_not(ids, titles, units, cells) -> str | None:
    """Why this group can't be joined automatically, or None."""
    if any(t not in cells for t in ids):
        return "a piece has no cells"
    if len({_plain(t) for t in titles}) > 1:
        return "the pieces' titles differ"
    if len({_plain(u) for u in units} - {""}) > 1:
        return "the pieces' units differ"
    return None


CONTINUED = re.compile(r"\(?\s*(cont\.?|continued)\s*\)?\s*$", re.I)


def _plain(text) -> str:
    """A title or units for comparing pieces: lower case, without a "(cont.)" / "(continued)" ending."""
    return CONTINUED.sub("", (text or "").strip()).strip().lower()


def _maps(kind: str, ids: list[str], cells: dict) -> dict:
    """New positions for every piece after the first: {table_id: {old_row: new_row}} and {table_id: {old_col: new_col}}."""
    base = cells[ids[0]]
    rows, cols = {}, {}
    acc_max_row, acc_max_col = max(base["rows"]), max(base["cols"])
    base_rows, base_cols = sorted(base["rows"]), sorted(base["cols"])
    for tid in ids[1:]:
        own_rows, own_cols = sorted(cells[tid]["rows"]), sorted(cells[tid]["cols"])
        if kind == "columns":  # rows line up by position with the first piece; columns go after everything so far
            rows[tid] = dict(zip(own_rows, base_rows))
            cols[tid] = {c: c - own_cols[0] + acc_max_col + 1 for c in own_cols}
            acc_max_col = max(cols[tid].values())
        else:  # columns line up by position; rows go below everything so far
            cols[tid] = dict(zip(own_cols, base_cols))
            rows[tid] = {r: r - own_rows[0] + acc_max_row + 1 for r in own_rows}
            acc_max_row = max(rows[tid].values())
    return {"rows": rows, "cols": cols}


def apply_joins(con: duckdb.DuckDBPyConnection, joins: list[dict]) -> str:
    """Move the later pieces' cells into the first piece, widen its page range, and drop the emptied pieces."""
    rowmap = [(tid, old, new) for j in joins for tid, m in j["rows"].items() for old, new in m.items()]
    colmap = [(tid, old, new) for j in joins for tid, m in j["cols"].items() for old, new in m.items()]
    tablemap = [(tid, j["pieces"][0]) for j in joins for tid in j["pieces"][1:]]
    before = con.execute("SELECT count(*), sum(value), count(DISTINCT table_id) FROM hds_values").fetchone()
    con.execute("CREATE TEMP TABLE m_rows (table_id VARCHAR, old INTEGER, new INTEGER)")
    con.execute("CREATE TEMP TABLE m_cols (table_id VARCHAR, old INTEGER, new INTEGER)")
    con.execute("CREATE TEMP TABLE m_tables (table_id VARCHAR, new_id VARCHAR)")
    con.executemany("INSERT INTO m_rows VALUES (?, ?, ?)", rowmap)
    con.executemany("INSERT INTO m_cols VALUES (?, ?, ?)", colmap)
    con.executemany("INSERT INTO m_tables VALUES (?, ?)", tablemap)
    con.execute("UPDATE hds_values v SET row_idx = m.new FROM m_rows m WHERE v.table_id = m.table_id AND v.row_idx = m.old")
    con.execute("UPDATE hds_values v SET col_idx = m.new FROM m_cols m WHERE v.table_id = m.table_id AND v.col_idx = m.old")
    con.execute("UPDATE hds_values v SET table_id = m.new_id FROM m_tables m WHERE v.table_id = m.table_id")
    con.execute("""
        UPDATE hds_tables t SET page_start = a.ps, page_end = a.pe, notes = a.notes, change_id = ?
        FROM (SELECT m.new_id, min(t2.page_start) ps, max(t2.page_end) pe,
                     nullif(string_agg(DISTINCT nullif(trim(t2.notes), ''), ' | '), '') notes
              FROM (SELECT table_id, new_id FROM m_tables UNION SELECT new_id, new_id FROM m_tables) m
              JOIN hds_tables t2 ON t2.table_id = m.table_id GROUP BY 1) a
        WHERE t.table_id = a.new_id""", [CHANGE_ID])
    con.execute("""
        UPDATE hds_tables t SET n_rows = s.r + 1, n_cols = s.c + 1
        FROM (SELECT table_id, max(row_idx) r, max(col_idx) c FROM hds_values GROUP BY 1) s
        WHERE t.table_id = s.table_id AND t.table_id IN (SELECT new_id FROM m_tables)""")
    con.execute("DELETE FROM hds_tables WHERE table_id IN (SELECT table_id FROM m_tables)")
    after = con.execute("SELECT count(*), sum(value), count(DISTINCT table_id) FROM hds_values").fetchone()
    dupes = con.execute("SELECT count(*) FROM (SELECT 1 FROM hds_values GROUP BY table_id, row_idx, col_idx HAVING count(*) > 1)").fetchone()[0]
    orphans = con.execute("SELECT count(*) FROM hds_values WHERE table_id NOT IN (SELECT table_id FROM hds_tables)").fetchone()[0]
    if after[0] != before[0] or abs((after[1] or 0) - (before[1] or 0)) > 1e-6 or dupes or orphans or after[2] != before[2] - len(tablemap):
        raise RuntimeError(f"Check failed: cells {before[0]}->{after[0]}, sum {before[1]}->{after[1]}, duplicates {dupes}, orphans {orphans}")
    counts = Counter(j["kind"] for j in joins)
    summary = (f"Joined {len(joins)} printed tables that were split into pieces ({counts['columns']} side by side, "
               f"{counts['rows']} stacked); {len(tablemap)} pieces removed, {after[0]:,} cells unchanged in value")
    changes.record(con, change_id=CHANGE_ID, version=0, request_id=None, title=TITLE, message="One-off clean-up (scripts/merge_split_tables.py)",
                   author="system", reviewer="system", submitted_at=None, summary=summary)
    return summary


def main() -> None:
    """Dry run by default; --apply publishes the next version."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="publish the joined tables as the next data version")
    args = ap.parse_args()
    versions = DataVersions(DB_PATH, DATA_DIR / "versions")
    live = versions.current()
    con = duckdb.connect(str(live.path), read_only=True)
    joins, review = plan(con)
    con.close()
    counts = Counter(j["kind"] for j in joins)
    print(f"Live version {live.number} ({live.path.name}): {len(joins)} joins ({counts['columns']} side by side, {counts['rows']} stacked), "
          f"{len(review)} to review")
    for r in review:
        print(f"REVIEW\t{r['report_id']}\t{r['table_number']}\t{len(r['pieces'])} pieces\tpp {r['pages']}\t{r['title']}\t{r['reason']}")
    if not args.apply:
        print("Dry run; nothing changed. Re-run with --apply to publish.")
        return

    def write(con, number: int) -> str:
        """Applied to the copy that becomes the next version: the joins, then the version number on the hds_changes row."""
        summary = apply_joins(con, joins)
        con.execute("UPDATE hds_changes SET version = ? WHERE change_id = ?", [number, CHANGE_ID])
        return summary

    version = versions.publish(write, title=TITLE, author="system", reviewer="system")
    print(f"Published version {version.number} ({version.path.name}). Roll back from the Versions page if needed.")


if __name__ == "__main__":
    main()
