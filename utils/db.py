"""DuckDB connection management and query-result caching.

`DuckDBManager` owns one root connection per process and hands each thread its
own cursor (DuckDB connections are not safe to share across threads, but
cursors on the same database are). Query results come back as Polars
DataFrames and are memoised in a TTL + LRU cache so repeated dashboard
callbacks don't re-scan heavy tables.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Union

import duckdb
import polars as pl

logger = logging.getLogger(__name__)

PathLike = Union[str, Path]
Params = Optional[Sequence[Any]]
Bootstrap = Callable[[duckdb.DuckDBPyConnection], None]

MEMORY_DB = ":memory:"

try:  # `.pl()` is zero-copy via Arrow; fall back to row materialisation without it.
    import pyarrow  # noqa: F401

    _HAS_ARROW = True
except ImportError:
    _HAS_ARROW = False


@dataclass
class CacheStats:
    """Hit, miss and eviction counts (shown by /healthz to administrators)."""
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    entries: int = 0


class QueryCache:
    """Thread-safe LRU cache with per-entry expiry."""

    def __init__(self, max_entries: int = 256, ttl_seconds: float = 300.0):
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._data: OrderedDict[str, tuple[float, pl.DataFrame]] = OrderedDict()
        self._lock = threading.Lock()
        self._stats = CacheStats()

    def get(self, key: str) -> Optional[pl.DataFrame]:
        """The cached frame for `key`, or None if missing or expired."""
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] < time.monotonic():
                if item is not None:
                    del self._data[key]
                self._stats.misses += 1
                return None
            self._data.move_to_end(key)
            self._stats.hits += 1
            return item[1]

    def set(self, key: str, value: pl.DataFrame, ttl: Optional[float] = None) -> None:
        """Cache `value` under `key` for `ttl` seconds (default: the cache's TTL), evicting the least recently used."""
        if self.max_entries <= 0:
            return
        expires_at = time.monotonic() + (self.ttl_seconds if ttl is None else ttl)
        with self._lock:
            self._data[key] = (expires_at, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)
                self._stats.evictions += 1

    def clear(self) -> None:
        """Forget everything (on a version switch or refresh)."""
        with self._lock:
            self._data.clear()

    def stats(self) -> CacheStats:
        """A snapshot of the counters."""
        with self._lock:
            return CacheStats(
                hits=self._stats.hits,
                misses=self._stats.misses,
                evictions=self._stats.evictions,
                entries=len(self._data),
            )


class DuckDBManager:
    """Process-wide DuckDB access point.

    - `bootstrap` runs once with a writable connection to create/seed tables.
    - File databases are then reopened read-only by default, which lets several
      worker processes (e.g. gunicorn) read the same file concurrently.
    - `:memory:` databases keep the bootstrap connection.
    - `switch()` moves to another file (a newly published data version, see
      utils/versions.py) without interrupting queries already running.
    """

    def __init__(
        self,
        database_path: PathLike = MEMORY_DB,
        *,
        bootstrap: Optional[Bootstrap] = None,
        read_only: bool = True,
        threads: int = 0,
        memory_limit: str = "",
        cache: Optional[QueryCache] = None,
    ):
        self.database_path = str(database_path)
        self.read_only = read_only and not self.is_memory
        self._config = {k: v for k, v in {"threads": threads, "memory_limit": memory_limit}.items() if v}
        self.cache = cache or QueryCache()
        self._local = threading.local()
        self._lock = threading.Lock()
        self._generation = 0  # bumped by switch(); thread cursors from an older root are replaced
        self._retired: list[duckdb.DuckDBPyConnection] = []
        self._relations: dict[str, Any] = {}  # name -> DataFrame registered on every cursor (see set_relations)
        self._registered: dict[str, Any] = {}  # the same, as the objects actually registered (Arrow tables when available)
        self._root = self._open(bootstrap)

    @property
    def is_memory(self) -> bool:
        """Whether this is an in-memory database (no file)."""
        return self.database_path == MEMORY_DB

    # -- connection lifecycle -------------------------------------------------

    def _open(self, bootstrap: Optional[Bootstrap]) -> duckdb.DuckDBPyConnection:
        if self.is_memory:
            conn = duckdb.connect(MEMORY_DB, config=self._config)
            if bootstrap:
                bootstrap(conn)
            return conn

        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        if bootstrap:
            try:
                with duckdb.connect(self.database_path, config=self._config) as conn:
                    bootstrap(conn)
            except duckdb.IOException:
                # Another process holds the write lock; it is responsible for bootstrapping.
                logger.warning("Skipping bootstrap: %s is locked by another process", self.database_path)

        return duckdb.connect(self.database_path, read_only=self.read_only, config=self._config)

    def cursor(self) -> duckdb.DuckDBPyConnection:
        """Return this thread's cursor, creating it on first use."""
        cur = getattr(self._local, "cursor", None)
        if cur is None or getattr(self._local, "generation", -1) != self._generation:
            with self._lock:
                cur = self._root.cursor()
                self._local.generation = self._generation
                # Registered under the lock: a Polars DataFrame converts itself to Arrow when registered, and two threads
                # converting the same frame at once fail with "RuntimeError: Already mutably borrowed" (seen on the first
                # page load after start-up, when several callbacks open their cursors together). `set_relations` hands
                # over Arrow tables, which are immutable, so this is a cheap safety net.
                for name, frame in self._registered.items():
                    cur.register(name, frame)
            self._local.cursor = cur
        return cur

    def set_relations(self, relations: dict[str, Any]) -> None:
        """Make in-memory DataFrames queryable by name on every cursor from now on (registered views, never written to the
        database file), replacing any registered before, and forget cached results. Used for the linked-table rows
        (models/table_links.py), which are worked out from the data being served.

        Polars frames are converted to Arrow tables once, here, so the cursors share an immutable copy instead of each
        converting the frame again (`relations` still returns the frames as given)."""
        registered = {name: _registrable(frame) for name, frame in relations.items()}
        with self._lock:
            self._relations = dict(relations)
            self._registered = registered
            self._generation += 1  # every thread opens a fresh cursor, with these registered
        self.cache.clear()

    @property
    def relations(self) -> dict[str, Any]:
        """The DataFrames registered by `set_relations` (name -> frame)."""
        return dict(self._relations)

    def switch(self, database_path: PathLike) -> None:
        """Serve another database file from now on, and forget cached results.

        The previous connection is kept until the next switch, so a query that
        started on it can finish.
        """
        database_path = str(database_path)
        if database_path == self.database_path:
            return
        new_root = duckdb.connect(database_path, read_only=self.read_only, config=self._config)
        with self._lock:
            for old in self._retired:
                old.close()
            self._retired = [self._root]
            self._root = new_root
            self.database_path = database_path
            self._generation += 1
        self.cache.clear()
        logger.info("Now serving %s", database_path)

    def close(self) -> None:
        """Close every connection, including ones kept for queries started before a switch."""
        self.cache.clear()
        for old in self._retired:
            old.close()
        self._root.close()

    def __enter__(self) -> "DuckDBManager":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- querying -------------------------------------------------------------

    def query(self, sql: str, params: Params = None, *, cache: bool = True, ttl: Optional[float] = None) -> pl.DataFrame:
        """Run a read query and return a Polars DataFrame, memoised by (sql, params)."""
        key = _cache_key(sql, params)
        if cache:
            hit = self.cache.get(key)
            if hit is not None:
                return hit

        result = self.cursor().execute(sql, params or [])
        df = _to_polars(result)
        if cache:
            self.cache.set(key, df, ttl)
        return df

    def scalar(self, sql: str, params: Params = None, *, cache: bool = True) -> Any:
        """The first column of the first row, or None."""
        df = self.query(sql, params, cache=cache)
        return df.item(0, 0) if df.height else None

    def execute(self, sql: str, params: Params = None) -> None:
        """Run a statement that changes data, then invalidate cached results."""
        if self.read_only:
            raise PermissionError("DuckDBManager is read-only; open with read_only=False to write")
        self.cursor().execute(sql, params or [])
        self.cache.clear()

    # -- introspection --------------------------------------------------------

    def list_tables(self) -> list[str]:
        """Table names in the main schema (never cached)."""
        df = self.query(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1",
            cache=False,
        )
        return df["table_name"].to_list() if df.height else []

    def table_exists(self, name: str) -> bool:
        """Whether a table of that name exists."""
        return name in self.list_tables()

    def health(self) -> dict[str, Any]:
        """Connection status, file, tables and cache stats, for /healthz."""
        try:
            self.cursor().execute("SELECT 1").fetchone()
            ok = True
        except duckdb.Error:
            ok = False
        return {
            "ok": ok,
            "database": self.database_path,
            "read_only": self.read_only,
            "tables": self.list_tables() if ok else [],
            "cache": self.cache.stats().__dict__,
        }


def _cache_key(sql: str, params: Params) -> str:
    return " ".join(sql.split()) + "|" + repr(tuple(params) if params else ())


def _to_polars(result: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    if _HAS_ARROW:
        return result.pl()
    columns = [col[0] for col in result.description]
    rows = result.fetchall()
    return pl.DataFrame(rows, schema=columns, orient="row") if rows else pl.DataFrame(schema=columns)


def _registrable(frame: Any) -> Any:
    """What to register on cursors for `frame`: a Polars DataFrame as an Arrow table (converted once, immutable, safe to scan
    from several threads), anything else as it is."""
    if _HAS_ARROW and isinstance(frame, pl.DataFrame):
        return frame.to_arrow()
    return frame
