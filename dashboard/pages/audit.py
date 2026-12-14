"""Activity log: every sign-in, page visit, control used and change, for administrators to review.

Filter by person, kind of event, outcome and period, or search; export what's
shown as CSV; check that nobody has edited the log file; and see who is signed
in right now, ending any session that shouldn't be open. Administrators can end
the sessions of accounts they manage; only root can end administrators' and
root's. Reading, exporting and checking the log are logged too.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from dash import Dash, Input, Output, State, dcc, html, no_update

from auth.audit import CATEGORIES, OUTCOMES, Filters
from auth.users import ROLE_LABELS, assignable_roles
from dashboard.auth import audit, audit_log, current_user, user_store
from dashboard.components import SORT_TABLE, Subpage, about_card, callout, data_table, how_it_works, kpi_card, page_header, panel, subpages
from dashboard.state import as_text, bump

PATH = "/audit"
NAME = "Activity log"
ICON = "☷"
SECTION = "Administration"
PERMISSION = "audit"

PERIODS = {"1h": timedelta(hours=1), "24h": timedelta(days=1), "7d": timedelta(days=7), "30d": timedelta(days=30), "all": None}
PERIOD_OPTIONS = [{"label": "Last hour", "value": "1h"}, {"label": "Last 24 hours", "value": "24h"}, {"label": "Last 7 days", "value": "7d"},
                  {"label": "Last 30 days", "value": "30d"}, {"label": "Everything", "value": "all"}]
SHOWN = 2000  # rows in the table; the CSV export takes up to 50,000
COLUMNS = [
    {"name": "When", "id": "when"},
    {"name": "User", "id": "username"},
    {"name": "Role", "id": "role"},
    {"name": "Kind", "id": "kind"},
    {"name": "Action", "id": "action"},
    {"name": "On", "id": "target"},
    {"name": "Outcome", "id": "outcome"},
    {"name": "Address", "id": "ip"},
    {"name": "Session", "id": "session"},
    {"name": "Details", "id": "detail"},
]
SESSION_COLUMNS = [
    {"name": "User", "id": "username"},
    {"name": "Role", "id": "role"},
    {"name": "Signed in", "id": "created_at"},
    {"name": "Last active", "id": "last_seen"},
    {"name": "Ends", "id": "expires_at"},
    {"name": "Address", "id": "ip"},
    {"name": "Browser", "id": "user_agent"},
    {"name": "Session", "id": "ref"},
]
FLAGGED = [
    {"if": {"filter_query": '{outcome} = "denied"'}, "backgroundColor": "rgba(178, 34, 34, 0.08)"},
    {"if": {"filter_query": '{outcome} = "failed"'}, "backgroundColor": "rgba(196, 140, 30, 0.10)"},
]


def layout(tab: str = "", **_kwargs) -> html.Div:
    """Tabs: Events (KPIs, filters, the table), Signed in now, Log integrity & export, About."""
    events = data_table("audit-table", page_size=50)
    events.style_data_conditional = FLAGGED
    events.style_cell_conditional = [{"if": {"column_id": "detail"}, "maxWidth": "420px", "fontSize": "12px"}]
    events_tab = [
        html.Div(
            [
                kpi_card("audit-kpi-signins", "Sign-ins", "Successful sign-ins during the chosen period", icon="→", accent=0),
                kpi_card("audit-kpi-failed", "Failed sign-ins", "Wrong passwords and accounts locked after repeated attempts", icon="✕", accent=1),
                kpi_card("audit-kpi-denied", "Refused actions", "Times someone asked for something their role doesn't allow", icon="⊘", accent=2),
                kpi_card("audit-kpi-users", "Active people", "People who did anything at all during the period", icon="◉", accent=3),
            ],
            className="kpi-grid",
        ),
        panel(
            "Find activity",
            subtitle="Narrow the log by period, person, kind of activity and outcome, or search for an action, page, network address "
                     "or detail. The list refreshes itself every 30 seconds.",
            body=html.Div(
                [
                    html.Div(
                        [
                            _field("Period", dcc.Dropdown(id="audit-period", options=PERIOD_OPTIONS, value="24h", clearable=False)),
                            _field("Person", dcc.Dropdown(id="audit-user", placeholder="Everyone")),
                            _field("Kind", dcc.Dropdown(id="audit-category", options=[{"label": v, "value": k} for k, v in CATEGORIES.items()],
                                                        placeholder="Every kind")),
                            _field("Outcome", dcc.Dropdown(id="audit-outcome", options=[{"label": o.title(), "value": o} for o in OUTCOMES],
                                                           placeholder="Any outcome")),
                            _field("Search", dcc.Input(id="audit-search", className="text-input", debounce=True,
                                                       placeholder="Search for an action, page, address or detail")),
                        ],
                        className="audit-filters",
                    ),
                    html.Div([html.Button("Refresh", id="audit-refresh", className="btn btn-ghost", n_clicks=0)], className="filter-actions"),
                ],
                className="form-stack",
            ),
        ),
        panel("Events", html.Div([html.P(id="audit-count", className="guide-text"), events]),
              subtitle="The matching entries, newest first. Shaded rows were refused or failed."),
    ]
    sessions = [
        panel(
            "Signed in now",
            html.Div(
                [
                    data_table("audit-sessions"),
                    html.Div(
                        [
                            html.Div(_field("Session", dcc.Dropdown(id="audit-session-pick", placeholder="Pick a session to end")),
                                     className="audit-session-pick"),
                            dcc.ConfirmDialogProvider(html.Button("End session", className="btn btn-danger"), id="audit-end",
                                                      message="End this session? The person using that browser will be signed out on their next click."),
                        ],
                        className="filter-actions audit-session-actions",
                    ),
                    html.P("Ending a session signs that one browser out. Sessions also end on their own after a period without "
                           "activity, when the person signs out, and when their password is reset or their account is disabled. To "
                           "cut off someone's access completely, disable their account on the Users page.", className="guide-text"),
                    html.Div(id="audit-session-msg"),
                ],
                className="form-stack",
            ),
            subtitle="Everyone who is currently signed in, in every browser, with when they signed in and when they were last active.",
        ),
    ]
    integrity = [
        panel(
            "Log integrity and export",
            html.Div(
                [
                    html.P("Entries can't be quietly edited or deleted. Each one is sealed with a code that depends on every entry "
                           "before it, so changing, adding or removing any entry breaks the chain. The check tests the whole chain "
                           "from the beginning.", className="guide-text"),
                    html.P("Export saves the entries that match the filters on the Events tab (up to 50,000) as a spreadsheet file. "
                           "Values that a spreadsheet could run as formulas are made safe first.", className="guide-text"),
                    html.Div(
                        [
                            html.Button("Check the log hasn't been edited", id="audit-verify", className="btn btn-primary", n_clicks=0),
                            html.Button("Export CSV", id="audit-export", className="btn btn-ghost", n_clicks=0),
                        ],
                        className="filter-actions",
                    ),
                    html.Div(id="audit-msg"),
                ],
                className="form-stack",
            ),
        ),
    ]
    info = [
        how_it_works([
            ("Narrow down the events", [["Period: the last hour, 24 hours, 7 days, 30 days, or everything.",
                                         "Person: one account, or everyone.",
                                         "Kind: the kind of activity, such as sign-ins, data changes or security.",
                                         "Outcome: for example only refused or failed entries.",
                                         "Search: type part of an action, page, network address or detail and press Enter."],
                                        "The tiles at the top count sign-ins, failed sign-ins, refused actions and active people for "
                                        "the period you chose. Refresh re-reads the log."]),
            ("Read the events", ["Events lists the matching entries, newest first (the count above it says how many; the table shows the "
                                 "latest 2,000). Each entry shows when, who, what they did and to what, the outcome, and their network "
                                 "address. Refused or failed entries are shaded. " + SORT_TABLE]),
            ("See and end sessions", ["Signed in now lists everyone currently signed in, in every browser, with when they signed in and "
                                      "were last active. To sign someone out, pick the session, press End session and confirm."]),
            ("Check and export the log", [["Check the log hasn't been edited: tests the seal on every entry from the very first one and "
                                           "says whether the chain is unbroken.",
                                           "Export CSV: downloads the entries matching the filters on the Events tab (up to 50,000) as "
                                           "a spreadsheet file."]]),
        ], page="the Activity log"),
        about_card("About the Activity log", [
            "A permanent record of everything people do in the dashboard: every sign-in, page visit, control used and change, with "
            "the newest first.",
            "Use this page to answer questions such as who changed a value, who tried to open a page their role doesn't allow, or "
            "whether someone has been guessing passwords. Entries that were refused or failed are shaded so they stand out. The log "
            "records which control or file was used, but never the values people typed or their passwords.",
            "A copy of every entry is also written to a text file on the server (logs/audit.log), so the record survives even if "
            "this database is damaged.",
        ]),
    ]
    return html.Div(
        [
            page_header(NAME, "A permanent record of every sign-in, page visit, control used and change.", eyebrow="Administration"),
            dcc.Store(id="audit-changed", data=0),
            dcc.Interval(id="audit-poll", interval=30_000),
            dcc.Download(id="audit-download"),
            subpages("audit", [
                Subpage("events", "Events", events_tab),
                Subpage("sessions", "Signed in now", sessions),
                Subpage("integrity", "Log integrity & export", integrity),
                Subpage("about", "About", info),
            ], tab),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for the event list, export, the integrity check and ending sessions."""
    filters = [State("audit-period", "value"), State("audit-user", "value"), State("audit-category", "value"),
               State("audit-outcome", "value"), State("audit-search", "value")]

    @app.callback(
        Output("audit-table", "data"),
        Output("audit-table", "columns"),
        Output("audit-count", "children"),
        Output("audit-user", "options"),
        Output("audit-kpi-signins-value", "children"),
        Output("audit-kpi-failed-value", "children"),
        Output("audit-kpi-denied-value", "children"),
        Output("audit-kpi-users-value", "children"),
        Input("audit-refresh", "n_clicks"),
        Input("audit-poll", "n_intervals"),
        Input("audit-changed", "data"),
        Input("audit-period", "value"),
        Input("audit-user", "value"),
        Input("audit-category", "value"),
        Input("audit-outcome", "value"),
        Input("audit-search", "value"),
    )
    def load(_n, _poll, _changed, period, user, category, outcome, text):
        """Filters, refresh or the 30 s poll -> matching events and the period's KPIs."""
        log = audit_log()
        rows = log.query(_filters(period, user, category, outcome, text, SHOWN))
        stats = log.stats(_since(period if isinstance(period, str) else None) or "")
        count = f"{len(rows):,} event{'s' if len(rows) != 1 else ''}" + (f" (the newest {SHOWN:,}; export for more)" if len(rows) >= SHOWN else "")
        users = [{"label": u, "value": u} for u in log.usernames()]
        return ([_row(r) for r in rows], COLUMNS, count, users,
                f"{stats['sign_ins']:,}", f"{stats['failed_sign_ins']:,}", f"{stats['denied']:,}", f"{stats['active_users']:,}")

    @app.callback(
        Output("audit-download", "data"),
        Output("audit-msg", "children", allow_duplicate=True),
        Input("audit-export", "n_clicks"),
        *filters,
        prevent_initial_call=True,
    )
    def export(n, period, user, category, outcome, text):
        """Export CSV -> the matching events (up to 50,000) as a download, formula-safe."""
        if not n:
            return no_update, no_update
        rows = audit_log().query(_filters(period, user, category, outcome, text, 50_000))
        out = io.StringIO()
        fields = ["id", "at", "username", "role", "category", "action", "target", "outcome", "ip", "user_agent", "session", "detail", "hash"]
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
        audit("export activity log", category="security", detail={"rows": len(rows), "period": period, "user": user, "kind": category,
                                                                    "outcome": outcome, "search": text})
        name = f"activity-log-{datetime.now():%Y%m%d-%H%M}.csv"
        return dcc.send_string(out.getvalue(), name), callout(f"Exported {len(rows):,} events to {name}. Check your browser's downloads.", tone="good")

    @app.callback(
        Output("audit-msg", "children", allow_duplicate=True),
        Input("audit-verify", "n_clicks"),
        prevent_initial_call=True,
    )
    def verify(n):
        """Check button -> walk the HMAC chain and say whether any entry was changed, added or removed."""
        if not n:
            return no_update
        intact, checked, bad = audit_log().verify()
        audit("check activity log", category="security", outcome="ok" if intact else "failed", detail={"entries": checked, "first_bad": bad})
        if intact:
            return callout(f"All {checked:,} entries check out: none has been changed, added or removed since it was written.", tone="good")
        return callout(f"Entry {bad} doesn't match its seal, which means the log file was changed at or before that entry (the "
                       f"{checked:,} entries before it are intact). Compare it with the text copy of the log (logs/audit.log, or AUDIT_TEXT_LOG) and "
                       "report it to whoever looks after the dashboard's security.", tone="warn")

    @app.callback(
        Output("audit-sessions", "data"),
        Output("audit-sessions", "columns"),
        Output("audit-session-pick", "options"),
        Input("audit-changed", "data"),
        Input("audit-poll", "n_intervals"),
    )
    def sessions(_changed, _poll):
        """Open sessions, and the ones this administrator may end."""
        live = user_store().sessions()
        me, mine = current_user(), _session_ref()
        allowed = set(assignable_roles(me))
        rows = [{"username": s.username + (" (this browser)" if s.ref == mine else ""), "role": ROLE_LABELS.get(s.role, s.role),
                 "created_at": _when(s.created_at), "last_seen": _when(s.last_seen), "expires_at": _when(s.expires_at), "ip": s.ip,
                 "user_agent": _browser(s.user_agent), "ref": s.ref} for s in live]
        options = [{"label": f"{s.username} · {s.ip or 'unknown address'} · since {_when(s.created_at)}", "value": s.ref}
                   for s in live if s.role in allowed and s.ref != mine]
        return rows, SESSION_COLUMNS, options

    @app.callback(
        Output("audit-session-msg", "children"),
        Output("audit-changed", "data"),
        Input("audit-end", "submit_n_clicks"),
        State("audit-session-pick", "value"),
        State("audit-changed", "data"),
        prevent_initial_call=True,
    )
    def end_session(n, ref, changed):
        """End session -> end the picked session, if this administrator manages that account's role."""
        if not n or not ref:
            return callout("Please pick a session from the list first.", tone="warn") if n else no_update, no_update
        store, me = user_store(), current_user()
        target = next((s for s in store.sessions() if s.ref == ref), None)
        if target is None:
            return callout("That session has already ended, so there is nothing to do.", tone="info"), bump(changed)
        if target.role not in assignable_roles(me) or ref == _session_ref():
            audit("end session", category="security", target=target.username, outcome="denied", detail={"session": ref, "role": target.role})
            return callout("Only root can end administrator and root sessions. To end your own session, use Sign out in the account menu.", tone="warn"), no_update
        store.end_session(target.id, f"ended by {me.username}")
        audit("end session", category="admin", target=target.username, detail={"session": ref, "ip": target.ip})
        return callout(f"Ended {target.username}'s session. That browser will be signed out on its next click.", tone="good"), bump(changed)


