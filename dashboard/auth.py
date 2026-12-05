"""Sign-in: the login and first-run pages, the session cookie, and the role checks.

Every request loads the signed-in user (`current_user()`) before Dash sees it.
Without one, page requests redirect to /login and Dash's own requests (layout,
callbacks) answer 401, which assets/auth.js turns into a trip to the login page.

Permissions are enforced on the server, not just by hiding links: a page's layout
and every callback it registers check the page's PERMISSION (see dashboard/pages),
so a viewer can't fetch an analyst page's data by calling its callbacks directly.

With no accounts yet, /login sends the first visitor to /setup to create the
root account; that page only answers requests from this machine.

Sessions are kept on the server (the `sessions` table in the users database):
the cookie holds a random token, signing out ends it for good, it ends after
SESSION_IDLE_MINUTES without a click, and administrators can end any session
from the Activity log. Every sign-in, page visit, control used and refusal is
written to the activity log (auth/audit.py).
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote, urlsplit

from dash import Dash, html
from dash.exceptions import PreventUpdate
from flask import Response, current_app, g, has_request_context, redirect, render_template_string, request, session

from auth.audit import AuditLog, Origin, request_origin
from auth.users import MIN_PASSWORD, PERMISSION_LABELS, Session, User, UserError, UserStore
from dashboard.components import FONT_CSS, brand_logo_src, page_header
from dashboard.config import Settings

logger = logging.getLogger(__name__)

# The Google routes are public because the sign-in starts (and Google returns) before anyone is signed in.
LOCKED_MESSAGE = ("This account has been locked for your protection: the AI assistant read text that tried to give it instructions "
                  "(a prompt injection), so the account was signed out and locked. An administrator has been shown exactly what "
                  "happened and can unlock it. Please contact an administrator.")
HOME = "/dashboard"  # where sign-in lands and where "/" goes: the Dashboard, which every role can open
PUBLIC_PATHS = {"/login", "/logout", "/setup", "/privacy", "/healthz", "/_favicon.ico", "/auth/google/login", "/auth/google/callback"}
PUBLIC_PREFIXES = ("/assets/",)  # the login page's stylesheets; nothing private is kept there
LOCAL_ADDRESSES = {"127.0.0.1", "::1", "localhost"}
CLEAR_SITE_DATA = '"cache", "storage"'  # sent by /logout
SIGNIN_NOTICE = ("Use of this dashboard is monitored. Sign-ins, the pages you open and the actions you take are recorded with "
                 "your network address and browser, so administrators can keep it secure. Requests you send to the AI assistant "
                 "are recorded too.")
PROXY_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded", "X-Forwarded-Host")
# Callbacks within this many seconds of a page opening are the page filling itself in, not the person.
LOAD_SECONDS = 2.5
_page_opened: dict = {}  # session reference -> when its last page opened
# Controls a person uses; changes to other props come from callbacks and aren't logged as actions.
USER_PROPS = {"n_clicks", "submit_n_clicks", "value", "contents", "active_cell", "selected_rows", "clickData", "n_submit",
              "start_date", "end_date", "date"}


# --- who is signed in --------------------------------------------------------------


def current_user() -> Optional[User]:
    """The signed-in `User` for this request (set by `require_login`), or None outside a request."""
    return g.get("user") if has_request_context() else None


def user_store() -> UserStore:
    """The app's `UserStore`."""
    return current_app.extensions["cx_users"]


def audit_log() -> AuditLog:
    """The app's `AuditLog`."""
    return current_app.extensions["cx_audit"]


def audit(action: str, *, category: str, target="", detail: dict | None = None, outcome: str = "ok", user=None, username=None,
          origin: Origin | None = None) -> None:
    """Write one event to the activity log, as the signed-in user unless told otherwise."""
    if has_request_context() and "cx_audit" in current_app.extensions:
        audit_log().record(action, category=category, target=target, detail=detail, outcome=outcome, user=user, username=username, origin=origin)


def current_origin() -> Origin:
    """Address, browser and session of this request, to hand to background work for the activity log."""
    return request_origin()


def can(permission: str) -> bool:
    """Whether the signed-in user has `permission` (see PERMISSIONS in auth/users.py). False when signed out."""
    user = current_user()
    return bool(user and user.can(permission))


