"""How long people's data is kept, and what goes when an account is deleted.

Two jobs, both promised by the privacy notice (dashboard/privacy.py):

- `purge_account`: when an account is deleted (Users page, or `python -m auth.users delete`), delete what was only
  that person's: their My files (rows and file bytes), their AI assistant attachments, and their Google Drive
  connection (the refresh token is revoked at Google, then forgotten). Kept on purpose: their activity-log entries
  (kept AUDIT_RETENTION_DAYS as evidence) and the change requests they wrote or reviewed (the data's history).
- `prune_uploads`: at start-up, delete copies of uploaded spreadsheets (Add data keeps one per upload, so a request's
  source can be checked) and AI assistant chat folders older than UPLOADS_RETENTION_DAYS. My files (uploads/library/)
  is never pruned: people manage their own files.

Account ids are never reused (SQLite AUTOINCREMENT), so leftovers could never reach a new account; this is about not
keeping personal data longer than needed.
"""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
LIBRARY_DIR = "library"      # under the uploads folder: My files (never pruned here)
ASSISTANT_DIR = "assistant"  # under the uploads folder: <user id>/<chat id>/ attachments


def purge_account(user_id: int, *, library=None, uploads_dir: Optional[Path] = None, drive_tokens=None) -> dict:
    """Delete a deleted account's own files, AI attachments and Drive connection. Returns what was removed, for the log.

    `library` is a models.library.LibraryStore, `drive_tokens` an auth.google.DriveTokens (None when Google isn't set up).
    Each step is best effort: one failing (a file held open, Google unreachable) doesn't stop the others.
    """
    user_id = int(user_id)
    removed: dict = {}
    if library is not None:
        try:
            removed["my_files_items"] = library.delete_owner(user_id)
        except Exception:  # noqa: BLE001 (best effort; reported in the result and the server log)
            logger.exception("Couldn't delete My files of account %s", user_id)
            removed["my_files_items"] = "failed"
    if uploads_dir is not None:
        root = Path(uploads_dir) / ASSISTANT_DIR
        folder = root / str(user_id)
        removed["assistant_chats"] = 0
        if folder.is_dir() and folder.resolve().parent == root.resolve():
            removed["assistant_chats"] = sum(1 for p in folder.iterdir() if p.is_dir())
            shutil.rmtree(folder, ignore_errors=True)
    if drive_tokens is not None:
        from auth import google

        connected = drive_tokens.get(user_id) is not None
        try:
            google.revoke(drive_tokens, user_id)  # forgets the token here even if Google can't be reached
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't revoke the Google Drive connection of account %s", user_id)
        removed["google_drive_disconnected"] = connected
    return removed


def prune_uploads(uploads_dir: Path, days: int, now: Optional[float] = None) -> dict:
    """Delete upload copies and AI chat folders older than `days` (0 keeps everything). Returns counts, for the log.

    An upload copy goes when its file is older than `days`; a chat folder goes when nothing in it is newer than that.
    """
    root = Path(uploads_dir)
    if days <= 0 or not root.is_dir():
        return {}
    cutoff = (time.time() if now is None else now) - days * 86400
    files = 0
    for path in root.iterdir():  # Add data's copies sit at the top level; folders are My files and assistant chats
        if path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            files += 1
    chats = 0
    assistant = root / ASSISTANT_DIR
    if assistant.is_dir():
        for person in [p for p in assistant.iterdir() if p.is_dir()]:
            for chat in [c for c in person.iterdir() if c.is_dir()]:
                newest = max([f.stat().st_mtime for f in chat.rglob("*") if f.is_file()] or [chat.stat().st_mtime])
                if newest < cutoff:
                    shutil.rmtree(chat, ignore_errors=True)
                    chats += 1
            if not any(person.iterdir()):
                person.rmdir()
    return {"upload_copies": files, "assistant_chats": chats} if files or chats else {}
