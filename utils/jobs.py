"""Background jobs for work that outlasts a web request (an AI scan of a spreadsheet).

A page starts a job and polls `status(job_id)` with a dcc.Interval until it's
done. Jobs run on a small thread pool in this process, which suits the local
app; a hosted site with several processes would swap this module for a shared
queue (same three functions).

The pool is shared by everyone (AI write-ups and scans, report extractions, template checks), so one person can have at most
JOBS_PER_PERSON jobs waiting or running at once (default 3); `submit` raises `Busy` beyond that, and the page says to wait.

A failed job's `error` is safe to show: the message of an error written for people (any ValueError, or one of the app's own
RuntimeErrors such as AIError or PdfError), otherwise a plain sentence, with the traceback in the server log (CWE-209: an
OSError or a database error can name paths and hosts).
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

logger = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cx-job")
_jobs: dict[str, tuple[float, Future, Any]] = {}
_lock = threading.Lock()
KEEP_SECONDS = 3600
MAX_PER_OWNER = int(os.getenv("JOBS_PER_PERSON") or 3)  # 0: no limit
UNEXPECTED = "something went wrong on the server (the details are in its log for an administrator)"


class Busy(RuntimeError):
    """The owner already has MAX_PER_OWNER jobs waiting or running; the message is meant for them."""


def submit(fn: Callable[..., Any], *args, owner: Any = None, **kwargs) -> str:
    """Start `fn` in the background; only `owner` (when given) can read its result. Raises Busy when `owner` already has
    MAX_PER_OWNER jobs waiting or running (without this, one person could queue enough to hold up everyone's AI)."""
    job_id = uuid.uuid4().hex
    with _lock:
        _prune()
        if owner is not None and MAX_PER_OWNER > 0 and sum(1 for _s, f, o in _jobs.values() if o == owner and not f.done()) >= MAX_PER_OWNER:
            raise Busy(f"You already have {MAX_PER_OWNER} tasks running in the background (AI scans, report checks or extractions). "
                       "Wait for one to finish, then try again.")
        future = _pool.submit(fn, *args, **kwargs)
        future.add_done_callback(lambda f, name=getattr(fn, "__name__", "job"): _log_failure(name, f))
        _jobs[job_id] = (time.monotonic(), future, owner)
    return job_id


def shown(error: BaseException) -> str:
    """What people may be told about a failure: its message when it was written for them (a ValueError, or an app-defined
    RuntimeError such as AIError), else UNEXPECTED."""
    if isinstance(error, ValueError) or (isinstance(error, RuntimeError) and type(error).__module__ != "builtins"):
        return str(error)
    return UNEXPECTED


def _log_failure(name: str, future: Future) -> None:
    """Log a job that failed: with its traceback when it's a bug (anything `shown` hides), briefly otherwise."""
    if future.cancelled() or future.exception() is None:
        return
    error = future.exception()
    if shown(error) == UNEXPECTED:
        logger.error("Background job %s failed", name, exc_info=(type(error), error, error.__traceback__))
    else:
        logger.info("Background job %s stopped: %s", name, error)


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
        return {"state": "failed", "error": shown(error)}
    return {"state": "done", "result": future.result()}


def _prune() -> None:
    cutoff = time.monotonic() - KEEP_SECONDS
    for job_id in [j for j, (started, f, _) in _jobs.items() if f.done() and started < cutoff]:
        del _jobs[job_id]
