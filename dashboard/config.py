"""Settings, read once from the environment (and a .env file next to app.py) at import time.

Every knob the app has is a field on `Settings`; `.env.example` documents them for operators.
Tests build their own copy with `dataclasses.replace(Settings(), ...)` (see tests/support.py)
rather than changing the environment.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # settings (including AI_PROVIDER, AI_MODEL, ...) can live in a .env file next to app.py
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "analytics.duckdb"
USERS_DB_PATH = DATA_DIR / "users.db"
AUDIT_DB_PATH = DATA_DIR / "audit.db"


def _env_bool(name: str, default: str = "false") -> bool:
    """An environment flag: 1 / true / yes / on (any case) is True."""
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """An integer environment variable, or `default` when it's unset or empty."""
    value = os.getenv(name)
    return int(value) if value else default


@dataclass(frozen=True)
class Settings:
    """Every setting, with its environment variable and default. Frozen: build a new one with `replace` to change it."""
    app_name: str = "ChallengeX Analytics"
    host: str = field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _env_int("PORT", 8050))
    debug: bool = field(default_factory=lambda: _env_bool("DEBUG"))

    # Data source
    database_path: str = field(default_factory=lambda: os.getenv("DUCKDB_PATH", str(DB_PATH)))
    use_mock_db: bool = field(default_factory=lambda: _env_bool("USE_MOCK_DB"))

    # DuckDB tuning
    duckdb_read_only: bool = field(default_factory=lambda: _env_bool("DUCKDB_READ_ONLY", "true"))
    duckdb_threads: int = field(default_factory=lambda: _env_int("DUCKDB_THREADS", 0))
    duckdb_memory_limit: str = field(default_factory=lambda: os.getenv("DUCKDB_MEMORY_LIMIT", ""))

    # Query result cache
    # A day: the file is read-only while the app runs, and "Refresh data" clears the cache.
    cache_ttl_seconds: int = field(default_factory=lambda: _env_int("CACHE_TTL_SECONDS", 86400))
    cache_max_entries: int = field(default_factory=lambda: _env_int("CACHE_MAX_ENTRIES", 256))

    # Version history and change requests (utils/versions.py, models/requests.py).
    # Empty means data/versions, data/workspace.db and data/uploads, or a throwaway folder in mock mode.
    versions_dir: str = field(default_factory=lambda: os.getenv("VERSIONS_DIR", ""))
    # How many published versions stay on disk; 0 keeps every one.
    versions_keep: int = field(default_factory=lambda: _env_int("DATA_VERSIONS_KEEP", 0))
    workspace_db_path: str = field(default_factory=lambda: os.getenv("WORKSPACE_DB_PATH", ""))
    uploads_dir: str = field(default_factory=lambda: os.getenv("UPLOADS_DIR", ""))

    # Accounts and sign-in (auth/users.py, dashboard/auth.py)
    users_db_path: str = field(default_factory=lambda: os.getenv("USERS_DB_PATH", str(USERS_DB_PATH)))
    # Signs the session cookie; with none set, one is generated once and kept in data/.secret_key.
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    session_hours: int = field(default_factory=lambda: _env_int("SESSION_HOURS", 12))
    # Set true when the app is served over HTTPS, so the session cookie is never sent in the clear.
    secure_cookies: bool = field(default_factory=lambda: _env_bool("SESSION_COOKIE_SECURE"))
    # Minutes without a click before a sign-in ends (background polling doesn't count); 0 turns it off.
    session_idle_minutes: int = field(default_factory=lambda: _env_int("SESSION_IDLE_MINUTES", 60))

    # Activity log (auth/audit.py): sign-ins, page visits and actions, for administrators.
    audit_db_path: str = field(default_factory=lambda: os.getenv("AUDIT_DB_PATH", str(AUDIT_DB_PATH)))
    # Days of activity to keep; 0 keeps everything.
    audit_retention_days: int = field(default_factory=lambda: _env_int("AUDIT_RETENTION_DAYS", 365))

    # Hardening (dashboard/security.py)
    # Largest request the server accepts, in MB (uploads arrive base64-encoded, a third bigger than the file).
    max_request_mb: int = field(default_factory=lambda: _env_int("MAX_REQUEST_MB", 32))
    # Set true only behind a reverse proxy you run: then X-Forwarded-For gives the client's address
    # (for the activity log and sign-in limits), and /setup is refused, since every request looks local.
    behind_proxy: bool = field(default_factory=lambda: _env_bool("BEHIND_PROXY"))

    @property
    def data_mode(self) -> str:
        """"mock" or "live", for the top-bar badge and the logs."""
        return "mock" if self.use_mock_db else "live"


settings = Settings()
