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
    # Not used: create_app always opens the served version read-only (data changes are change requests, published to a copy).
    # Kept so an older .env that sets DUCKDB_READ_ONLY still loads.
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
    # My files (models/library.py): storage per user, in MB; 0 means no limit. Files live under <uploads>/library/.
    library_quota_mb: int = field(default_factory=lambda: _env_int("LIBRARY_QUOTA_MB", 500))

    # Accounts and sign-in (auth/users.py, dashboard/auth.py)
    users_db_path: str = field(default_factory=lambda: os.getenv("USERS_DB_PATH", str(USERS_DB_PATH)))
    # Signs the session cookie; with none set, one is generated once and kept in data/.secret_key.
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    session_hours: int = field(default_factory=lambda: _env_int("SESSION_HOURS", 12))
    # Set true when the app is served over HTTPS, so the session cookie is never sent in the clear.
    secure_cookies: bool = field(default_factory=lambda: _env_bool("SESSION_COOKIE_SECURE"))
    # Minutes without a click before a sign-in ends (background polling doesn't count); 0 turns it off.
    session_idle_minutes: int = field(default_factory=lambda: _env_int("SESSION_IDLE_MINUTES", 60))
    # false (default): the sign-in cookie ends when the browser closes, so a shared computer doesn't stay signed in.
    # true: the cookie is kept for SESSION_HOURS across browser restarts. The server ends the session after SESSION_HOURS either way.
    session_remember: bool = field(default_factory=lambda: _env_bool("SESSION_REMEMBER"))

    # Google sign-in and Drive (auth/google.py, dashboard/google_auth.py; set-up steps in docs/GOOGLE_SETUP.md).
    # Nothing Google is switched on until both the client id and secret are set.
    # AUTH_MODE: "password" (default), "both" (password or Google), or "google" (Google only; no password form).
    auth_mode: str = field(default_factory=lambda: os.getenv("AUTH_MODE", "password").strip().lower())
    google_client_id: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", "").strip())
    google_client_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", "").strip())
    # The dashboard's public address (https://dashboard.example.org); the callback is <this>/auth/google/callback.
    # Empty: taken from each request, which only suits localhost (register http://localhost:8050/auth/google/callback).
    google_redirect_base: str = field(default_factory=lambda: os.getenv("GOOGLE_REDIRECT_BASE", "").strip().rstrip("/"))
    # Google Workspace domains allowed to sign in (comma separated, e.g. "usps.gov"); empty: any verified Google account
    # that matches an account's email.
    google_allowed_domains: tuple = field(default_factory=lambda: tuple(
        d.strip().lower() for d in os.getenv("GOOGLE_ALLOWED_DOMAINS", "").split(",") if d.strip()))
    # Role for accounts made automatically on a first Google sign-in (viewer, analyst or reviewer); empty: only
    # people an administrator added (by email) can sign in. Never an admin role.
    google_signup_role: str = field(default_factory=lambda: os.getenv("GOOGLE_SIGNUP_ROLE", "").strip().lower())

    # Activity log (auth/audit.py): sign-ins, page visits and actions, for administrators.
    audit_db_path: str = field(default_factory=lambda: os.getenv("AUDIT_DB_PATH", str(AUDIT_DB_PATH)))
    # Days of activity to keep; 0 keeps everything.
    audit_retention_days: int = field(default_factory=lambda: _env_int("AUDIT_RETENTION_DAYS", 365))
    # The activity log's out-of-band text copy: appended to (never overwritten on restart), rotated daily, kept for
    # AUDIT_RETENTION_DAYS days. Empty turns the copy off.
    audit_text_log: str = field(default_factory=lambda: os.getenv("AUDIT_TEXT_LOG", str(ROOT_DIR / "logs" / "audit.log")))

    # Privacy (dashboard/privacy.py): who people should contact about their data, shown on the privacy notice at /privacy;
    # empty says "an administrator of this dashboard".
    privacy_contact: str = field(default_factory=lambda: os.getenv("PRIVACY_CONTACT", "").strip())
    # Replaces the short monitoring notice on the sign-in page, e.g. with your organization's official system-use banner.
    signin_notice: str = field(default_factory=lambda: os.getenv("SIGNIN_NOTICE", "").strip())
    # Folder holding the Household Diary Study report PDFs the data was extracted from (models/sources.py). People open and
    # download them from /source-pdf/<report> (sign-in needed); a report's file is found only by the name recorded when it was
    # extracted. Empty or missing: the dashboard still runs, and says the PDFs aren't on this server.
    source_pdf_dir: str = field(default_factory=lambda: os.getenv("SOURCE_PDF_DIR", str(ROOT_DIR / "pdf")))
    # Days to keep copies of uploaded spreadsheets and AI assistant attachments (pruned at start-up). 0 (the default) keeps
    # everything until an administrator or root deletes it. My files are never pruned: people manage those themselves.
    uploads_retention_days: int = field(default_factory=lambda: _env_int("UPLOADS_RETENTION_DAYS", 0))
    # Scan every series for the Insights tab (models/insights.py) at start-up when the live version hasn't been scanned yet.
    insights_on_start: bool = field(default_factory=lambda: _env_bool("INSIGHTS_ON_START", "true"))

    # Hardening (dashboard/security.py)
    # Largest request the server accepts, in MB (uploads arrive base64-encoded, a third bigger than the file).
    # 48: room for a whole annual report PDF (the largest so far is 23.5 MB; uploads arrive base64-encoded, a third bigger).
    max_request_mb: int = field(default_factory=lambda: _env_int("MAX_REQUEST_MB", 48))
    # Set true only behind a reverse proxy you run: then X-Forwarded-For gives the client's address
    # (for the activity log and sign-in limits), and /setup is refused, since every request looks local.
    behind_proxy: bool = field(default_factory=lambda: _env_bool("BEHIND_PROXY"))

    @property
    def google_configured(self) -> bool:
        """Whether Google credentials are set (Drive saving works in every AUTH_MODE once they are)."""
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_login(self) -> bool:
        """Whether the sign-in page offers Google."""
        return self.google_configured and self.auth_mode in ("both", "google")

    @property
    def password_login(self) -> bool:
        """Whether username + password sign-in is allowed (off only in AUTH_MODE=google with Google configured)."""
        return not (self.google_login and self.auth_mode == "google")

    @property
    def session_cookie_name(self) -> str:
        """The sign-in cookie's name: `__Host-` prefixed over HTTPS, which tells the browser to accept it only when it's
        Secure, for this exact host (no Domain) and the whole site (Path=/), so a sibling subdomain can't plant or read it."""
        return "__Host-cx_session" if self.secure_cookies else "cx_session"

    @property
    def data_mode(self) -> str:
        """"mock" or "live", for the top-bar badge and the logs."""
        return "mock" if self.use_mock_db else "live"


settings = Settings()