def access_denied(permission: str) -> html.Div:
    """The "No access" page body, naming what the page needs and what the account is."""
    user = current_user()
    yours = (f"Your account is {'an' if user.role_label[0] in 'AEIOU' else 'a'} {user.role_label} account." if user
             else "You're not signed in.")
    needs = PERMISSION_LABELS.get(permission, permission)
    return html.Div(
        page_header("No access", f"This page is available to {needs}. {yours}",
                    intro="Each account has a role that decides which pages it can open, so that people only see the tools they need. "
                          "If you need this page for your work, ask an administrator to change your role. In the meantime, the pages "
                          "you can open are listed in the sidebar.", eyebrow="Account"),
        className="stack",
    )


def guard_layout(layout: Callable, permission: str) -> Callable:
    """A page layout that renders only for users with `permission`."""

    @functools.wraps(layout)
    def guarded(**kwargs):
        """Render the page if the user may open it (logging the visit), else the No access page (logging the refusal)."""
        path = request.get_json(silent=True) if has_request_context() and request.is_json else None
        where = _page_path(path) or layout.__module__.rsplit(".", 1)[-1]
        if not can(permission):
            audit("open page", category="security", target=where, outcome="denied", detail={"needs": permission})
            return access_denied(permission)
        audit("open page", category="page", target=where, detail={k: v for k, v in kwargs.items() if isinstance(v, (str, int))} or None)
        if has_request_context():
            if len(_page_opened) > 5000:
                _page_opened.clear()
            _page_opened[g.get("session_ref")] = time.monotonic()
        return layout(**kwargs)

    return guarded


CALLBACK_PERMISSIONS = "cx_callback_permissions"  # app.server.extensions key: callback output id -> the permission it needs


class PermissionGatedApp:
    """Stands in for the Dash app while a page registers its callbacks: each server callback
    refuses (no update) unless the caller has `permission`.

    It also notes which callbacks belong to the page (by their output id), so `/_dash-dependencies` (the callback
    map Dash sends every browser) leaves out pages the account can't open. Clientside callbacks run in the browser,
    so they need no server check, but they're noted the same way so their component ids stay hidden too."""

    def __init__(self, app: Dash, permission: str):
        self._app, self._permission = app, permission

    def _note_new(self, before: int) -> None:
        """Record the permission of every callback Dash registered since its list had `before` entries."""
        owned = self._app.server.extensions.setdefault(CALLBACK_PERMISSIONS, {})
        for spec in self._app._callback_list[before:]:
            owned[spec["output"]] = self._permission

    def callback(self, *args, **kwargs):
        """Like `Dash.callback`, but the registered function refuses (PreventUpdate) without the page's permission."""
        before = len(self._app._callback_list)
        register = self._app.callback(*args, **kwargs)
        permission = self._permission

        def decorator(func):
            """Wrap `func` in the permission check and register it with Dash."""
            @functools.wraps(func)
            def gated(*a, **kw):
                """The permission check run before every call of the page's callback."""
                if not can(permission):
                    audit("run callback", category="security", target=func.__name__, outcome="denied", detail={"needs": permission})
                    raise PreventUpdate
                return func(*a, **kw)

            registered = register(gated)
            self._note_new(before)
            return registered

        return decorator

    def clientside_callback(self, *args, **kwargs):
        """Like `Dash.clientside_callback`, noting the page's permission so the callback map hides it from other roles."""
        before = len(self._app._callback_list)
        result = self._app.clientside_callback(*args, **kwargs)
        self._note_new(before)
        return result

    def __getattr__(self, name):
        return getattr(self._app, name)


# --- wiring ------------------------------------------------------------------------


def app_secret(cfg: Settings) -> str:
    """SECRET_KEY, or the key generated on first run and kept next to the users database."""
    return cfg.secret_key or _stored_secret(Path(cfg.users_db_path).parent / ".secret_key")


