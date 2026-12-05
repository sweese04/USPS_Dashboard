"""Published versions of the analytics database, kept like commits on a branch.

The dashboard never writes to the database it is serving. Publishing an approved
change copies the live version, applies the change to the copy, and saves it as
the next version; the app then switches to it. Every version stays on disk, so
rolling back is just pointing at an older one.

    data/analytics.duckdb      version 0: the PDF extraction, never modified again
    data/versions/v0001.duckdb the first published version, and so on
    data/versions/CURRENT      the file name of the live version
    data/versions/log.jsonl    one line per publish or rollback

Every process reads CURRENT, so several server processes (a hosted site later)
pick up a new version without talking to each other. `keep` limits how many old
versions stay on disk (0 keeps them all; the live one is never removed).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import duckdb

from models.schema import migrate

logger = logging.getLogger(__name__)

FILE_RE = re.compile(r"^v(\d{4,})\.duckdb$")
Apply = Callable[[duckdb.DuckDBPyConnection, int], Optional[str]]  # (connection, new version number) -> summary


@dataclass(frozen=True)
class Version:
    """A saved version: its number and its database file."""
    number: int
    path: Path


class VersionError(RuntimeError):
    """Publishing or rolling back failed; the live version is unchanged."""


class DataVersions:
    """The saved versions on disk, the pointer to the live one, and the log of publishes and rollbacks."""
    def __init__(self, base: str | Path, directory: str | Path, keep: int = 0):
        self.base = Path(base)
        self.dir = Path(directory)
        self.keep = keep
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # --- reading -----------------------------------------------------------------

    def path_of(self, number: int) -> Path:
        """The file of version `number` (0 is the base extraction file)."""
        return self.base if number == 0 else self.dir / f"v{number:04d}.duckdb"

    def numbers(self) -> list[int]:
        """Saved version numbers, oldest first (the base file, version 0, isn't listed)."""
        return sorted(int(m.group(1)) for f in self.dir.iterdir() if (m := FILE_RE.match(f.name)))

    def current(self) -> Version:
        """The live version, from the CURRENT pointer (version 0 before history starts)."""
        try:
            name = (self.dir / "CURRENT").read_text().strip()
        except FileNotFoundError:
            return Version(0, self.base)
        m = FILE_RE.match(name)
        if not m or not (self.dir / name).exists():
            raise VersionError(f"{self.dir / 'CURRENT'} names {name!r}, which isn't a saved version")
        return Version(int(m.group(1)), self.dir / name)

    def log(self) -> list[dict]:
        """Every publish and rollback, newest first."""
        try:
            lines = (self.dir / "log.jsonl").read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in reversed(lines) if line.strip()]

    # --- writing -----------------------------------------------------------------

    def publish(self, apply: Apply, **entry) -> Version:
        """Copy the live version, run `apply` on the copy, and make the copy live as the next version.

        `entry` (title, author, reviewer, request_id, ...) goes into the log. If
        `apply` raises, the copy is thrown away and the live version is unchanged.
        """
        with self._lock, _FileLock(self.dir / ".lock"):
            source = self.current()
            number = max([source.number, *self.numbers()]) + 1
            target = self.path_of(number)
            tmp = target.with_suffix(".duckdb.tmp")
            shutil.copyfile(source.path, tmp)
            try:
                con = duckdb.connect(str(tmp))
                try:
                    migrate(con)
                    summary = apply(con, number)
                    con.execute("CHECKPOINT")
                finally:
                    con.close()
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            os.replace(tmp, target)
            self._point_at(number)
            self._append({"action": "publish", "version": number, "from": source.number, "summary": summary, **entry})
            logger.info("Published data version %s (from %s): %s", number, source.number, entry.get("title", ""))
        return Version(number, target)

    def rollback(self, number: int, **entry) -> Version:
        """Make an earlier (or later) saved version live again. Nothing is deleted."""
        with self._lock, _FileLock(self.dir / ".lock"):
            if number not in self.numbers():
                raise VersionError(f"Version {number} isn't saved.")
            previous = self.current().number
            self._point_at(number)
            self._append({"action": "rollback", "version": number, "from": previous, **entry})
            logger.info("Data rolled back from version %s to %s", previous, number)
        return Version(number, self.path_of(number))

    def ensure_started(self, apply: Apply, **entry) -> Version:
        """Publish version 1 from the base file if there are no versions yet."""
        if self.numbers():
            return self.current()
        return self.publish(apply, **entry)

    def prune(self) -> list[int]:
        """Delete the oldest versions beyond `keep` (never the live one). Returns what was deleted.

        Call it after the app has switched to a new version: a file still open
        (on Windows) is skipped and tried again next time.
        """
        if self.keep <= 0:
            return []
        live = self.current().number
        removed = []
        for number in self.numbers()[: -self.keep]:
            if number == live:
                continue
            try:
                self.path_of(number).unlink()
                removed.append(number)
            except OSError:  # still open in this or another process; try again next time
                pass
        return removed

    def _point_at(self, number: int) -> None:
        tmp = self.dir / "CURRENT.tmp"
        tmp.write_text(self.path_of(number).name)
        os.replace(tmp, self.dir / "CURRENT")

    def _append(self, entry: dict) -> None:
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}
        with open(self.dir / "log.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")


class _FileLock:
    """Cross-process lock (create-exclusive file), so two servers never publish the same number.

    A lock file older than ten minutes is taken over (its process died mid-publish: a publish never takes that long). A live
    one is never taken: after `timeout` seconds of waiting the publish or rollback fails with VersionError and changes nothing,
    rather than running alongside the other one."""

    def __init__(self, path: Path, timeout: float = 60.0):
        self.path, self.timeout = path, timeout

    def __enter__(self):
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if self._stale():
                    self.path.unlink(missing_ok=True)
                    continue
                if time.monotonic() > deadline:
                    raise VersionError("Another publish or rollback is still running. Please try again in a minute.") from None
                time.sleep(0.1)

    def _stale(self) -> bool:
        try:
            return time.time() - self.path.stat().st_mtime > 600  # a publish never takes ten minutes
        except FileNotFoundError:
            return False

    def __exit__(self, *_exc):
        self.path.unlink(missing_ok=True)