def _filters(period, user, category, outcome, text, limit) -> Filters:
    """The log filters from the page's controls (each from the browser: anything of the wrong type means "any")."""
    return Filters(since=_since(period if isinstance(period, str) else None), username=as_text(user, 64) or None,
                   category=as_text(category, 32) or None, outcome=as_text(outcome, 32) or None,
                   text=as_text(text).strip()[:100] or None, limit=limit)  # the limit is the page's own


def _since(period: Optional[str]) -> Optional[str]:
    span = PERIODS.get(period or "24h", PERIODS["24h"])
    return (datetime.now(timezone.utc) - span).isoformat(timespec="milliseconds") if span else None


def _session_ref() -> str:
    """The current request's own session reference (set by dashboard/auth.py), so nobody ends their own session from here."""
    from flask import g

    return g.get("session_ref", "")


def _row(r: dict) -> dict:
    """One activity-log entry as a table row: role and kind in words, an empty detail shown as blank."""
    return {
        "when": _when(r["at"], seconds=True), "username": r["username"], "role": ROLE_LABELS.get(r["role"], r["role"]),
        "kind": CATEGORIES.get(r["category"], r["category"]), "action": r["action"], "target": r["target"], "outcome": r["outcome"],
        "ip": r["ip"], "session": r["session"], "detail": "" if r["detail"] == "{}" else r["detail"],
    }


def _cell(value) -> str:
    """CSV cells that a spreadsheet won't run as a formula (=, +, -, @ at the start)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _when(stamp: Optional[str], seconds: bool = False) -> str:
    if not stamp:
        return ""
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
    except ValueError:
        return stamp


def _browser(agent: str) -> str:
    for name in ("Edg/", "Chrome/", "Firefox/", "Safari/"):
        if name in agent:
            return {"Edg/": "Edge", "Chrome/": "Chrome", "Firefox/": "Firefox", "Safari/": "Safari"}[name] + (" · Windows" if "Windows" in agent else
                                                                                                             " · Mac" if "Mac OS" in agent else "")
    return agent[:40] or "unknown"


def _field(label: str, control) -> html.Div:
    return html.Div([html.Label(label, className="field-label"), control])
