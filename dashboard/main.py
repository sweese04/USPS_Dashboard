"""Backwards-compatible entry point; prefer `python app.py`."""
from __future__ import annotations

from app import app, server  # noqa: F401

if __name__ == "__main__":
    from app import main

    main()
