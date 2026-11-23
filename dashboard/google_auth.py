"""Google sign-in and "Connect Google Drive": the Flask routes (the protocol is in auth/google.py).

Routes (all 404 until GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set):

    /auth/google/login      start a Google sign-in (public; offered when AUTH_MODE is "both" or "google")
    /auth/google/drive      start connecting the signed-in user's Google Drive (needs a session)
    /auth/google/callback   where Google sends the browser back, for both of the above (public)

How a Google identity becomes a dashboard account, in order:
1. the account whose pinned Google id (`google_sub`) matches: Google ids never change;
2. else the account whose `email` matches the verified Google email, which pins the id
   (refused if that account is already pinned to a different Google account);
3. else, with GOOGLE_SIGNUP_ROLE set, a new account with that role (never an admin role);
4. else refused: an administrator has to add the person (Users page, or `python -m auth.users link`).
Disabled accounts are refused at every step; domains are enforced by auth.google.verify_id_token.

The callback is a top-level GET from Google, so the SameSite=Lax session cookie (and the
flow secrets kept in it) arrive with it. The flow is single-use and expires after 10 minutes.
Errors are shown on the sign-in page through the signed session, never through the URL.
"""
from __future__ import annotations

import hmac
import logging
import re
import time
from typing import Optional

from dash import Dash
from flask import abort, g, redirect, request, session

from auth import google
from auth.users import UserError, UserStore
from dashboard import auth
from dashboard.config import Settings

logger = logging.getLogger(__name__)

LOGIN_PATH, DRIVE_PATH, CALLBACK_PATH = "/auth/google/login", "/auth/google/drive", "/auth/google/callback"
PUBLIC_PATHS = (LOGIN_PATH, CALLBACK_PATH)
FLOW_SECONDS = 600
SIGNUP_ROLES = ("viewer", "analyst", "reviewer")
FILES_DRIVE_TAB = "/files?tab=drive"  # where a Drive connection (or its failure) lands: My files, Google Drive tab


def google_config(cfg: Settings) -> google.GoogleConfig:
    """The Google settings the protocol layer needs."""
    return google.GoogleConfig(cfg.google_client_id, cfg.google_client_secret, tuple(cfg.google_allowed_domains))


def init_app(app: Dash, cfg: Settings, store: UserStore) -> None:
    """Register the Google routes, and the Drive token store (app.server.extensions["cx_drive"]) when configured."""
    server = app.server
    gcfg = google_config(cfg)
    server.extensions["cx_google"] = gcfg
    server.extensions["cx_drive"] = google.DriveTokens(store.path, auth.app_secret(cfg)) if gcfg.enabled else None
    if cfg.google_signup_role and cfg.google_signup_role not in SIGNUP_ROLES:
        logger.error("GOOGLE_SIGNUP_ROLE=%s isn't allowed (pick %s); no accounts will be made automatically.",
                     cfg.google_signup_role, ", ".join(SIGNUP_ROLES))

    def redirect_uri() -> str:
        """The callback address registered with Google (GOOGLE_REDIRECT_BASE, else this request's own address)."""
        return (cfg.google_redirect_base or request.url_root.rstrip("/")) + CALLBACK_PATH

    @server.get(LOGIN_PATH)
    def google_login():
        """Send the browser to Google to sign in."""
        if not cfg.google_login:
            abort(404)
        target = auth._safe_next(request.args.get("next"))
        if g.get("user"):
            return redirect(target)
        flow = {**google.new_flow("login"), "next": target}
        session["g_flow"] = flow
        return redirect(google.authorization_url(gcfg, flow, redirect_uri()))

    @server.get(DRIVE_PATH)
    def google_drive():
        """Send the signed-in user to Google to allow Drive access (only to files the dashboard creates)."""
        if not gcfg.enabled:
            abort(404)
        user = auth.current_user()  # require_login has already sent signed-out visitors to /login
        flow = {**google.new_flow("drive"), "uid": user.id}
        session["g_flow"] = flow
        return redirect(google.authorization_url(gcfg, flow, redirect_uri(), login_hint=user.email or ""))

    @server.get(CALLBACK_PATH)
    def google_callback():
        """Google's answer: finish the sign-in or the Drive connection the session started."""
        if not gcfg.enabled:
            abort(404)
        flow = session.pop("g_flow", None)
        purpose = (flow or {}).get("purpose", "login")
        state = request.args.get("state", "")
        if not flow or not state or not hmac.compare_digest(str(flow.get("state", "")), state) or time.time() - flow.get("started", 0) > FLOW_SECONDS:
            auth.audit("google callback", category="security", outcome="denied", detail={"reason": "state missing, wrong or expired"})
            return _fail(purpose, "That Google sign-in took too long or didn't start on this page, so it couldn't be completed. Please try again.")
        if request.args.get("error"):
            auth.audit("google " + ("sign in" if purpose == "login" else "connect drive"), category="auth", outcome="failed",
                       detail={"reason": request.args.get("error", "")[:60]})
            return _fail(purpose, "Google sign-in was cancelled. You can try again whenever you're ready." if request.args["error"] == "access_denied" else "Google sign-in didn't complete. Please try again, or ask an administrator if it keeps happening.")
        try:
            tokens = google.exchange_code(gcfg, request.args.get("code", ""), flow, redirect_uri())
            identity = google.verify_id_token(gcfg, tokens["id_token"], flow["nonce"] if purpose == "login" else None)
        except google.GoogleError as exc:
            auth.audit("google callback", category="auth", outcome="failed", detail={"reason": str(exc)[:200]})
            return _fail(purpose, str(exc))
        if purpose == "drive":
            return _finish_drive(flow, identity, tokens)
        return _finish_login(cfg, store, flow, identity)


