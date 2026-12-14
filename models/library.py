"""My files: each user's own Drive-style storage for the work they make in the dashboard.

What can be kept (the `kind` column):

- folder  organises the rest; folders nest.
- report  a PDF built on the Reports page (bytes on disk, build settings in `meta`).
- chart   a Plotly figure saved from a chart's "Save to My files" button (JSON in `payload`),
          reopened as a live, zoomable chart.
- graph   a draft from the retired Graph builder (JSON in `payload`); kept so people can rename, move or delete it, but
          no page opens it any more (Make a graph replaced the builder).
- sheet   an uploaded spreadsheet (CSV / Excel bytes on disk), opened into Add data.

Items belong to one user and are private: every method takes the acting `User`
and refuses (LibraryError) anything that isn't theirs, so a guessed id from the
browser gets nowhere. File bytes live under `<files_dir>/<user id>/<random>.bin`;
names people type are only labels and never become paths. Each user has a quota
(LIBRARY_QUOTA_MB). Metadata lives in the workspace SQLite file next to the
change requests (models/requests.py). Every change is written to the activity log.
"""
from __future__ import annotations  # needed: the store's `list` method would shadow `list[...]` in later annotations

import json
import os
import shutil
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from auth.users import User, is_system

KINDS = ("folder", "report", "chart", "graph", "sheet")
KIND_LABELS = {"folder": "Folder", "report": "Report (PDF)", "chart": "Chart", "graph": "Graph draft", "sheet": "Spreadsheet"}
MAX_NAME = 120
MAX_JSON = 2 * 1024 * 1024   # bytes of a saved chart or graph definition
MAX_FILE = 25 * 1024 * 1024  # bytes of one stored file
MAX_DEPTH = 8                # folder nesting

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER NOT NULL,
    parent_id   INTEGER,                 -- folder it sits in; NULL: the top level
    kind        TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    payload     TEXT,                    -- JSON for charts and graph drafts
    blob        TEXT,                    -- file name under files_dir/<owner_id>/ for reports and sheets
    size        INTEGER NOT NULL DEFAULT 0,
    meta        TEXT    NOT NULL DEFAULT '{}',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS library_owner ON library_items (owner_id, parent_id);
