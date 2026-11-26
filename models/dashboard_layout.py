"""Each person's Dashboard: which cards it shows, how, and in what order. Pure rules plus a small owner-only store.

A layout is a list of cards. A card is a plain dict:

    kind    "tile" (one headline number: a Topics line, or the sum of several), "chart" (lines of one Topics graph, drawn
            as `style`), "movers" (biggest risers and fallers across every Topics line), "changes" (sentences about what
            changed, from the layout's own tiles), "insights" (the top movers from the latest insights scan:
            models/insights.py)
    graph   the Topics graph id (tile, chart)
    lines   the graph's line names it shows (tile: summed; chart: drawn)
    style   how a chart draws them (STYLES)
    size    how wide it is (SIZES: columns of a 24-column grid)
    label   a tile's own name (else its line's)

Everything about a layout arrives from the browser, so `validate` rebuilds it from known values only (kinds, styles, sizes,
graph ids and their lines in the published catalog, at most MAX_CARDS cards, short labels) and gives each card a fresh id.
Every account starts on DEFAULT (no stored row); `LayoutStore` keeps a person's own layout once they change it, readable
and writable only for that account (keyed by the signed-in user's id, never by anything the browser sends), and forgets it
on reset or when the account is deleted.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional

MAX_CARDS = 30
MAX_LINES = 8
LABEL_MAX = 60
KINDS = {"tile": "Headline number", "chart": "Chart", "movers": "Biggest risers and fallers", "changes": "What changed",
         "insights": "Top insights"}
STYLES = {"line": "Lines", "area": "Shaded lines", "grouped": "Bars side by side", "stacked": "Stacked bars",
          "share": "Shares of 100%", "mix": "Mix in the chosen year", "index": "Indexed (100 = first shared year)"}
SIZES = {"tile": 3, "s": 6, "m": 8, "l": 12, "xl": 16, "full": 24}  # columns of 24
SIZE_LABELS = {"tile": "Tile", "s": "Small", "m": "Medium", "l": "Half", "xl": "Large", "full": "Full width"}
KIND_SIZES = {"tile": ("tile", "s"), "chart": ("s", "m", "l", "xl", "full"), "movers": ("s", "m", "l", "xl", "full"),
              "changes": ("m", "l", "xl", "full"), "insights": ("s", "m", "l", "xl", "full")}
NEEDS_GRAPH = ("tile", "chart")

# The Dashboard every account starts with (and returns to on reset).
DEFAULT: list[dict] = [
    {"kind": "tile", "graph": "mail-received", "lines": ["First-Class Mail", "Marketing Mail (commercial)", "Marketing Mail (nonprofit)",
                                                       "Periodicals", "Packages"], "label": "All mail received"},
    {"kind": "tile", "graph": "mail-received", "lines": ["First-Class Mail"]},
    {"kind": "tile", "graph": "mail-received", "lines": ["Marketing Mail (commercial)", "Marketing Mail (nonprofit)"], "label": "Marketing Mail"},
    {"kind": "tile", "graph": "packages-received", "lines": ["Packages"]},
    {"kind": "tile", "graph": "periodicals-received", "lines": ["Periodicals"]},
    {"kind": "tile", "graph": "bills-paid-by-method", "lines": ["Electronic"], "label": "Bills paid electronically"},
    {"kind": "tile", "graph": "bills-paid-by-method", "lines": ["Mail"], "label": "Bills paid by mail"},
    {"kind": "tile", "graph": "internet-access", "lines": ["With internet access"], "label": "Households online"},
    {"kind": "chart", "graph": "mail-received", "style": "stacked", "size": "xl"},
    {"kind": "chart", "graph": "mail-received", "style": "mix", "size": "m"},
    {"kind": "chart", "graph": "bills-paid-by-method", "style": "share", "size": "m"},
    {"kind": "chart", "graph": "mail-received", "lines": ["First-Class Mail", "Packages"], "style": "index", "size": "m"},
    {"kind": "movers", "size": "m"},
    {"kind": "changes", "size": "l"},
    {"kind": "insights", "size": "l"},
]


def known(value: Any, allowed) -> bool:
    """Whether a value from the browser is one of `allowed` (a dict or list from the browser is never one, and never raises)."""
    return isinstance(value, str) and value in allowed


class LayoutError(ValueError):
    """A layout or a change to it that can't be accepted (the message is safe to show)."""


def _default_size(kind: str) -> str:
    return {"tile": "tile", "chart": "m", "changes": "l"}.get(kind, "m")


def card(kind: str, graph: Optional[str] = None, lines: Iterable[str] = (), *, style: Optional[str] = None, size: Optional[str] = None,
         label: Optional[str] = None) -> dict:
    """A new card (not yet validated)."""
    return {"kind": kind, "graph": graph, "lines": list(lines), "style": style, "size": size, "label": label}