def _finish_login(cfg: Settings, store: UserStore, flow: dict, identity: google.Identity):
    user = store.find_by_google_sub(identity.sub)
    if user is None:
        user = store.find_by_email(identity.email)
        if user is not None and user.google_linked:
            return _refuse(identity, "The dashboard account for that email is already linked to a different Google account. Please ask an administrator to check it.",
                           "email linked to another Google account")
    if user is None and cfg.google_signup_role in SIGNUP_ROLES:
        try:
            user = store.create(_free_username(store, identity.email), None, cfg.google_signup_role, identity.name, email=identity.email)
        except UserError as exc:
            return _refuse(identity, str(exc), "automatic sign-up failed")
        auth.audit("create account", category="admin", user=user, target=user.username,
                   detail={"role": user.role, "via": "first Google sign-in"})
    if user is None:
        return _refuse(identity, f"No dashboard account uses {identity.email}. Please ask an administrator to add you, or to set this as your Google email.", "no account for that email")
    if not user.active:
        return _refuse(identity, "That account has been disabled. Please ask an administrator if you think this is a mistake.", "account disabled", user=user)
    if user.locked:  # Google proved who this is, so it's safe to say why
        return _refuse(identity, auth.LOCKED_MESSAGE, "account locked by the AI safeguard", user=user)
    user = store.link_google(user.id, identity.sub)
    auth._start_session(store, cfg, user)
    auth.audit("sign in", category="auth", user=user, detail={"method": "google", "email": identity.email})
    logger.info("Google sign-in: %s (%s)", user.username, user.role)
    return redirect(auth._safe_next(flow.get("next")))


def _finish_drive(flow: dict, identity: google.Identity, tokens: dict):
    user = auth.current_user()
    if user is None or user.id != flow.get("uid"):  # signed out (or in as someone else) while at Google
        auth.audit("connect google drive", category="security", outcome="denied", detail={"reason": "session changed during consent"})
        return redirect("/login")
    refresh = tokens.get("refresh_token")
    if not refresh:
        auth.audit("connect google drive", category="files", outcome="failed", detail={"reason": "no refresh token"})
        return _fail("drive", "Google didn't grant lasting access to your Drive. Remove ChallengeX Analytics at myaccount.google.com/permissions, then connect again.")
    from flask import current_app

    current_app.extensions["cx_drive"].save(user.id, refresh, identity.email)
    auth.audit("connect google drive", category="files", detail={"google_account": identity.email})
    session["files_notice"] = f"Google Drive is connected to {identity.email}. To save a copy there, select a report or spreadsheet below and choose Save to Google Drive."
    return redirect(FILES_DRIVE_TAB)


def _refuse(identity: google.Identity, message: str, reason: str, user=None):
    auth.audit("sign in", category="auth", outcome="failed", user=user, username=identity.email,
               detail={"method": "google", "reason": reason})
    return _fail("login", message)


def _fail(purpose: str, message: str):
    """Back to where the person started, with `message` shown there (kept in the signed session, not the URL)."""
    if purpose == "drive":
        session["files_notice"] = message
        return redirect(FILES_DRIVE_TAB)
    session["google_error"] = message
    return redirect("/login")


def _free_username(store: UserStore, email: str) -> str:
    """A username made from the email's local part, made unique with a number if needed."""
    base = re.sub(r"[^A-Za-z0-9_.-]", "", email.split("@", 1)[0])[:28] or "user"
    base = base if len(base) >= 3 else f"{base}user"
    name, n = base, 2
    while store.find(name):
        name, n = f"{base}{n}", n + 1
    return name


def drive_tokens() -> Optional[google.DriveTokens]:
    """The app's Drive token store, or None when Google isn't configured."""
    from flask import current_app

    return current_app.extensions.get("cx_drive")