def init_app(app: Dash, cfg: Settings, store: UserStore, audit_store: AuditLog) -> None:
    """Install sign-in on `app`: stores, cookie settings, the per-request user check and the /login, /setup, /logout routes."""
    server = app.server
    server.extensions["cx_users"] = store
    server.extensions["cx_audit"] = audit_store
    server.extensions["cx_settings"] = cfg
    server.secret_key = app_secret(cfg)
    server.config.update(
        SESSION_COOKIE_NAME=cfg.session_cookie_name,  # "__Host-cx_session" over HTTPS
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg.secure_cookies,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=cfg.session_hours),
    )
    # Brute force (MITRE ATT&CK T1110): one name from one place, one name from anywhere (distributed guessing),
    # and one place trying many names (password spraying).
    # Counted in the users database, so every server process sharing it counts together (and a restart starts afresh).
    failures = _Failures(cfg.users_db_path, server.secret_key)
    per_pair, per_name, per_client = _Throttle(failures, "pair", 5, 300.0), _Throttle(failures, "name", 20, 900.0), _Throttle(failures, "client", 30, 900.0)
    ui_seen = _Recent(1.5)

    @server.before_request
    def require_login():
        """Load the signed-in user into `g.user` for every request; turn away private requests without one."""
        if request.path.startswith(PUBLIC_PREFIXES):
            # Stylesheets, images and scripts under /assets/ are public: skip the session lookup
            # (two SQLite reads) that would otherwise run for each of the ~30 files a page load fetches.
            g.user = None
            return None
        triggers = dash_triggers()
        g.user = _session_user(store, cfg, background=triggers is not None and _background(triggers))
        path = request.path
        if g.user and triggers:
            _audit_controls(triggers, ui_seen)
        if g.user and path == "/":  # the old Welcome lobby's address: the Dashboard is the home page now
            return redirect(HOME)
        if g.user or path in PUBLIC_PATHS:
            return None
        if path.startswith("/_"):  # Dash's layout, callback and script requests: answer, don't redirect
            return Response("Signed out", status=401, mimetype="text/plain")
        return redirect(f"/login?next={quote(request.full_path.rstrip('?'))}")

    @server.after_request
    def hide_unreachable_callbacks(resp: Response) -> Response:
        """Trim Dash's callback map (`/_dash-dependencies`) to the pages this account can open.

        Without this, every signed-in account receives the component ids and callbacks of every page, administrator
        pages included: no data, but a map of the app. Dropping callbacks of pages the account can't open changes
        nothing it can use, since those pages render "No access" for it (and their callbacks refuse it anyway).
        """
        if request.path != "/_dash-dependencies" or resp.status_code != 200 or resp.direct_passthrough:
            return resp
        owned = server.extensions.get(CALLBACK_PERMISSIONS) or {}
        try:
            specs = json.loads(resp.get_data())
        except ValueError:
            return resp
        if isinstance(specs, list):
            allowed = {perm: can(perm) for perm in set(owned.values())}
            kept = [s for s in specs if not isinstance(s, dict) or allowed.get(owned.get(s.get("output")), True)]
            resp.set_data(json.dumps(kept))
        return resp

    @server.route("/login", methods=["GET", "POST"])
    def login():
        """Sign-in form. Throttled three ways (name+address, name, address) against guessing and spraying."""
        if store.count() == 0:
            return redirect("/setup")
        target = _safe_next(request.values.get("next"))
        if g.user:
            return redirect(target)
        error, notice, username = session.pop("google_error", None), None, ""  # set by dashboard/google_auth.py
        if request.args.get("signed_out"):
            notice = "You're signed out."
        if request.method == "POST" and not cfg.password_login:  # AUTH_MODE=google: the form isn't offered, so refuse a crafted one
            error = "Sign in with Google."
            audit("sign in", category="security", outcome="denied", username=request.form.get("username", "")[:64] or "anonymous",
                  detail={"reason": "password sign-in is turned off (AUTH_MODE=google)"})
        elif request.method == "POST":
            username = request.form.get("username", "").strip()[:64]
            name, client = username.lower(), request.remote_addr
            if not _csrf_ok():
                error = "The form expired because it was open for too long. Please try again."
                audit("sign in", category="auth", username=username or "anonymous", outcome="failed", detail={"reason": "form expired"})
            elif per_pair.locked((client, name)) or per_name.locked(name) or per_client.locked(client):
                error = "Too many failed attempts. For your account's safety, please wait a few minutes before trying again."
                audit("sign in", category="security", username=username or "anonymous", outcome="denied", detail={"reason": "locked out"})
            else:
                user = store.authenticate(username, request.form.get("password", ""))
                if user:
                    per_pair.clear((client, name))
                    _start_session(store, cfg, user)
                    audit("sign in", category="auth", user=user)
                    logger.info("Sign-in: %s (%s)", user.username, user.role)
                    return redirect(target)
                for throttle, key in ((per_pair, (client, name)), (per_name, name), (per_client, client)):
                    throttle.fail(key)
                known = store.find(username)
                # Say an account is locked only to someone who knows its password, so guessing can't find locked accounts.
                locked = bool(known and known.locked and store.verify(known.id, request.form.get("password", "")))
                reason = ("account locked by the AI safeguard" if locked else "account disabled" if known and not known.active
                          else "wrong password" if known else "unknown username")
                audit("sign in", category="auth", username=username or "anonymous", outcome="failed", detail={"reason": reason},
                      user=known)
                logger.warning("Failed sign-in for %r from %s", username, request.remote_addr)
                error = (LOCKED_MESSAGE if locked else
                         "That username and password don't match an enabled account. Check for typing mistakes and that Caps Lock is off.")
        return _render("login", cfg, error=error, notice=notice, username=username, next=target), 401 if error else 200

    @server.route("/setup", methods=["GET", "POST"])
    def setup():
        """First run: create the root account. Only answers requests from this machine, never via a proxy."""
        if store.count() > 0:
            return redirect("/login")
        # Behind a proxy every request arrives from the proxy's (often local) address, so "local" proves nothing.
        local = request.remote_addr in LOCAL_ADDRESSES and not cfg.behind_proxy and not any(h in request.headers for h in PROXY_HEADERS)
        if request.method == "POST" and not local:
            audit("create root account", category="security", outcome="denied", detail={"reason": "not from this machine"})
        error, username, display_name, email = None, "", "", ""
        if request.method == "POST" and local:
            username = request.form.get("username", "").strip()
            display_name = request.form.get("display_name", "").strip()
            email = request.form.get("email", "").strip()
            password = request.form.get("password", "")
            if not _csrf_ok():
                error = "The form expired because it was open for too long. Please try again."
            elif cfg.password_login and password != request.form.get("confirm", ""):
                error = "The two passwords don't match. Please type the same password in both boxes."
            else:
                try:
                    # AUTH_MODE=google: root signs in with the Google account given here, so it gets no password.
                    user = store.create(username, password if cfg.password_login else None, "root", display_name, email=email or None)
                except UserError as exc:
                    error = str(exc)
                else:
                    audit("create root account", category="admin", user=user, target=user.username, detail={"google_email": user.email})
                    logger.info("Root account created: %s", user.username)
                    if not cfg.password_login:
                        return redirect("/auth/google/login")
                    _start_session(store, cfg, user)
                    return redirect(HOME)
        return _render("setup", cfg, error=error, local=local, username=username, display_name=display_name, email=email), 200 if local else 403

    @server.route("/logout")
    def logout():
        """End this browser's session on the server and clear its cookie."""
        if g.get("session_ref"):
            store.end_session(g.session_ref, "signed out")
            audit("sign out", category="auth")
        session.clear()
        resp = redirect("/login?signed_out=1")
        # Tell the browser to drop this site's cached pages and stored page state (the AI chat in session storage, ...),
        # so the next person at this computer can't read them. Browsers honour it over HTTPS and on localhost; elsewhere
        # the sign-in page's assets/signin.js clears session storage instead.
        resp.headers["Clear-Site-Data"] = CLEAR_SITE_DATA
        return resp