def validate(cards: Any, graphs: dict[str, list[str]], percent: Optional[dict[str, bool]] = None) -> list[dict]:
    """A clean layout built only from known values (see the module docstring). `graphs` is {graph id: its line names} of the
    published catalog; cards on graphs that no longer exist are dropped (a reviewer may have removed one). Raises
    LayoutError when `cards` isn't a list of cards at all."""
    if not isinstance(cards, list):
        raise LayoutError("A Dashboard layout is a list of cards.")
    percent = percent or {}
    out = []
    for raw in cards[:MAX_CARDS]:
        if not isinstance(raw, dict) or not known(raw.get("kind"), KINDS):
            continue
        kind = raw["kind"]
        clean: dict = {"id": f"c{len(out) + 1}", "kind": kind, "graph": None, "lines": [], "style": None, "label": None}
        if kind in NEEDS_GRAPH:
            graph = raw.get("graph")
            if not known(graph, graphs):
                continue
            offered = graphs[graph]
            wanted = [ln for ln in (raw.get("lines") or []) if isinstance(ln, str) and ln in offered] if isinstance(raw.get("lines"), list) else []
            lines = list(dict.fromkeys(wanted))[:MAX_LINES] or (offered[:1] if kind == "tile" else offered[:MAX_LINES])
            if not lines:
                continue
            clean.update(graph=graph, lines=lines)
            if kind == "chart":
                style = raw.get("style")
                clean["style"] = style if known(style, STYLES) else ("share" if percent.get(graph) else "line")
        label = raw.get("label")
        if isinstance(label, str) and label.strip():
            clean["label"] = label.strip()[:LABEL_MAX]
        size = raw.get("size")
        clean["size"] = size if known(size, KIND_SIZES[kind]) else _default_size(kind)
        out.append(clean)
    return out


def move(cards: list[dict], card_id: str, step: int) -> list[dict]:
    """The layout with one card moved `step` places (−1 earlier, +1 later)."""
    ids = [c["id"] for c in cards]
    if card_id not in ids:
        raise LayoutError("That card is no longer on your Dashboard.")
    i = ids.index(card_id)
    j = min(max(i + (1 if step > 0 else -1), 0), len(cards) - 1)
    cards = list(cards)
    cards[i], cards[j] = cards[j], cards[i]
    return cards


def update(cards: list[dict], card_id: str, **changes) -> list[dict]:
    """The layout with one card changed (`remove=True` takes it off); validate the result before saving."""
    out = []
    found = False
    for c in cards:
        if c.get("id") == card_id:
            found = True
            if changes.get("remove"):
                continue
            c = {**c, **{k: v for k, v in changes.items() if k in ("lines", "style", "size", "label")}}
        out.append(c)
    if not found:
        raise LayoutError("That card is no longer on your Dashboard.")
    return out


def next_size(c: dict) -> str:
    """The card's next size, round the sizes its kind allows (the Size button)."""
    sizes = KIND_SIZES.get(c.get("kind"), ("m",))
    return sizes[(sizes.index(c["size"]) + 1) % len(sizes)] if c.get("size") in sizes else sizes[0]


class LayoutStore:
    """Each account's own Dashboard layout (SQLite, in the workspace database). One row per account that changed theirs."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS dashboard_layouts (
        owner_id   INTEGER PRIMARY KEY,
        layout     TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """

    def __init__(self, db_path: str | Path, audit=None):
        self.path = Path(db_path)
        self.audit = audit
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(self.SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def get(self, user) -> Optional[list[dict]]:
        """The account's saved layout (not yet validated against today's graphs), or None: they're on the default."""
        with closing(self._connect()) as con:
            row = con.execute("SELECT layout FROM dashboard_layouts WHERE owner_id = ?", [int(user.id)]).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[0])
        except ValueError:
            return None
        return data if isinstance(data, list) else None

    def save(self, user, cards: list[dict]) -> None:
        """Keep the account's layout (already validated)."""
        text = json.dumps(cards, separators=(",", ":"))
        with closing(self._connect()) as con, con:
            con.execute("INSERT INTO dashboard_layouts (owner_id, layout, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(owner_id) DO UPDATE SET layout = excluded.layout, updated_at = excluded.updated_at",
                        [int(user.id), text, datetime.now().isoformat(timespec="seconds")])

    def reset(self, user) -> None:
        """Back to the default: forget the account's layout."""
        self.forget(user.id)

    def forget(self, user_id: int) -> bool:
        """Delete an account's layout (reset, or the account deleted). True if there was one."""
        with closing(self._connect()) as con, con:
            return con.execute("DELETE FROM dashboard_layouts WHERE owner_id = ?", [int(user_id)]).rowcount > 0
