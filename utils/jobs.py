"""Background jobs for work that outlasts a web request (an AI scan of a spreadsheet).

A page starts a job and polls `status(job_id)` with a dcc.Interval until it's
done. Jobs run on a small thread pool in this process, which suits the local
app; a hosted site with several processes would swap this module for a shared
queue (same three functions).
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cx-job")
_jobs: dict[str, tuple[float, Future, Any]] = {}
_lock = threading.Lock()
KEEP_SECONDS = 3600


def submit(fn: Callable[..., Any], *args, owner: Any = None, **kwargs) -> str:
    """Start `fn` in the background; only `owner` (when given) can read its result."""
    job_id = uuid.uuid4().hex
    with _lock:
        _prune()
        _jobs[job_id] = (time.monotonic(), _pool.submit(fn, *args, **kwargs), owner)
    return job_id


def status(job_id: str, owner: Any = None) -> dict:
    """{"state": "running" | "done" | "failed" | "unknown", "result": ..., "error": str}"""
    with _lock:
        item = _jobs.get(job_id or "")
    if item is None or item[2] != owner:  # someone else's job looks like no job at all
        return {"state": "unknown"}
    started, future, _ = item
    if not future.done():
        return {"state": "running", "seconds": int(time.monotonic() - started)}
    error = future.exception()
    if error is not None:
        return {"state": "failed", "error": str(error)}
    return {"state": "done", "result": future.result()}


def _prune() -> None:
    cutoff = time.monotonic() - KEEP_SECONDS
    for job_id in [j for j, (started, f, _) in _jobs.items() if f.done() and started < cutoff]:
        del _jobs[job_id]