def _session_user(store: UserStore, cfg: Settings, background: bool = False) -> Optional[User]:
    user_id, token = session.get("uid"), session.get("sid", "")
    if not user_id:
        return None
    live = store.check_session(token, cfg.session_idle_minutes, touch=not background)
    user = store.get(user_id) if live and live.user_id == user_id else None
    # A password reset, disabling or locking the account changes its session key, which ends every session it had.
    if user is None or not user.active or user.locked or not hmac.compare_digest(user.session_key, session.get("key", "")):
        if user_id and live is None and token:
            audit("session ended", category="auth", username=session.get("name", "unknown"), detail={"reason": "ended, expired or idle"})
        session.clear()
        return None
    g.session_ref = live.ref
    return user


def _start_session(store: UserStore, cfg: Settings, user: User) -> Session:
    token, live = store.start_session(user, cfg.session_hours, request.remote_addr or "", (request.user_agent.string or "")[:200])
    session.clear()  # a fresh cookie, so a session id planted before sign-in is worthless
    # SESSION_REMEMBER=false (default): no expiry on the cookie, so it ends when the browser closes. The server-side
    # session still ends after SESSION_HOURS (or SESSION_IDLE_MINUTES idle) either way.
    session.permanent = cfg.session_remember
    session["uid"] = user.id
    session["key"] = user.session_key
    session["sid"] = token
    session["name"] = user.username
    g.session_ref = live.ref
    return live


