"""My account: who you're signed in as, what your role can open, and changing your password."""
from __future__ import annotations

from dash import Dash, Input, Output, State, dcc, html, no_update
from flask import current_app

from auth.users import MIN_PASSWORD, ROLE_HINTS, UserError
from dashboard.auth import access_denied, audit, current_user, refresh_session, user_store
from dashboard.components import callout, page_header, panel

PATH = "/account"
NAME = "My account"
ICON = "◌"
SECTION = "Administration"
PERMISSION = "explore"
NAV = False  # opened from the account menu in the top bar


def layout(**_kwargs) -> html.Div:
    """Profile facts and the change-password form."""
    user = current_user()
    if user is None:
        return access_denied(PERMISSION)
    facts = [
        ("Username", user.username),
        ("Display name", user.display_name or "—"),
        ("Role", f"{user.role_label}: {ROLE_HINTS.get(user.role, '')}"),
    ]
    if current_app.extensions["cx_settings"].google_configured:
        facts.append(("Google sign-in", (user.email or "Not set up yet. An administrator can add your Google email so you can sign in with Google")
                      + (" (linked: you have signed in with this Google account)" if user.google_linked else "")))
    return html.Div(
        [
            page_header(
                NAME,
                "Your sign-in details, what your role allows you to do, and a place to change your password.",
                eyebrow="Account",
                intro="Your role decides which pages and actions are open to you. Roles are assigned by an administrator, so if you "
                      "need access to something you can't currently open, ask an administrator to change your role.",
            ),
            html.Div(
                [
                    panel("Profile", html.Dl([part for k, v in facts for part in (html.Dt(k), html.Dd(v))], className="facts"),
                          subtitle="How the dashboard knows you. Your username is what you sign in with; your display name is what others see."),
                    panel(
                        "Change password",
                        html.Div(
                            [
                                _field("Current password", "account-current", "current-password"),
                                _field("New password", "account-new", "new-password"),
                                _field("Confirm new password", "account-confirm", "new-password"),
                                html.P(f"Your new password must be at least {MIN_PASSWORD} characters long and can't be a commonly used password. "
                                       "A long phrase that is easy for you to remember works well. When you change it, any other browsers "
                                       "signed in as you are signed out, which protects your account if you signed in somewhere you shouldn't have.",
                                       className="guide-text"),
                                html.Button("Change password", id="account-save", className="btn btn-primary", n_clicks=0),
                                html.Div(id="account-msg"),
                            ],
                            className="form-stack",
                        ),
                    ),
                ],
                className="grid-2",
            ),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """The change-password callback."""
    @app.callback(
        Output("account-msg", "children"),
        Output("account-current", "value"),
        Output("account-new", "value"),
        Output("account-confirm", "value"),
        Input("account-save", "n_clicks"),
        State("account-current", "value"),
        State("account-new", "value"),
        State("account-confirm", "value"),
        prevent_initial_call=True,
    )
    def change_password(n_clicks, current, new, confirm):
        """Change password: check the current one (repeated misses sign the account out everywhere), then set the new one."""
        if not n_clicks:
            return no_update, no_update, no_update, no_update
        store, user = user_store(), current_user()
        if not store.verify(user.id, current):
            # Someone guessing from a borrowed session: after a few tries every session of the account ends.
            misses = _misses.get(user.id, 0) + 1
            _misses[user.id] = misses
            audit("change own password", category="auth", outcome="failed", detail={"reason": "wrong current password", "attempt": misses})
            if misses >= MAX_MISSES:
                _misses.pop(user.id, None)
                store.end_sessions(user.id, "too many wrong passwords")
                audit("sign out everywhere", category="security", outcome="denied", detail={"reason": "too many wrong current passwords"})
                return callout("Your current password was entered wrongly too many times, so you have been signed out everywhere to protect your account. Please sign in again.", tone="warn"), "", "", ""
            return callout("Your current password isn't right. Please try again.", tone="warn"), "", no_update, no_update
        _misses.pop(user.id, None)
        if new != confirm:
            return callout("The two new passwords don't match. Please type the same new password in both boxes.", tone="warn"), no_update, no_update, ""
        try:
            refresh_session(store.set_password(user.id, new))
        except UserError as exc:
            audit("change own password", category="auth", outcome="failed", detail={"reason": str(exc)})
            return callout(str(exc), tone="warn"), no_update, no_update, no_update
        audit("change own password", category="auth")
        return callout("Your password has been changed. Use the new password the next time you sign in.", tone="good"), "", "", ""


MAX_MISSES = 5
_misses: dict[int, int] = {}  # wrong current passwords in a row, per account


def _field(label: str, input_id: str, autocomplete: str) -> html.Div:
    return html.Div(
        [html.Label(label, className="field-label", htmlFor=input_id),
         dcc.Input(id=input_id, type="password", className="text-input", autoComplete=autocomplete)]
    )
