"""Sign-in: the login and first-run pages, the session cookie, and the role checks.

Every request loads the signed-in user (`current_user()`) before Dash sees it.
Without one, page requests redirect to /login and Dash's own requests (layout,
callbacks) answer 401, which assets/auth.js turns into a trip to the login page.

Permissions are enforced on the server, not just by hiding links: a page's layout
and every callback it registers check the page's PERMISSION (see dashboard/pages),
so a viewer can't fetch an analyst page's data by calling its callbacks directly.

With no accounts yet, /login sends the first visitor to /setup to create the
root account; that page only answers requests from this machine.
"""
from __future__ import annotations

import functools
import hmac
import logging
import secrets
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote, urlsplit

from dash import Dash, html
from dash.exceptions import PreventUpdate
from flask import Response, current_app, g, has_request_context, redirect, render_template_string, request, session

from auth.users import MIN_PASSWORD, PERMISSION_LABELS, User, UserError, UserStore
from dashboard.components import page_header
from dashboard.config import Settings

logger = logging.getLogger(__name__)

PUBLIC_PATHS = {"/login", "/logout", "/setup", "/healthz", "/_favicon.ico"}
PUBLIC_PREFIXES = ("/assets/",)  # the login page's stylesheets; nothing private is kept there
LOCAL_ADDRESSES = {"127.0.0.1", "::1", "localhost"}
FONT_CSS = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap"


# --- who is signed in --------------------------------------------------------------


def current_user() -> Optional[User]:
    return g.get("user") if has_request_context() else None


def user_store() -> UserStore:
    return current_app.extensions["cx_users"]


def can(permission: str) -> bool:
    user = current_user()
    return bool(user and user.can(permission))


def access_denied(permission: str) -> html.Div:
    user = current_user()
    yours = f"Your account is {user.role_label}." if user else "You're not signed in."
    needs = PERMISSION_LABELS.get(permission, permission)
    return html.Div(
        page_header("No access", f"This page needs {needs}. {yours} Ask an administrator if you need access.", eyebrow="Account"),
        className="stack",
    )


def guard_layout(layout: Callable, permission: str) -> Callable:
    """A page layout that renders only for users with `permission`."""

    @functools.wraps(layout)
    def guarded(**kwargs):
        return layout(**kwargs) if can(permission) else access_denied(permission)

    return guarded


class PermissionGatedApp:
    """Stands in for the Dash app while a page registers its callbacks: each server callback
    refuses (no update) unless the caller has `permission`. Clientside callbacks pass through."""

    def __init__(self, app: Dash, permission: str):
        self._app, self._permission = app, permission

    def callback(self, *args, **kwargs):
        register = self._app.callback(*args, **kwargs)
        permission = self._permission

        def decorator(func):
            @functools.wraps(func)
            def gated(*a, **kw):
                if not can(permission):
                    raise PreventUpdate
                return func(*a, **kw)

            return register(gated)

        return decorator

    def __getattr__(self, name):
        return getattr(self._app, name)


# --- wiring ------------------------------------------------------------------------


def init_app(app: Dash, cfg: Settings, store: UserStore) -> None:
    server = app.server
    server.extensions["cx_users"] = store
    server.secret_key = cfg.secret_key or _stored_secret(Path(cfg.users_db_path).parent / ".secret_key")
    server.config.update(
        SESSION_COOKIE_NAME="cx_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg.secure_cookies,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=cfg.session_hours),
    )
    throttle = _Throttle()

    @server.before_request
    def require_login():
        g.user = _session_user(store)
        path = request.path
        if g.user or path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
            return None
        if path.startswith("/_"):  # Dash's layout, callback and script requests: answer, don't redirect
            return Response("Signed out", status=401, mimetype="text/plain")
        return redirect(f"/login?next={quote(request.full_path.rstrip('?'))}")

    @server.route("/login", methods=["GET", "POST"])
    def login():
        if store.count() == 0:
            return redirect("/setup")
        target = _safe_next(request.values.get("next"))
        if g.user:
            return redirect(target)
        error, notice, username = None, None, ""
        if request.args.get("signed_out"):
            notice = "You're signed out."
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            key = (request.remote_addr, username.lower())
            if not _csrf_ok():
                error = "The form expired. Try again."
            elif throttle.locked(key):
                error = "Too many failed attempts. Wait a few minutes, then try again."
            else:
                user = store.authenticate(username, request.form.get("password", ""))
                if user:
                    throttle.clear(key)
                    _start_session(user)
                    logger.info("Sign-in: %s (%s)", user.username, user.role)
                    return redirect(target)
                throttle.fail(key)
                logger.warning("Failed sign-in for %r from %s", username, request.remote_addr)
                error = "That username and password don't match an enabled account."
        return _render("login", cfg, error=error, notice=notice, username=username, next=target), 401 if error else 200

    @server.route("/setup", methods=["GET", "POST"])
    def setup():
        if store.count() > 0:
            return redirect("/login")
        local = request.remote_addr in LOCAL_ADDRESSES
        error, username, display_name = None, "", ""
        if request.method == "POST" and local:
            username = request.form.get("username", "").strip()
            display_name = request.form.get("display_name", "").strip()
            password = request.form.get("password", "")
            if not _csrf_ok():
                error = "The form expired. Try again."
            elif password != request.form.get("confirm", ""):
                error = "The passwords don't match."
            else:
                try:
                    user = store.create(username, password, "root", display_name)
                except UserError as exc:
                    error = str(exc)
                else:
                    _start_session(user)
                    logger.info("Root account created: %s", user.username)
                    return redirect("/")
        return _render("setup", cfg, error=error, local=local, username=username, display_name=display_name), 200 if local else 403

    @server.route("/logout")
    def logout():
        session.clear()
        return redirect("/login?signed_out=1")