def dash_triggers() -> Optional[list[str]]:
    """For a Dash callback request, the props that changed (["id.prop", ...]); None for any other request."""
    if request.method != "POST" or request.path != "/_dash-update-component":
        return None
    body = request.get_json(silent=True)
    return [str(p) for p in body.get("changedPropIds") or []] if isinstance(body, dict) else []


def _background(triggers: list[str]) -> bool:
    """A timer's poll or the page loading, not the person doing something (doesn't keep an idle session alive)."""
    return not triggers or all(t.endswith(".n_intervals") for t in triggers)


def _audit_controls(triggers: list[str], seen: "_Recent") -> None:
    """Log each control a person uses: which one, never what was typed into it."""
    used = sorted({t for t in triggers if t.rsplit(".", 1)[-1] in USER_PROPS})
    # Right after a page opens its callbacks fill in its own controls; that's the page loading, not the person.
    loading = time.monotonic() - _page_opened.get(g.get("session_ref"), -LOAD_SECONDS) < LOAD_SECONDS
    if not used or loading or not seen.first((g.get("session_ref"), tuple(used))):  # one click often runs several callbacks
        return
    body = request.get_json(silent=True) or {}
    audit("use control", category="ui", target=", ".join(_readable(t) for t in used), detail={"output": str(body.get("output", ""))[:300]})


def _readable(prop: str) -> str:
    component, _, name = prop.rpartition(".")
    if component.startswith("{"):
        try:
            component = " ".join(str(v) for v in json.loads(component).values())
        except ValueError:
            pass
    return f"{component} ({name})"


def _page_path(body) -> str:
    for item in (body or {}).get("inputs", []) if isinstance(body, dict) else []:
        if isinstance(item, dict) and item.get("property") == "pathname":
            return str(item.get("value") or "")
    return ""


def refresh_session(user: User) -> None:
    """Keep the current browser signed in after its own password change (which ends every session, this one too)."""
    _start_session(user_store(), current_app.extensions["cx_settings"], user)


def _csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def _csrf_ok() -> bool:
    sent, expected = request.form.get("csrf", ""), session.get("csrf", "")
    return bool(expected) and hmac.compare_digest(sent, expected)


def _safe_next(target: Optional[str]) -> str:
    """Only same-site paths, so the login page can't be used to bounce people elsewhere. Anything else (or "/") lands on HOME."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return HOME
    parts = urlsplit(target)
    return HOME if parts.scheme or parts.netloc or parts.path in ("", "/") or parts.path.startswith(("/login", "/logout", "/setup")) else target


def _stored_secret(path: Path) -> str:
    """The key in `path`, creating it (owner-readable only) on first run.

    The file is created with O_EXCL and mode 0600 in one step, so there's no moment when another
    local user could read it, and two processes starting at once agree on a single key.
    """
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:  # another process won the race; use its key
        return path.read_text().strip()
    with os.fdopen(fd, "w") as fh:
        fh.write(key)
    return key


class _Failures:
    """Failed sign-ins, kept in the users database (table `sign_in_failures`) so that every server process using it counts
    them together. A key is stored only as an HMAC under the app's secret, never as the typed name or the address, and
    rows go once they're older than the longest window. Emptied when the app starts (as in-memory counters were)."""

    KEEP_SECONDS = 900.0  # the longest throttle window

    def __init__(self, path: str | Path, secret: str):
        self.path, self._secret = Path(path), (secret or "").encode()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS sign_in_failures (scope TEXT NOT NULL, key TEXT NOT NULL, at REAL NOT NULL)")
            con.execute("CREATE INDEX IF NOT EXISTS sign_in_failures_key ON sign_in_failures (scope, key, at)")
            con.execute("DELETE FROM sign_in_failures")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def key(self, key) -> str:
        """`key` (a name, an address, or both) as the stored HMAC."""
        text = "\x1f".join(map(str, key)) if isinstance(key, tuple) else str(key)
        return hmac.new(self._secret, text.encode(), hashlib.sha256).hexdigest()

    def count(self, scope: str, key, since: float) -> int:
        """Failures for `key` in `scope` after `since` (a time.time())."""
        with closing(self._connect()) as con:
            return con.execute("SELECT COUNT(*) FROM sign_in_failures WHERE scope = ? AND key = ? AND at > ?",
                               (scope, self.key(key), since)).fetchone()[0]

    def add(self, scope: str, key) -> None:
        """Record one failure now (and drop every row past KEEP_SECONDS)."""
        now = time.time()
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM sign_in_failures WHERE at <= ?", (now - self.KEEP_SECONDS,))
            con.execute("INSERT INTO sign_in_failures (scope, key, at) VALUES (?, ?, ?)", (scope, self.key(key), now))

    def clear(self, scope: str, key) -> None:
        """Forget `key`'s failures in `scope`."""
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM sign_in_failures WHERE scope = ? AND key = ?", (scope, self.key(key)))


