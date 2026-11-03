"""Users: administrators add accounts, set their roles, reset passwords and disable or delete them.

Administrators manage viewer, analyst and reviewer accounts; only root can make,
change or remove administrator and root accounts.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from auth.users import MIN_PASSWORD, ROLE_HINTS, ROLE_LABELS, ROLES, User, UserError, assignable_roles
from dashboard.auth import audit, current_user, user_store
from dashboard.components import callout, data_table, page_header, panel

PATH = "/users"
NAME = "Users"
ICON = "◉"
SECTION = "Administration"
PERMISSION = "manage_users"

def role_options() -> list[dict]:
    """The roles the signed-in administrator may hand out (root: all; admin: the data roles)."""
    return [{"label": ROLE_LABELS[r], "value": r} for r in reversed(assignable_roles(current_user()))]

STATUS_OPTIONS = [{"label": " Enabled", "value": "on"}, {"label": " Disabled", "value": "off"}]
COLUMNS = [
    {"name": "Username", "id": "username"},
    {"name": "Name", "id": "display_name"},
    {"name": "Role", "id": "role"},
    {"name": "Status", "id": "status"},
    {"name": "Last sign-in", "id": "last_login"},
    {"name": "Created", "id": "created_at"},
]


def layout(**_kwargs) -> html.Div:
    """Role descriptions, the account list, and the add / change account forms."""
    return html.Div(
        [
            page_header(NAME, "Who can sign in, and what each account can open. Changes apply on the account's next click.", eyebrow="Administration"),
            html.Div([_role_card(r) for r in reversed(ROLES)], className="role-cards"),
            panel("Accounts", data_table("users-table")),
            html.Div(
                [
                    panel(
                        "Add an account",
                        html.Div(
                            [
                                _field("Username", dcc.Input(id="users-new-username", className="text-input", autoComplete="off")),
                                _field("Display name (optional)", dcc.Input(id="users-new-name", className="text-input", autoComplete="off")),
                                _field("Password", dcc.Input(id="users-new-password", type="password", className="text-input", autoComplete="new-password")),
                                _field("Role", dcc.Dropdown(id="users-new-role", options=role_options(), value="analyst", clearable=False)),
                                html.P(f"Passwords need at least {MIN_PASSWORD} characters. Share it with the person; they can change it under My account.", className="guide-text"),
                                html.Button("Add account", id="users-create", className="btn btn-primary", n_clicks=0),
                                html.Div(id="users-create-msg"),
                            ],
                            className="form-stack",
                        ),
                    ),
                    panel(
                        "Change an account",
                        html.Div(
                            [
                                _field("Account", dcc.Dropdown(id="users-pick", placeholder="Pick an account")),
                                _field("Role", dcc.Dropdown(id="users-edit-role", options=role_options(), clearable=False)),
                                _field("Status", dcc.RadioItems(id="users-edit-active", options=STATUS_OPTIONS, value="on", inline=True, className="option-list")),
                                html.Button("Save role and status", id="users-save", className="btn btn-primary", n_clicks=0),
                                _field("New password", dcc.Input(id="users-reset-password", type="password", className="text-input", autoComplete="new-password")),
                                html.Div(
                                    [
                                        html.Button("Reset password", id="users-reset", className="btn btn-ghost", n_clicks=0),
                                        dcc.ConfirmDialogProvider(
                                            html.Button("Delete account", className="btn btn-danger"),
                                            id="users-delete",
                                            message="Delete this account? This can't be undone.",
                                        ),
                                    ],
                                    className="filter-actions",
                                ),
                                html.P("Resetting a password or disabling an account signs it out everywhere.", className="guide-text"),
                                html.Div(id="users-edit-msg"),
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
    """Callbacks for managing accounts and loading the picked account into the form."""
    @app.callback(
        Output("users-table", "data"),
        Output("users-table", "columns"),
        Output("users-pick", "options"),
        Output("users-create-msg", "children"),
        Output("users-edit-msg", "children"),
        Output("users-new-password", "value"),
        Output("users-reset-password", "value"),
        Input("users-create", "n_clicks"),
        Input("users-save", "n_clicks"),
        Input("users-reset", "n_clicks"),
        Input("users-delete", "submit_n_clicks"),
        State("users-new-username", "value"),
        State("users-new-name", "value"),
        State("users-new-password", "value"),
        State("users-new-role", "value"),
        State("users-pick", "value"),
        State("users-edit-role", "value"),
        State("users-edit-active", "value"),
        State("users-reset-password", "value"),
    )
    def manage(create_n, save_n, reset_n, delete_n, new_username, new_name, new_password, new_role, pick, edit_role, edit_active, reset_password):
        """Add / Save / Reset / Delete -> do it if this administrator manages that role; then refresh the list."""
        store, me = user_store(), current_user()
        clicks = {"users-create": create_n, "users-save": save_n, "users-reset": reset_n, "users-delete": delete_n}
        action = ctx.triggered_id if clicks.get(ctx.triggered_id) else None
        create_msg = edit_msg = None
        clear_new = clear_reset = no_update
        allowed = assignable_roles(me)
        try:
            if action == "users-create":
                if (new_role or "viewer") not in allowed:
                    raise _Refused("Only the root account can make administrator or root accounts.")
                user = store.create(new_username, new_password, new_role or "viewer", new_name or "")
                audit("create account", category="admin", target=user.username, detail={"role": user.role})
                create_msg, clear_new = callout(f"Added {user.username} as {user.role_label}.", tone="good"), ""
            elif action:
                target = store.get(pick) if pick else None
                if target is None:
                    raise UserError("Pick an account first.")
                if target.id == me.id:
                    # From here a stolen session could lock the owner out; My account asks for the current password.
                    raise _Refused("You can't change, reset or delete your own account here: use My account, or ask another administrator (or root).")
                if target.role not in allowed:
                    raise _Refused(f"Only the root account can change {target.role_label.lower()} accounts.")
                if action == "users-reset":
                    store.set_password(target.id, reset_password)
                    audit("reset password", category="admin", target=target.username)
                    edit_msg, clear_reset = callout(f"{target.username}'s password is reset; they've been signed out.", tone="good"), ""
                elif action == "users-save":
                    if edit_role and edit_role not in allowed:
                        raise _Refused("Only the root account can make administrator or root accounts.")
                    user = store.update(target.id, role=edit_role or target.role, active=edit_active != "off")
                    audit("change account", category="admin", target=user.username,
                          detail={"role": [target.role, user.role], "enabled": [target.active, user.active]})
                    edit_msg = callout(f"{user.username} is now {user.role_label}, {'enabled' if user.active else 'disabled'}.", tone="good")
                elif action == "users-delete":
                    store.delete(target.id)
                    audit("delete account", category="admin", target=target.username, detail={"role": target.role})
                    edit_msg = callout(f"Deleted {target.username}.", tone="good")
        except UserError as exc:
            refused = isinstance(exc, _Refused)
            audit(ACTIONS.get(action, "manage accounts"), category="security" if refused else "admin",
                  target=(new_username if action == "users-create" else str(pick or "")), outcome="denied" if refused else "failed",
                  detail={"reason": str(exc)})
            msg = callout(str(exc), tone="warn")
            create_msg, edit_msg = (msg, None) if action == "users-create" else (None, msg)

        accounts = store.all()
        options = [{"label": f"{u.username} · {u.role_label}{'' if u.active else ' (disabled)'}", "value": u.id} for u in accounts]
        return [_row(u, me) for u in accounts], COLUMNS, options, create_msg, edit_msg, clear_new, clear_reset

    @app.callback(
        Output("users-edit-role", "value"),
        Output("users-edit-active", "value"),
        Input("users-pick", "value"),
    )
    def load_account(pick):
        """Account picked -> its role and status in the form."""
        user = user_store().get(pick) if pick else None
        return (user.role, "on" if user.active else "off") if user else (None, "on")


ACTIONS = {"users-create": "create account", "users-save": "change account", "users-reset": "reset password", "users-delete": "delete account"}


class _Refused(UserError):
    """Not allowed for this administrator (logged as a security event), as opposed to a mistake in the form."""


def _role_card(role: str) -> html.Div:
    return html.Div(
        [html.Div(ROLE_LABELS[role], className=f"role-name role-{role}"), html.P(ROLE_HINTS[role], className="role-hint")],
        className="card role-card",
    )


def _field(label: str, control) -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control])


def _row(user: User, me: Optional[User]) -> dict:
    return {
        "username": user.username + (" (you)" if me and user.id == me.id else ""),
        "display_name": user.display_name,
        "role": user.role_label,
        "status": "Enabled" if user.active else "Disabled",
        "last_login": _when(user.last_login),
        "created_at": _when(user.created_at),
    }


def _when(stamp: Optional[str]) -> str:
    if not stamp:
        return "Never"
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return stamp
