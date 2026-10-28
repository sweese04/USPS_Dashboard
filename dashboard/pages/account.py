"""My account: who you're signed in as, what your role can open, and changing your password."""
from __future__ import annotations

from dash import Dash, Input, Output, State, dcc, html, no_update

from auth.users import MIN_PASSWORD, ROLE_HINTS, UserError
from dashboard.auth import access_denied, current_user, refresh_session, user_store
from dashboard.components import callout, page_header, panel

PATH = "/account"
NAME = "My account"
ICON = "◌"
SECTION = "Administration"
PERMISSION = "explore"
NAV = False  # opened from the account menu in the top bar


def layout(**_kwargs) -> html.Div:
    user = current_user()
    if user is None:
        return access_denied(PERMISSION)
    facts = [
        ("Username", user.username),
        ("Display name", user.display_name or "—"),
        ("Role", f"{user.role_label}: {ROLE_HINTS.get(user.role, '')}"),
    ]
    return html.Div(
        [
            page_header(NAME, "Your sign-in details. An administrator manages roles.", eyebrow="Account"),
            html.Div(
                [
                    panel("Profile", html.Dl([part for k, v in facts for part in (html.Dt(k), html.Dd(v))], className="facts")),
                    panel(
                        "Change password",
                        html.Div(
                            [
                                _field("Current password", "account-current", "current-password"),
                                _field("New password", "account-new", "new-password"),
                                _field("Confirm new password", "account-confirm", "new-password"),
                                html.P(f"At least {MIN_PASSWORD} characters. Other browsers signed in as you will be signed out.", className="guide-text"),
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
        if not n_clicks:
            return no_update, no_update, no_update, no_update
        store, user = user_store(), current_user()
        if not store.verify(user.id, current):
            return callout("Your current password isn't right.", tone="warn"), "", no_update, no_update
        if new != confirm:
            return callout("The new passwords don't match.", tone="warn"), no_update, no_update, ""
        try:
            refresh_session(store.set_password(user.id, new))
        except UserError as exc:
            return callout(str(exc), tone="warn"), no_update, no_update, no_update
        return callout("Password changed.", tone="good"), "", "", ""


def _field(label: str, input_id: str, autocomplete: str) -> html.Div:
    return html.Div(
        [html.Label(label, className="field-label", htmlFor=input_id),
         dcc.Input(id=input_id, type="password", className="text-input", autoComplete=autocomplete)]
    )