class _Throttle:
    """Locks a key (a client, a username, or both) out for a while after `limit` failures within `window` seconds. The
    failures are counted in `_Failures`, shared by every process; rows expire, so a spray of random names can't grow it."""

    def __init__(self, failures: _Failures, scope: str, limit: int = 5, window: float = 300.0):
        self.failures, self.scope, self.limit, self.window = failures, scope, limit, window

    def locked(self, key) -> bool:
        """Whether `key` has reached the failure limit within the window."""
        return self.failures.count(self.scope, key, time.time() - self.window) >= self.limit

    def fail(self, key) -> None:
        """Count one failure for `key`."""
        self.failures.add(self.scope, key)

    def clear(self, key) -> None:
        """Forget `key`'s failures (after a successful sign-in)."""
        self.failures.clear(self.scope, key)


class _Recent:
    """Remembers keys for a few seconds: `first(key)` is True only the first time within the window."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._seen: dict = {}
        self._lock = threading.Lock()

    def first(self, key) -> bool:
        """True the first time `key` is seen within the window (one click often fires several callbacks)."""
        now = time.monotonic()
        with self._lock:
            if len(self._seen) > 5000:
                self._seen = {k: t for k, t in self._seen.items() if now - t < self.seconds}
            fresh = now - self._seen.get(key, -self.seconds) >= self.seconds
            self._seen[key] = now
            return fresh


# --- the login and setup pages (plain HTML, outside Dash) ----------------------------


def _render(kind: str, cfg: Settings, **context) -> str:
    logo, logo_alt = brand_logo_src()
    return render_template_string(PAGE, kind=kind, app_name=cfg.app_name, csrf=_csrf_token(), min_password=MIN_PASSWORD, font_css=FONT_CSS,
                                  google=cfg.google_login, password=cfg.password_login, google_drive=cfg.google_configured,
                                  logo=logo, logo_alt=logo_alt, signin_notice=cfg.signin_notice or SIGNIN_NOTICE, **context)


PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ 'Sign in' if kind == 'login' else 'Set up' }} · {{ app_name }}</title>
  <link rel="icon" href="/_favicon.ico">
  <link rel="stylesheet" href="{{ font_css }}">
  <link rel="stylesheet" href="/assets/styles.css">
  <link rel="stylesheet" href="/assets/auth.css">
  <script src="/assets/signin.js" defer></script>
</head>
<body class="auth-body"{% if kind == 'login' %} data-clear-storage{% endif %}>
  <main class="auth-wrap">
    <div class="auth-brand">
      <img class="auth-mark" src="{{ logo }}" alt="{{ logo_alt }}">
      <div>
        <div class="auth-app">{{ app_name }}</div>
        <div class="auth-tag">Household Diary Study archive</div>
      </div>
    </div>
    <section class="auth-card">
    {% if kind == 'login' %}
      <h1 class="auth-title">Sign in</h1>
      <p class="auth-sub">{% if password %}Sign in with the username and password an administrator created for you{% if google %}, or with your organization's Google account{% endif %}.{% else %}Sign in with your organization's Google account.{% endif %} Your role decides which pages you can open once you're in.</p>
      {% if notice %}<div class="auth-msg auth-msg-ok" role="status">{{ notice }}</div>{% endif %}
      {% if error %}<div class="auth-msg auth-msg-error" role="alert">{{ error }}</div>{% endif %}
      {% if google %}
      <a class="auth-btn auth-btn-google" href="/auth/google/login?next={{ next | urlencode }}">
        <span class="auth-google-mark" aria-hidden="true">G</span> Sign in with Google
      </a>
      {% if password %}<div class="auth-or"><span>or</span></div>{% endif %}
      {% endif %}
      {% if password %}
      <form method="post" action="/login" class="auth-form">
        <input type="hidden" name="csrf" value="{{ csrf }}">
        <input type="hidden" name="next" value="{{ next }}">
        <label class="auth-label" for="username">Username</label>
        <input class="auth-input" id="username" name="username" value="{{ username }}" autocomplete="username" autocapitalize="none" spellcheck="false" required {% if not username %}autofocus{% endif %}>
        <label class="auth-label" for="password">Password</label>
        <input class="auth-input" id="password" name="password" type="password" autocomplete="current-password" required {% if username %}autofocus{% endif %}>
        <button class="auth-btn" type="submit">Sign in</button>
      </form>
      <p class="auth-foot">Forgot your password? Ask an administrator to reset it for you. You can then choose a new one under My account.</p>
      {% endif %}
      <p class="auth-notice" role="note">{{ signin_notice }} <a href="/privacy">Read the privacy notice</a>.</p>
    {% else %}
      <h1 class="auth-title">Create the root account</h1>
      {% if local %}
      <p class="auth-sub">Welcome. No accounts exist yet, so this first account will be the root account. Root can do everything, including creating administrator accounts, approving any change and rolling the data back, so choose a strong password and keep it safe.</p>
      {% if error %}<div class="auth-msg auth-msg-error" role="alert">{{ error }}</div>{% endif %}
      <form method="post" action="/setup" class="auth-form">
        <input type="hidden" name="csrf" value="{{ csrf }}">
        <label class="auth-label" for="username">Username</label>
        <input class="auth-input" id="username" name="username" value="{{ username }}" autocomplete="username" autocapitalize="none" spellcheck="false" required autofocus>
        <label class="auth-label" for="display_name">Display name <span class="auth-optional">optional</span></label>
        <input class="auth-input" id="display_name" name="display_name" value="{{ display_name }}" autocomplete="name">
        {% if google_drive %}
        <label class="auth-label" for="email">Google email {% if password %}<span class="auth-optional">optional</span>{% endif %}</label>
        <input class="auth-input" id="email" name="email" type="email" value="{{ email }}" autocomplete="email" {% if not password %}required{% endif %}>
        {% endif %}
        {% if password %}
        <label class="auth-label" for="password">Password</label>
        <input class="auth-input" id="password" name="password" type="password" autocomplete="new-password" minlength="{{ min_password }}" required>
        <label class="auth-label" for="confirm">Confirm password</label>
        <input class="auth-input" id="confirm" name="confirm" type="password" autocomplete="new-password" minlength="{{ min_password }}" required>
        <p class="auth-hint">Use at least {{ min_password }} characters. A long phrase that is easy for you to remember works well.</p>
        <button class="auth-btn" type="submit">Create account and sign in</button>
        {% else %}
        <p class="auth-hint">This dashboard signs in with Google only. After you create the account, you'll be sent to Google to sign in with the email address above.</p>
        <button class="auth-btn" type="submit">Create account, then sign in with Google</button>
        {% endif %}
      </form>
      {% else %}
      <p class="auth-sub">No accounts exist yet. For safety, the root account can only be created from the computer the dashboard runs on, so that nobody else on the network can claim it first. Open this page on that computer, or run this command there:</p>
      <pre class="auth-code">python -m auth.users create &lt;username&gt; --role root</pre>
      {% endif %}
    {% endif %}
    </section>
    <a class="auth-privacy-link" href="/privacy">Privacy notice</a>
  </main>
</body>
</html>
"""