def _session_user(store: UserStore) -> Optional[User]:
    user_id = session.get("uid")
    if not user_id:
        return None
    user = store.get(user_id)
    # A password reset or disabling the account changes its session key, which ends every session it had.
    if user is None or not user.active or not hmac.compare_digest(user.session_key, session.get("key", "")):
        session.clear()
        return None
    return user


def _start_session(user: User) -> None:
    session.clear()
    session.permanent = True
    session["uid"] = user.id
    session["key"] = user.session_key


def refresh_session(user: User) -> None:
    """Keep the current browser signed in after its own password change (which rotates the key)."""
    session["key"] = user.session_key


def _csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def _csrf_ok() -> bool:
    sent, expected = request.form.get("csrf", ""), session.get("csrf", "")
    return bool(expected) and hmac.compare_digest(sent, expected)


def _safe_next(target: Optional[str]) -> str:
    """Only same-site paths, so the login page can't be used to bounce people elsewhere."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    parts = urlsplit(target)
    return "/" if parts.scheme or parts.netloc or parts.path.startswith(("/login", "/logout", "/setup")) else target


def _stored_secret(path: Path) -> str:
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        key = secrets.token_hex(32)
        path.write_text(key)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return key


class _Throttle:
    """Locks a (client, username) pair out for a while after repeated wrong passwords."""

    LIMIT, WINDOW = 5, 300.0

    def __init__(self):
        self._fails: dict[tuple, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key) -> list[float]:
        cutoff = time.monotonic() - self.WINDOW
        fails = [t for t in self._fails.get(key, []) if t > cutoff]
        self._fails[key] = fails
        return fails

    def locked(self, key) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.LIMIT

    def fail(self, key) -> None:
        with self._lock:
            self._recent(key).append(time.monotonic())

    def clear(self, key) -> None:
        with self._lock:
            self._fails.pop(key, None)


# --- the login and setup pages (plain HTML, outside Dash) ----------------------------


def _render(kind: str, cfg: Settings, **context) -> str:
    return render_template_string(PAGE, kind=kind, app_name=cfg.app_name, csrf=_csrf_token(), min_password=MIN_PASSWORD, font_css=FONT_CSS, **context)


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
</head>
<body class="auth-body">
  <main class="auth-wrap">
    <div class="auth-brand">
      <div class="auth-mark">CX</div>
      <div>
        <div class="auth-app">{{ app_name }}</div>
        <div class="auth-tag">Household Diary Study explorer</div>
      </div>
    </div>
    <section class="auth-card">
    {% if kind == 'login' %}
      <h1 class="auth-title">Sign in</h1>
      <p class="auth-sub">Use the account an administrator made for you.</p>
      {% if notice %}<div class="auth-msg auth-msg-ok" role="status">{{ notice }}</div>{% endif %}
      {% if error %}<div class="auth-msg auth-msg-error" role="alert">{{ error }}</div>{% endif %}
      <form method="post" action="/login" class="auth-form">
        <input type="hidden" name="csrf" value="{{ csrf }}">
        <input type="hidden" name="next" value="{{ next }}">
        <label class="auth-label" for="username">Username</label>
        <input class="auth-input" id="username" name="username" value="{{ username }}" autocomplete="username" autocapitalize="none" spellcheck="false" required {% if not username %}autofocus{% endif %}>
        <label class="auth-label" for="password">Password</label>
        <input class="auth-input" id="password" name="password" type="password" autocomplete="current-password" required {% if username %}autofocus{% endif %}>
        <button class="auth-btn" type="submit">Sign in <span aria-hidden="true">→</span></button>
      </form>
      <p class="auth-foot">Forgot your password? An administrator can reset it.</p>
    {% else %}
      <h1 class="auth-title">Create the root account</h1>
      {% if local %}
      <p class="auth-sub">No accounts exist yet. This first account is root: it can do everything, including making administrator accounts.</p>
      {% if error %}<div class="auth-msg auth-msg-error" role="alert">{{ error }}</div>{% endif %}
      <form method="post" action="/setup" class="auth-form">
        <input type="hidden" name="csrf" value="{{ csrf }}">
        <label class="auth-label" for="username">Username</label>
        <input class="auth-input" id="username" name="username" value="{{ username }}" autocomplete="username" autocapitalize="none" spellcheck="false" required autofocus>
        <label class="auth-label" for="display_name">Display name <span class="auth-optional">optional</span></label>
        <input class="auth-input" id="display_name" name="display_name" value="{{ display_name }}" autocomplete="name">
        <label class="auth-label" for="password">Password</label>
        <input class="auth-input" id="password" name="password" type="password" autocomplete="new-password" minlength="{{ min_password }}" required>
        <label class="auth-label" for="confirm">Confirm password</label>
        <input class="auth-input" id="confirm" name="confirm" type="password" autocomplete="new-password" minlength="{{ min_password }}" required>
        <p class="auth-hint">At least {{ min_password }} characters.</p>
        <button class="auth-btn" type="submit">Create account and sign in <span aria-hidden="true">→</span></button>
      </form>
      {% else %}
      <p class="auth-sub">No accounts exist yet. For safety, the root account can only be created from the computer running the dashboard: open this page there, or run</p>
      <pre class="auth-code">python -m auth.users create &lt;username&gt; --role root</pre>
      {% endif %}
    {% endif %}
    </section>
  </main>
</body>
</html>
"""
