"""Users: administrators add accounts, set their roles, reset passwords and disable or delete them.

Administrators manage viewer, analyst and reviewer accounts; only root can make,
change or remove administrator and root accounts.

With Google sign-in configured, each account can have a Google email: that Google
account may sign in as it (dashboard/google_auth.py). An account added with an email
and no password signs in with Google only.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from auth.users import MIN_PASSWORD, ROLE_HINTS, ROLE_LABELS, ROLES, User, UserError, assignable_roles
from dashboard import google_auth
from dashboard.auth import audit, current_user, user_store
from dashboard.components import Subpage, about_card, callout, data_table, page_header, panel, subpages
from dashboard.state import library, uploads_dir
from models import retention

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
    {"name": "Google email", "id": "email"},
    {"name": "Role", "id": "role"},
    {"name": "Status", "id": "status"},
    {"name": "Last sign-in", "id": "last_login"},
    {"name": "Created", "id": "created_at"},
]


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Accounts, Add account, Change account, Locked (with a count when any are), About roles."""
    accounts = [
        panel("Accounts", data_table("users-table"),
              subtitle="Every account that can sign in, with its role, whether it is enabled, and when its owner last signed in. Select a "
                       "column heading to sort by it."),
    ]
    add = [
        panel(
            "Add an account",
            subtitle="Create an account for a new person. Choose the lowest role that covers what they need to do (see About roles).",
            body=html.Div(
                [
                    _field("Username", dcc.Input(id="users-new-username", className="text-input", autoComplete="off")),
                    _field("Display name (optional)", dcc.Input(id="users-new-name", className="text-input", autoComplete="off")),
                    html.Div(_field("Google email (optional)", dcc.Input(id="users-new-email", type="email", className="text-input",
                                                                       autoComplete="off")), hidden=not _google()),
                    _field("Password" + (" (leave empty for Google sign-in only)" if _google() else ""),
                           dcc.Input(id="users-new-password", type="password", className="text-input", autoComplete="new-password")),
                    _field("Role", dcc.Dropdown(id="users-new-role", options=role_options(), value="analyst", clearable=False)),
                    html.P(f"Passwords need to be at least {MIN_PASSWORD} characters long. Give the password to the person "
                           "privately, and ask them to change it under My account the first time they sign in.", className="guide-text"),
                    html.Button("Add account", id="users-create", className="btn btn-primary", n_clicks=0),
                    html.Div(id="users-create-msg"),
                ],
                className="form-stack",
            ),
        ),
    ]
    change = [
        panel(
            "Change an account",
            subtitle="Change someone's role, disable or re-enable their account, reset a forgotten password, or remove the "
                     "account entirely. Disabling is usually better than deleting, because it keeps the account's history.",
            body=html.Div(
                [
                    _field("Account", dcc.Dropdown(id="users-pick", placeholder="Pick the account to change")),
                    _field("Role", dcc.Dropdown(id="users-edit-role", options=role_options(), clearable=False)),
                    _field("Status", dcc.RadioItems(id="users-edit-active", options=STATUS_OPTIONS, value="on", inline=True, className="option-list")),
                    html.Div(_field("Google email", dcc.Input(id="users-edit-email", type="email", className="text-input", autoComplete="off")),
                             hidden=not _google()),
                    html.Button("Save role and status" + (" and email" if _google() else ""), id="users-save", className="btn btn-primary",
                                n_clicks=0),
                    _field("New password", dcc.Input(id="users-reset-password", type="password", className="text-input", autoComplete="new-password")),
                    html.Div(
                        [
                            html.Button("Reset password", id="users-reset", className="btn btn-ghost", n_clicks=0),
                            dcc.ConfirmDialogProvider(
                                html.Button("Delete account", className="btn btn-danger"),
                                id="users-delete",
                                message="Delete this account permanently? This can't be undone. Disabling the account instead keeps its history.",
                            ),
                        ],
                        className="filter-actions",
                    ),
                    html.P("Resetting a password or disabling an account signs that person out of every browser straight away, "
                           "which is the quickest way to cut off access if an account may have been misused.", className="guide-text"),
                    html.Div(id="users-edit-msg"),
                ],
                className="form-stack",
            ),
        ),
    ]
    locked = [
        panel(
            "Locked by the AI safeguard",
            html.Div(
                [
                    html.Div(_locked_view(), id="users-locked"),
                    html.Div(
                        [
                            html.Div(_field("Locked account", dcc.Dropdown(id="users-locked-pick", options=_locked_options(),
                                                                             placeholder="Pick a locked account to unlock")),
                                     className="audit-session-pick"),
                            dcc.ConfirmDialogProvider(html.Button("Unlock account", className="btn btn-primary"), id="users-unlock",
                                                      message="Unlock this account? Only do this once you're satisfied the person didn't "
                                                              "plant the text themselves. They can sign in again straight away."),
                        ],
                        className="filter-actions audit-session-actions",
                    ),
                    html.Div(id="users-unlock-msg"),
                ],
                className="form-stack",
            ),
            subtitle="When the AI assistant reads data that tries to give it instructions (a prompt injection), it stops, signs the "
                     "person out and locks their account. Each lock below shows the exact text that was found, where it came from and "
                     "what the person had actually asked, so you can decide whether to unlock the account. The text may have been "
                     "planted by someone else, for example in a shared file or a published table, so check where it came from too.",
        ),
    ]
    roles = [
        about_card("About accounts and roles", [
            "Manage who can sign in to the dashboard and what each person is allowed to do.",
            "Every account has one role, described below, and the role decides which pages and actions are open to that person. Give "
            "each person the lowest role that lets them do their work: most people only need to read the Topics and Reports pages, "
            "so Viewer is the safest default. Changes take effect the next time the person clicks anything in the dashboard; they "
            "don't need to sign out.",
            "Administrators can manage Viewer, Analyst and Reviewer accounts. Only the root account can create or change "
            "administrator and root accounts, and nobody can change their own account here, so no one can raise their own access.",
        ]),
        html.Div([_role_card(r) for r in reversed(ROLES)], className="role-cards"),
    ]
    return html.Div(
        [
            page_header(NAME, "Who can sign in to the dashboard, and what each person is allowed to do.", eyebrow="Administration"),
            subpages("users", [
                Subpage("accounts", "Accounts", accounts),
                Subpage("add", "Add account", add),
                Subpage("change", "Change account", change),
                Subpage("locked", "Locked", locked, badge="users-badge-locked"),
                Subpage("about", "About roles", roles),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for managing accounts and loading the picked account into the form."""
    @app.callback(Output("users-badge-locked", "children"), Output("users-badge-locked", "className"), Input("users-table", "data"))
    def locked_count(_rows):
        """The account list changed (it loads with the page, and after every change) -> the red count on the Locked tab."""
        locked = sum(1 for u in user_store().all() if u.locked)
        return (str(locked) if locked else ""), "cx-tab-badge badge-alert"

    @app.callback(
        Output("users-table", "data"),
        Output("users-table", "columns"),
        Output("users-pick", "options"),
        Output("users-create-msg", "children"),
        Output("users-edit-msg", "children"),
        Output("users-new-password", "value"),
        Output("users-reset-password", "value"),
        Output("users-locked", "children"),
        Output("users-locked-pick", "options"),
        Output("users-unlock-msg", "children"),
        Input("users-create", "n_clicks"),
        Input("users-save", "n_clicks"),
        Input("users-reset", "n_clicks"),
        Input("users-delete", "submit_n_clicks"),
        Input("users-unlock", "submit_n_clicks"),
        State("users-new-username", "value"),
        State("users-new-name", "value"),
        State("users-new-password", "value"),
        State("users-new-role", "value"),
        State("users-pick", "value"),
        State("users-edit-role", "value"),
        State("users-edit-active", "value"),
        State("users-reset-password", "value"),
        State("users-new-email", "value"),
        State("users-edit-email", "value"),
        State("users-locked-pick", "value"),
    )
    def manage(create_n, save_n, reset_n, delete_n, unlock_n, new_username, new_name, new_password, new_role, pick, edit_role, edit_active,
               reset_password, new_email=None, edit_email=None, locked_pick=None):
        """Add / Save / Reset / Delete / Unlock -> do it if this administrator manages that role; then refresh the lists."""
        store, me = user_store(), current_user()
        clicks = {"users-create": create_n, "users-save": save_n, "users-reset": reset_n, "users-delete": delete_n, "users-unlock": unlock_n}
        action = ctx.triggered_id if clicks.get(ctx.triggered_id) else None
        if action == "users-unlock":
            pick = locked_pick
        create_msg = edit_msg = unlock_msg = None
        clear_new = clear_reset = no_update
        allowed = assignable_roles(me)
        try:
            if action == "users-create":
                if (new_role or "viewer") not in allowed:
                    raise _Refused("Only the root account can create administrator or root accounts.")
                # No password + a Google email = a Google-only account (only offered when Google is configured).
                google_only = _google() and not new_password and bool((new_email or "").strip())
                user = store.create(new_username, None if google_only else new_password, new_role or "viewer", new_name or "",
                                    email=new_email if _google() else None)
                audit("create account", category="admin", target=user.username, detail={"role": user.role, "google_email": user.email})
                create_msg, clear_new = callout(f"Added {user.username} as {'an' if user.role_label[0] in 'AEIOU' else 'a'} {user.role_label}. They can sign in straight away.", tone="good"), ""
            elif action:
                target = store.get(pick) if pick else None
                if target is None:
                    raise UserError("Please pick an account from the list first.")
                if target.id == me.id:
                    # From here a stolen session could lock the owner out; My account asks for the current password.
                    raise _Refused("You can't change, reset or delete your own account here, so that nobody can raise their own access. To change "
                                  "your password, use My account; for anything else, ask another administrator or the root account.")
                if target.role not in allowed:
                    raise _Refused(f"Only the root account can change {target.role_label.lower()} accounts.")
                if action == "users-reset":
                    store.set_password(target.id, reset_password)
                    audit("reset password", category="admin", target=target.username)
                    edit_msg, clear_reset = callout(f"{target.username}'s password has been reset, and they have been signed out everywhere. Give them the new password privately.", tone="good"), ""
                elif action == "users-save":
                    if edit_role and edit_role not in allowed:
                        raise _Refused("Only the root account can create administrator or root accounts.")
                    user = store.update(target.id, role=edit_role or target.role, active=edit_active != "off")
                    if _google() and (edit_email or None) != (target.email or None):
                        user = store.set_email(target.id, edit_email)  # also unpins the old Google account and ends sessions
                    audit("change account", category="admin", target=user.username,
                          detail={"role": [target.role, user.role], "enabled": [target.active, user.active],
                                  "google_email": [target.email, user.email]})
                    edit_msg = callout(f"{user.username} is now {'an' if user.role_label[0] in 'AEIOU' else 'a'} {user.role_label}, and the account is "
                                     f"{'enabled' if user.active else 'disabled'}. The change applies on their next click.", tone="good")
                elif action == "users-delete":
                    store.delete(target.id)
                    # What was only theirs goes too: My files, AI attachments, the Google Drive connection (privacy notice).
                    purged = retention.purge_account(target.id, library=library(), uploads_dir=uploads_dir(),
                                                     drive_tokens=google_auth.drive_tokens())
                    audit("delete account", category="admin", target=target.username, detail={"role": target.role, "deleted": purged})
                    edit_msg = callout(f"The account {target.username} has been deleted.", tone="good")
                elif action == "users-unlock":
                    if not target.locked:
                        raise UserError(f"{target.username} isn't locked.")
                    store.unlock(target.id)
                    audit("unlock account", category="admin", target=target.username,
                          detail={"locked_at": target.locked_at, "evidence": target.lock_evidence})
                    unlock_msg = callout(f"{target.username} has been unlocked and can sign in again. The lock and its evidence stay in "
                                         "the Activity log.", tone="good")
        except UserError as exc:
            refused = isinstance(exc, _Refused)
            audit(ACTIONS.get(action, "manage accounts"), category="security" if refused else "admin",
                  target=(new_username if action == "users-create" else str(pick or "")), outcome="denied" if refused else "failed",
                  detail={"reason": str(exc)})
            msg = callout(str(exc), tone="warn")
            if action == "users-unlock":
                unlock_msg = msg
            else:
                create_msg, edit_msg = (msg, None) if action == "users-create" else (None, msg)

        accounts = store.all()
        options = [{"label": f"{u.username} · {u.role_label}{' (locked)' if u.locked else '' if u.active else ' (disabled)'}", "value": u.id}
                   for u in accounts]
        return ([_row(u, me) for u in accounts], COLUMNS, options, create_msg, edit_msg, clear_new, clear_reset,
                _locked_view(accounts), _locked_options(accounts), unlock_msg)

    @app.callback(
        Output("users-edit-role", "value"),
        Output("users-edit-active", "value"),
        Output("users-edit-email", "value"),
        Input("users-pick", "value"),
    )
    def load_account(pick):
        """Account picked -> its role, status and Google email in the form."""
        user = user_store().get(pick) if pick else None
        return (user.role, "on" if user.active else "off", user.email or "") if user else (None, "on", "")


ACTIONS = {"users-create": "create account", "users-save": "change account", "users-reset": "reset password", "users-delete": "delete account",
           "users-unlock": "unlock account"}


def _locked_options(accounts: Optional[list[User]] = None) -> list[dict]:
    """The locked accounts, for the Unlock picker."""
    accounts = user_store().all() if accounts is None else accounts
    return [{"label": f"{u.username} · {u.role_label} · locked {_when(u.locked_at)}", "value": u.id} for u in accounts if u.locked]


def _locked_view(accounts: Optional[list[User]] = None):
    """One card per locked account: when, which tool and data, the exact lines found, and what the person had asked."""
    locked = [u for u in (user_store().all() if accounts is None else accounts) if u.locked]
    if not locked:
        return callout("No accounts are locked. If the AI assistant ever reads text that tries to give it instructions, the account "
                       "using it is locked and the evidence appears here.", tone="good")
    return html.Div([_lock_card(u) for u in locked], className="stack-sm")


def _lock_card(user: User) -> html.Div:
    """The evidence for one lock (and any later attempts while it was locked)."""
    records = [user.lock_evidence or {}] + list((user.lock_evidence or {}).get("later", []))
    parts = [html.H3(f"{user.username} ({user.role_label}) · locked {_when(user.locked_at)}", className="guide-heading")]
    for n, ev in enumerate(records):
        if n:
            parts.append(html.P(f"A later attempt, {_when(ev.get('at'))}:", className="guide-text"))
        facts = [("What they asked", ev.get("request") or "—"), ("Tool", ev.get("tool") or "—"), ("Data it came from", ev.get("source") or "—"),
                 ("Chat", ev.get("chat") or "—")]
        parts.append(html.Dl([p for k, v in facts for p in (html.Dt(k), html.Dd(v))], className="facts"))
        parts.append(html.P("The exact text that tried to instruct the assistant:", className="guide-text"))
        parts.append(html.Ul([html.Li([html.Strong(f"{line.get('why', '')}: "), html.Code(line.get("line", ""), className="lock-line")])
                              for line in ev.get("lines") or []], className="guide-list"))
    return html.Div(parts, className="card lock-card")


class _Refused(UserError):
    """Not allowed for this administrator (logged as a security event), as opposed to a mistake in the form."""


def _role_card(role: str) -> html.Div:
    return html.Div(
        [html.Div(ROLE_LABELS[role], className=f"role-name role-{role}"), html.P(ROLE_HINTS[role], className="role-hint")],
        className="card role-card",
    )


def _google() -> bool:
    """Whether Google sign-in is configured (the email fields are only shown then)."""
    from flask import current_app

    return current_app.extensions["cx_settings"].google_configured


def _field(label: str, control) -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control])


def _row(user: User, me: Optional[User]) -> dict:
    return {
        "username": user.username + (" (you)" if me and user.id == me.id else ""),
        "display_name": user.display_name,
        "email": (user.email or "") + (" ✓" if user.google_linked else ""),
        "role": user.role_label,
        "status": "Locked (AI safeguard)" if user.locked else "Enabled" if user.active else "Disabled",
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