"""


class LibraryError(ValueError):
    """A request the store refuses, with a message fit to show the user."""


@dataclass(frozen=True)
class Item:
    """One stored item (without its contents; read those with `read_bytes` / `read_json`)."""

    id: int
    owner_id: int
    parent_id: Optional[int]
    kind: str
    name: str
    size: int
    meta: dict
    created_at: str
    updated_at: str

    @property
    def kind_label(self) -> str:
        """The kind as shown to people ("Report (PDF)")."""
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def is_folder(self) -> bool:
        """Whether this is a folder."""
        return self.kind == "folder"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_name(name: Optional[str], fallback: str = "Untitled") -> str:
    """A display name: one line, trimmed, at most MAX_NAME characters."""
    text = " ".join(str(name or "").split())[:MAX_NAME]
    return text or fallback


QUOTA_FULL = ("That would go over your {mb} MB of storage space. Please delete some files you no longer need, then try again.")


class LibraryStore:
    """Every user's files. Thread-safe by construction: each call opens its own short-lived connection."""

    def __init__(self, db_path: str | Path, files_dir: str | Path, quota_bytes: int = 500 * 1024 * 1024, audit=None):
        self.path = Path(db_path)
        self.files_dir = Path(files_dir)
        self.quota = quota_bytes
        self.audit = audit  # auth.audit.AuditLog, or None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    # --- reading -----------------------------------------------------------------

    def get(self, user: User, item_id: Any) -> Item:
        """The user's item with this id; LibraryError if it doesn't exist or isn't theirs (the two look the same)."""
        row = self._row(user, item_id)
        return _item(row)

    def list(self, user: User, parent_id: Optional[int] = None) -> list[Item]:
        """The items in one folder (None: the top level), folders first, then by name."""
        if parent_id is not None:
            self._folder(user, parent_id)
        with closing(self._connect()) as con:
            rows = con.execute(
                "SELECT * FROM library_items WHERE owner_id = ? AND parent_id IS ? "
                "ORDER BY kind != 'folder', name COLLATE NOCASE, id",
                (user.id, parent_id),
            ).fetchall()
        return [_item(r) for r in rows]

    def recent(self, user: User, kind: Optional[str] = None, limit: int = 50) -> list[Item]:
        """The user's files (not folders) anywhere, most recently changed first; optionally of one kind."""
        if (kind is not None and not isinstance(kind, str)) or type(limit) is not int:  # a page passed a browser value through
            return []
        sql = "SELECT * FROM library_items WHERE owner_id = ? AND kind != 'folder'"
        params: list[Any] = [user.id]
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        with closing(self._connect()) as con:
            rows = con.execute(sql + " ORDER BY updated_at DESC, id DESC LIMIT ?", (*params, limit)).fetchall()
        return [_item(r) for r in rows]

    def folders(self, user: User) -> list[tuple[int, str]]:
        """Every folder of the user as (id, "Parent / Child" path), for the Move picker."""
        with closing(self._connect()) as con:
            rows = con.execute("SELECT id, parent_id, name FROM library_items WHERE owner_id = ? AND kind = 'folder'",
                               (user.id,)).fetchall()
        by_id = {r["id"]: r for r in rows}

        def path(fid: int) -> str:
            """"Parent / Child" names from the top down to folder `fid`."""
            parts, seen = [], set()
            while fid in by_id and fid not in seen:
                seen.add(fid)
                parts.append(by_id[fid]["name"])
                fid = by_id[fid]["parent_id"]
            return " / ".join(reversed(parts))

        return sorted(((fid, path(fid)) for fid in by_id), key=lambda x: x[1].lower())

    def breadcrumbs(self, user: User, folder_id: Optional[int]) -> list[Item]:
        """The folders from the top level down to `folder_id` (empty at the top level)."""
        chain: list[Item] = []
        while folder_id is not None and len(chain) <= MAX_DEPTH:
            folder = self._folder(user, folder_id)
            chain.append(folder)
            folder_id = folder.parent_id
        return list(reversed(chain))

    def usage(self, user: User) -> int:
        """Bytes the user's files take (counted against the quota)."""
        with closing(self._connect()) as con:
            return con.execute("SELECT COALESCE(SUM(size), 0) FROM library_items WHERE owner_id = ?", (user.id,)).fetchone()[0]

    def read_bytes(self, user: User, item_id: Any) -> tuple[Item, bytes]:
        """A report's or spreadsheet's bytes."""
        row = self._row(user, item_id)
        if not row["blob"]:
            raise LibraryError("That item is a folder, chart or graph draft, so there is no file to download.")
        try:
            return _item(row), self._blob_path(user.id, row["blob"]).read_bytes()
        except FileNotFoundError:
            raise LibraryError("That file's contents are missing from storage. Please delete it and save it again.") from None

    def read_json(self, user: User, item_id: Any) -> tuple[Item, Any]:
        """A chart's figure or a graph draft's definition."""
        row = self._row(user, item_id)
        if row["payload"] is None:
            raise LibraryError("That item doesn't contain a saved chart or graph.")
        return _item(row), json.loads(row["payload"])

    # --- writing -----------------------------------------------------------------

    def create_folder(self, user: User, name: str, parent_id: Optional[int] = None) -> Item:
        """A new folder in `parent_id` (None: the top level), at most MAX_DEPTH deep."""
        if parent_id is not None and len(self.breadcrumbs(user, parent_id)) >= MAX_DEPTH:
            raise LibraryError(f"Folders can only be nested {MAX_DEPTH} levels deep. Please choose a folder nearer the top.")
        item = self._insert(user, "folder", clean_name(name, "New folder"), parent_id)
        self._log("create folder", user, item)
        return item

    def save_bytes(self, user: User, kind: str, name: str, data: bytes, *, parent_id: Optional[int] = None,
                   meta: Optional[dict] = None) -> Item:
        """Store a report or spreadsheet. Refused over MAX_FILE or the user's quota."""
        if kind not in ("report", "sheet"):
            raise LibraryError(f"Can't store a {kind} as a file.")
        if len(data) > MAX_FILE:
            raise LibraryError(f"Files can be at most {MAX_FILE // 2**20} MB each. Please choose a smaller file.")
        self._check_quota(user, len(data))
        blob = f"{uuid.uuid4().hex}.bin"
        path = self._blob_path(user.id, blob)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        try:
            item = self._insert(user, kind, clean_name(name), parent_id, blob=blob, size=len(data), meta=meta)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self._log("save file", user, item, {"bytes": len(data)})
        return item

    def save_json(self, user: User, kind: str, name: str, payload: Any, *, parent_id: Optional[int] = None,
                  meta: Optional[dict] = None) -> Item:
        """Store a chart figure or a graph definition."""
        if kind not in ("chart", "graph"):
            raise LibraryError(f"Can't store a {kind} as JSON.")
        text = json.dumps(payload, separators=(",", ":"))
        if len(text) > MAX_JSON:
            raise LibraryError(f"That is too large to save, because it is over {MAX_JSON // 2**20} MB.")
        self._check_quota(user, len(text))
        item = self._insert(user, kind, clean_name(name), parent_id, payload=text, size=len(text), meta=meta)
        self._log("save file", user, item, {"bytes": len(text)})
        return item

    def update_json(self, user: User, item_id: Any, payload: Any, name: Optional[str] = None) -> Item:
        """Overwrite a saved graph draft or chart (Save again from the builder)."""
        item = self.get(user, item_id)
        if item.kind not in ("chart", "graph"):
            raise LibraryError("Only charts and graph drafts can be updated this way.")
        text = json.dumps(payload, separators=(",", ":"))
        if len(text) > MAX_JSON:
            raise LibraryError(f"That is too large to save, because it is over {MAX_JSON // 2**20} MB.")
        self._check_quota(user, len(text) - item.size)
        with closing(self._connect()) as con, con:
            self._reserve(con, user, len(text) - item.size)
            con.execute("UPDATE library_items SET payload = ?, size = ?, name = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                        (text, len(text), clean_name(name) if name is not None else item.name, _now(), item.id, user.id))
        updated = self.get(user, item.id)
        self._log("update file", user, updated)
        return updated

    def rename(self, user: User, item_id: Any, name: str) -> Item:
        """Give an item a new display name (an empty name keeps the old one)."""
        item = self.get(user, item_id)
        new = clean_name(name, item.name)
        self._update(user, item.id, name=new)
        self._log("rename file", user, item, {"to": new})
        return self.get(user, item.id)

    def move(self, user: User, item_id: Any, parent_id: Optional[int]) -> Item:
        """Move an item into a folder (None: the top level). A folder can't go inside itself."""
        item = self.get(user, item_id)
        if parent_id is not None:
            chain = self.breadcrumbs(user, parent_id)  # also checks the target is the user's folder
            if any(f.id == item.id for f in chain):
                raise LibraryError("A folder can't be moved inside itself or one of its own subfolders.")
            if item.is_folder and len(chain) + self._depth_below(user, item.id) >= MAX_DEPTH:
                raise LibraryError(f"Folders can only be nested {MAX_DEPTH} levels deep. Please choose a folder nearer the top.")
        self._update(user, item.id, parent_id=parent_id)
        self._log("move file", user, item, {"to_folder": parent_id})
        return self.get(user, item.id)

    def delete(self, user: User, item_id: Any) -> int:
        """Delete an item; a folder goes with everything in it. Returns how many items were removed."""
        item = self.get(user, item_id)
        ids, blobs = self._subtree(user, item.id)
        with closing(self._connect()) as con, con:
            con.executemany("DELETE FROM library_items WHERE id = ? AND owner_id = ?", [(i, user.id) for i in ids])
        for blob in blobs:
            self._blob_path(user.id, blob).unlink(missing_ok=True)
        self._log("delete file", user, item, {"items": len(ids)})
        return len(ids)

    def transfer_to_graveyard(self, owner_id: int, graveyard: User, username: str) -> Optional[Item]:
        """Move every item of a **deleted** account into the GraveYard account, inside one folder named after it, keeping its
        folders as they were; the file bytes move too. Returns that folder (None when the account had no files).

        This doesn't take the acting `User`: the account is already gone. Administrators then review
        and delete GraveYard files through `as_graveyard` (Users page, GraveYard tab).
        """
        owner_id = int(owner_id)
        with closing(self._connect()) as con:
            count = con.execute("SELECT COUNT(*) FROM library_items WHERE owner_id = ?", (owner_id,)).fetchone()[0]
        if not count:
            return None
        stamp = _now()[:10]
        folder = self._insert(graveyard, "folder", clean_name(f"{username} (account deleted {stamp})"), None,
                              meta={"deleted_account": username, "deleted_at": _now(), "original_owner_id": owner_id})
        with closing(self._connect()) as con, con:
            con.execute("UPDATE library_items SET owner_id = ?, parent_id = COALESCE(parent_id, ?), updated_at = ? WHERE owner_id = ?",
                        (graveyard.id, folder.id, _now(), owner_id))
        source = self.files_dir / str(owner_id)
        if source.is_dir() and source.resolve().parent == self.files_dir.resolve():
            target = self.files_dir / str(int(graveyard.id))
            target.mkdir(parents=True, exist_ok=True)
            for blob in source.iterdir():
                if blob.is_file():
                    os.replace(blob, target / blob.name)  # random names: nothing to collide with
            shutil.rmtree(source, ignore_errors=True)
        if self.audit is not None:
            self.audit.record("move files to the GraveYard", category="files", username="system", target=username,
                              detail={"items": count, "folder": folder.id})
        return self.get(graveyard, folder.id)

    def as_graveyard(self, actor: User, graveyard: User) -> User:
        """The GraveYard account to act as, for an administrator or root (`manage_library`); LibraryError for anyone else.

        The one sanctioned way to reach files that aren't the actor's own: only the GraveYard's (deleted accounts' files),
        only for those who manage the library, and every action is logged under the GraveYard account's items.
        """
        if not actor.can("manage_library") or not is_system(graveyard):
            raise LibraryError("Only administrators and root can open the GraveYard.")
        return graveyard

    # --- helpers -----------------------------------------------------------------

    def _row(self, user: User, item_id: Any) -> sqlite3.Row:
        try:
            item_id = int(item_id)
        except (TypeError, ValueError):
            raise LibraryError("That file doesn't exist. It may have been deleted in another window.") from None
        with closing(self._connect()) as con:
            row = con.execute("SELECT * FROM library_items WHERE id = ? AND owner_id = ?", (item_id, user.id)).fetchone()
        if row is None:
            raise LibraryError("That file doesn't exist. It may have been deleted in another window.")
        return row

    def _folder(self, user: User, folder_id: Any) -> Item:
        item = self.get(user, folder_id)
        if not item.is_folder:
            raise LibraryError("That isn't a folder, so nothing can be put inside it.")
        return item

    def _insert(self, user: User, kind: str, name: str, parent_id: Optional[int], *, payload: Optional[str] = None,
                blob: Optional[str] = None, size: int = 0, meta: Optional[dict] = None) -> Item:
        if parent_id is not None:
            self._folder(user, parent_id)
        now = _now()
        with closing(self._connect()) as con, con:
            self._reserve(con, user, size)
            new_id = con.execute(
                "INSERT INTO library_items (owner_id, parent_id, kind, name, payload, blob, size, meta, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (user.id, parent_id, kind, name, payload, blob, size, json.dumps(meta or {}, default=str), now, now),
            ).lastrowid
        return self.get(user, new_id)

    def _update(self, user: User, item_id: int, **fields) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)  # keys are fixed by the callers above, never user input
        with closing(self._connect()) as con, con:
            con.execute(f"UPDATE library_items SET {sets}, updated_at = ? WHERE id = ? AND owner_id = ?",
                        (*fields.values(), _now(), item_id, user.id))

    def _subtree(self, user: User, root_id: int) -> tuple[list[int], list[str]]:
        """Ids of an item and everything under it, and their file blobs."""
        ids, blobs, frontier = [], [], [root_id]
        with closing(self._connect()) as con:
            while frontier:
                marks = ",".join("?" * len(frontier))
                rows = con.execute(f"SELECT id, blob FROM library_items WHERE owner_id = ? AND id IN ({marks})",
                                   (user.id, *frontier)).fetchall()
                ids += [r["id"] for r in rows]
                blobs += [r["blob"] for r in rows if r["blob"]]
                children = con.execute(f"SELECT id FROM library_items WHERE owner_id = ? AND parent_id IN ({marks})",
                                       (user.id, *frontier)).fetchall()
                frontier = [r["id"] for r in children if r["id"] not in ids]
        return ids, blobs

    def _depth_below(self, user: User, folder_id: int) -> int:
        depth, frontier = 0, [folder_id]
        with closing(self._connect()) as con:
            while frontier and depth <= MAX_DEPTH:
                marks = ",".join("?" * len(frontier))
                frontier = [r[0] for r in con.execute(
                    f"SELECT id FROM library_items WHERE owner_id = ? AND kind = 'folder' AND parent_id IN ({marks})",
                    (user.id, *frontier))]
                depth += bool(frontier)
        return depth

    def _check_quota(self, user: User, adding: int) -> None:
        """Refuse early (before a file is written) when `adding` bytes would go over the quota. Only a first check: two saves
        at once could both pass it, so `_reserve` checks again inside the write itself."""
        if is_system(user):  # the GraveYard holds every deleted account's files: no quota
            return
        if self.quota and self.usage(user) + adding > self.quota:
            raise LibraryError(QUOTA_FULL.format(mb=self.quota // 2**20))

    def _reserve(self, con: sqlite3.Connection, user: User, adding: int) -> None:
        """Start the write transaction (BEGIN IMMEDIATE takes SQLite's write lock, which every process shares), then check the
        quota inside it: no other save can land between this check and the caller's INSERT or UPDATE."""
        con.execute("BEGIN IMMEDIATE")
        if is_system(user) or not self.quota or adding <= 0:
            return
        used = con.execute("SELECT COALESCE(SUM(size), 0) FROM library_items WHERE owner_id = ?", (user.id,)).fetchone()[0]
        if used + adding > self.quota:
            raise LibraryError(QUOTA_FULL.format(mb=self.quota // 2**20))

    def _blob_path(self, owner_id: int, blob: str) -> Path:
        return self.files_dir / str(int(owner_id)) / Path(blob).name

    def _log(self, action: str, user: User, item: Item, detail: Optional[dict] = None) -> None:
        if self.audit is not None:
            self.audit.record(action, category="files", user=user, target=f"{item.kind} {item.id}: {item.name}",
                              detail={"kind": item.kind, **(detail or {})})


def _item(row: sqlite3.Row) -> Item:
    return Item(id=row["id"], owner_id=row["owner_id"], parent_id=row["parent_id"], kind=row["kind"], name=row["name"],
                size=row["size"], meta=json.loads(row["meta"] or "{}"), created_at=row["created_at"], updated_at=row["updated_at"])
