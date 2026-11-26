"""How long people's data is kept, and what goes when an account is deleted.

Two jobs, both promised by the privacy notice (dashboard/privacy.py):

- `retire_account`: when an account is deleted (Users page, or `python -m auth.users delete`), its My files and AI
  attachments move to the GraveYard system account, where administrators review them and delete them when they choose;
  its Google Drive connection is revoked. Kept as they were: its activity-log entries, the change requests it wrote or
  reviewed, and the reports it published to the Report Library (separate copies, still credited to it).
- `prune_uploads`: at start-up, delete copies of uploaded spreadsheets (Add data keeps one per upload, so a request's
  source can be checked) and AI assistant chat folders older than UPLOADS_RETENTION_DAYS. The default is 0: everything
  is kept until an administrator or root deletes it. My files (uploads/library/) is never pruned.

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


def retire_account(user_id: int, username: str, *, graveyard=None, library=None, uploads_dir: Optional[Path] = None,
                   drive_tokens=None, layouts=None) -> dict:
    """What happens to a deleted account's things. Returns what was moved or ended, for the activity log.

    - My files move to the GraveYard account (`graveyard`, auth.users.UserStore.graveyard()), into a folder named after the
      account, where administrators review them and delete them for good when they choose (nothing is deleted here).
    - AI assistant attachments are kept the same way: as files in an "AI attachments" folder inside that GraveYard folder.
    - The Google Drive connection is revoked at Google and forgotten: it's a credential, not a file.
    - The account's own Dashboard layout (`layouts`, models.dashboard_layout.LayoutStore) is forgotten.

    `library` is a models.library.LibraryStore, `drive_tokens` an auth.google.DriveTokens (None when Google isn't set up).
    Each step is best effort: one failing (a file held open, Google unreachable) doesn't stop the others.
    """
    user_id = int(user_id)
    done: dict = {}
    folder = None
    if library is not None and graveyard is not None:
        try:
            folder = library.transfer_to_graveyard(user_id, graveyard, username)
            done["my_files_to_graveyard"] = bool(folder)
        except Exception:  # noqa: BLE001 (best effort; reported in the result and the server log)
            logger.exception("Couldn't move My files of account %s to the GraveYard", user_id)
            done["my_files_to_graveyard"] = "failed"
    if uploads_dir is not None:
        root = Path(uploads_dir) / ASSISTANT_DIR
        chats = root / str(user_id)
        done["assistant_files_to_graveyard"] = 0
        if chats.is_dir() and chats.resolve().parent == root.resolve():
            files = [f for f in chats.rglob("*") if f.is_file()]
            if files and library is not None and graveyard is not None:
                try:
                    if folder is None:
                        folder = library.create_folder(graveyard, f"{username} (account deleted)")
                    holder = library.create_folder(graveyard, "AI attachments", parent_id=folder.id)
                    for f in files:
                        library.save_bytes(graveyard, "sheet", f.name, f.read_bytes(), parent_id=holder.id,
                                           meta={"filename": f.name, "source": "AI assistant attachment", "chat": f.parent.name})
                    done["assistant_files_to_graveyard"] = len(files)
                    shutil.rmtree(chats, ignore_errors=True)
                except Exception:  # noqa: BLE001 (the attachments stay where they are)
                    logger.exception("Couldn't move AI attachments of account %s to the GraveYard", user_id)
                    done["assistant_files_to_graveyard"] = "failed"
            elif not files:
                shutil.rmtree(chats, ignore_errors=True)
    if layouts is not None:
        try:
            done["dashboard_layout_forgotten"] = layouts.forget(user_id)
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't forget the Dashboard layout of account %s", user_id)
    if drive_tokens is not None:
        from auth import google

        connected = drive_tokens.get(user_id) is not None
        try:
            google.revoke(drive_tokens, user_id)  # forgets the token here even if Google can't be reached
        except Exception:  # noqa: BLE001
            logger.exception("Couldn't revoke the Google Drive connection of account %s", user_id)
        done["google_drive_disconnected"] = connected
    return done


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
