"""Requests: change requests waiting for review, your own, and every past one.

Authors submit, withdraw or delete their requests here. Reviewers approve or
reject other people's; approving publishes the change as a new data version.
"""
from __future__ import annotations

from typing import Optional

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

from dashboard import change_view as cv
from dashboard.auth import current_user
from dashboard.components import SORT_TABLE, SUBPAGE_TAB, Subpage, about_card, callout, data_table, how_it_works, page_header, panel, subpages
from dashboard.state import data_service
from models.publishing import PublishError
from models.requests import RequestError

PATH = "/requests"
NAME = "Requests"
ICON = "⇄"
SECTION = "Data changes"
PERMISSION = "contribute"

VIEWS = [{"label": html.Span(text), "value": value} for text, value in (("Waiting for my review", "review"), ("My requests", "mine"), ("All requests", "all"))]
COLUMNS = [
    {"name": "#", "id": "id", "type": "numeric"},
    {"name": "Title", "id": "title"},
    {"name": "Kind", "id": "kind"},
    {"name": "Author", "id": "author"},
    {"name": "Status", "id": "status"},
    {"name": "Updated", "id": "updated"},
]


def layout(id: Optional[str] = None, tab: str = "", **_kwargs) -> html.Div:  # noqa: A002  (?id= in the URL)
    """Tabs: To review (reviewers), My requests, All requests, About. The three list tabs share one list and detail below
    them (they set `req-view`, which the list follows); it's hidden only while About is open (assets/subpages.css)."""
    user = current_user()
    reviewer = bool(user and user.can("review"))
    try:
        selected = int(id) if id else None
    except ValueError:
        selected = None
    views = (["review"] if reviewer else []) + ["mine", "all"]
    view = tab if tab in views else "all" if selected else "review" if reviewer else "mine"
    marker = [html.Div(className="req-view-marker")]
    info = [
        html.Div([
            how_it_works([
                ("Pick a list", [["To review (reviewers): requests submitted by other people that are waiting for a decision. The number "
                                  "on the tab is how many.",
                                  "My requests: everything you've written, drafts included. Its number counts your drafts and requests still waiting.",
                                  "All requests: everyone's, past and present."],
                                 "Each list shows the request's number, title, kind, author, status and when it last changed. " + SORT_TABLE]),
                ("Open a request", ["Click a row to open the request underneath:",
                                    ["its number and title, status, author, when it was submitted, and the reviewer and their comment "
                                     "once it's decided;",
                                     "the author's message;",
                                     "What would change: each change with a preview, such as the new table's cells, the graph drawn on "
                                     "current data, or a report's tables with links to the pages they're on;",
                                     "Automatic checks: anything that looks wrong, with problems that block approval marked."]]),
                ("Act on your own request", [["Submit for review (a draft): sends it to the reviewers.",
                                              "Withdraw to draft (while it's waiting): takes it back so you can change it.",
                                              "Delete (a draft or a rejected request): asks you to confirm, then deletes it."],
                                             "To change what a request does, make the change again on Add data or the Graph builder."]),
                ("Review someone else's (reviewers)", ["Read What would change and the checks, then:",
                                                       ["Approve and publish: the change is published as a new version of the data "
                                                        "straight away, for everyone. A comment is optional.",
                                                        "Reject: write a Review comment saying what to fix (required), then press "
                                                        "Reject. The author sees it on their request."],
                                                       "You can't review your own requests; a note under the buttons explains when "
                                                       "you can't act on one. Approved changes can be undone from Data versions."]),
                ("Where requests come from", ["Add data, the Graph builder, the AI assistant and Report Library extractions all make "
                                              "requests. A link to a request (for example from a message) opens it here directly."]),
            ], page="Requests"),
            about_card("About Requests", [
                "Every proposed change to the data and to the Topics graphs, from first draft to final decision.",
                "Changes made on the Add data and Graph builder pages (or by the AI assistant) arrive here as requests. Each one "
                "shows exactly what would change, a preview, and the results of the automatic checks. A reviewer who isn't the "
                "request's author then approves it, which publishes it as a new version of the data, or rejects it with a comment "
                "explaining what to fix.",
                "Requiring a second person to approve every change protects the data from honest mistakes as well as from "
                "unreviewed edits. Authors can withdraw a request that is waiting for review, and can delete their drafts and "
                "rejected requests.",
                "To review lists the submitted requests you are allowed to review, which normally excludes your own. My requests "
                "lists everything you wrote; All requests lists everyone's.",
            ]),
        ], className="req-about"),
    ]
    shared = html.Div(
        [
            panel(
                "Requests",
                html.Div(
                    [html.Div(dcc.RadioItems(id="req-view", options=VIEWS, value=view, inline=True), hidden=True),
                     data_table("req-table", page_size=20)],
                    className="stack-sm",
                ),
                subtitle="Select a row to open it below.",
            ),
            html.Section(
                [
                    html.Div(id="req-detail", className="stack-sm"),
                    html.Div(
                        [
                            html.Div([html.Label("Review comment", className="field-label", htmlFor="req-comment"),
                                      dcc.Textarea(id="req-comment", className="text-area", placeholder="Explain your decision. A comment is required when rejecting, so the author knows what to fix, and optional when approving.")],
                                     id="req-comment-wrap", hidden=True),
                            html.Div(
                                [
                                    html.Button("Approve and publish", id="req-approve", className="btn btn-primary", n_clicks=0, hidden=True),
                                    html.Button("Reject", id="req-reject", className="btn btn-danger", n_clicks=0, hidden=True),
                                    html.Button("Submit for review", id="req-submit", className="btn btn-primary", n_clicks=0, hidden=True),
                                    html.Button("Withdraw to draft", id="req-withdraw", className="btn btn-ghost", n_clicks=0, hidden=True),
                                    dcc.ConfirmDialogProvider(html.Button("Delete", id="req-delete-btn", className="btn btn-danger", hidden=True),
                                                              id="req-delete", message="Delete this request permanently? This can't be undone."),
                                ],
                                className="filter-actions",
                            ),
                            html.P(id="req-note", className="guide-text"),
                            dcc.Loading(html.Div(id="req-msg"), type="dot", color="#22d3ee"),
                        ],
                        className="form-stack",
                    ),
                ],
                className="card panel stack-sm",
            ),
        ],
        className="req-shared stack",
    )
    return html.Div(
        [
            page_header(NAME, "Every proposed change to the data and the Topics graphs, from first draft to final decision.",
                        eyebrow="Data changes"),
            dcc.Store(id="req-selected", data=selected),
            dcc.Store(id="req-changed", data=0),
            # Non-reviewers have no To review tab; its badge still exists (hidden) so the counts callback always has its outputs.
            None if reviewer else html.Span(id="req-badge-review", hidden=True),
            html.Div(
                [
                    subpages("requests", [
                        Subpage("review", "To review", marker, badge="req-badge-review") if reviewer else None,
                        Subpage("mine", "My requests", marker, badge="req-badge-mine"),
                        Subpage("all", "All requests", marker),
                        Subpage("about", "About", info),
                    ], tab if tab in (*views, "about") else view),
                    shared,
                ],
                className="req-tabs stack",
            ),
        ],
        className="stack",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for the list, selection, the detail view and the review actions."""
    @app.callback(
        Output("req-view", "value"),
        Input({"type": SUBPAGE_TAB, "group": "requests", "tab": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def pick_view(_clicks):
        """To review / My requests / All requests tab -> which requests the list shows (About leaves it as it was)."""
        picked = ctx.triggered_id.get("tab") if isinstance(ctx.triggered_id, dict) else None
        return picked if picked in ("review", "mine", "all") and ctx.triggered and ctx.triggered[0]["value"] else no_update

    @app.callback(
        Output("req-badge-review", "children"),
        Output("req-badge-mine", "children"),
        Input("req-changed", "data"),
    )
    def counts(_changed):
        """Any change -> how many requests wait for this user's review, and how many of their own are still open."""
        store, user = data_service().requests, current_user()
        waiting = sum(1 for r in store.list(status="submitted") if cv.review_note(r) is None) if user.can("review") else 0
        open_mine = sum(1 for r in store.list(author_id=user.id) if r.status in ("draft", "submitted"))
        return (str(waiting) if waiting else ""), (str(open_mine) if open_mine else "")

    @app.callback(
        Output("req-table", "data"),
        Output("req-table", "columns"),
        Input("req-view", "value"),
        Input("req-changed", "data"),
    )
    def load_table(view, _changed):
        """View tab or a change -> the requests in that view."""
        store, user = data_service().requests, current_user()
        if view == "review":
            rows = [r for r in store.list(status="submitted") if cv.review_note(r) is None]
        elif view == "mine":
            rows = store.list(author_id=user.id)
        else:
            rows = store.list()
        return [{"id": r.id, "title": r.title, "kind": r.kind, "author": r.author, "status": r.status_label,
                 "updated": r.updated_at.replace("T", " ")[:16]} for r in rows], COLUMNS

    @app.callback(
        Output("req-selected", "data"),
        Input("req-table", "active_cell"),
        State("req-table", "derived_viewport_data"),
        prevent_initial_call=True,
    )
    def select(active, rows):
        """Row clicked -> select that request."""
        if not active or not rows or active["row"] >= len(rows):
            return no_update
        return rows[active["row"]]["id"]

    @app.callback(
        Output("req-detail", "children"),
        Output("req-approve", "hidden"),
        Output("req-reject", "hidden"),
        Output("req-comment-wrap", "hidden"),
        Output("req-submit", "hidden"),
        Output("req-withdraw", "hidden"),
        Output("req-delete-btn", "hidden"),
        Output("req-note", "children"),
        Input("req-selected", "data"),
        Input("req-changed", "data"),
    )
    def show(selected, _changed):
        """Selected request -> its details, and which action buttons this user gets."""
        request, user = data_service().requests.get(selected), current_user()
        if request is None:
            return callout("Select a request in the list above to see its changes, its checks and what you can do with it.", tone="info"), True, True, True, True, True, True, ""
        mine = request.author_id == user.id
        note = cv.review_note(request)
        can_review = note is None
        detail = [
            *cv.request_summary(request),
            html.H3("What would change", className="subhead"),
            *[cv.op_view(repo, op) for op in request.ops],
            html.H3("Automatic checks", className="subhead"),
            cv.problems_view(request.problems),
        ]
        if request.status == "submitted" and not can_review and user.can("review"):
            hint = note
        elif request.status == "submitted" and mine:
            hint = "This request is waiting for a reviewer. If you need to change it, withdraw it to turn it back into a draft."
        elif can_review and mine:
            hint = ("This is your own request. As the root account you are allowed to approve it, but it is better practice to let "
                    "another reviewer check it.")
        else:
            hint = ""
        return (detail, not can_review, not can_review, not can_review, not (mine and request.status == "draft"),
                not (mine and request.status == "submitted"), not (mine and request.status in ("draft", "rejected")), hint)

    @app.callback(
        Output("req-msg", "children"),
        Output("req-changed", "data"),
        Output("req-comment", "value"),
        Input("req-approve", "n_clicks"),
        Input("req-reject", "n_clicks"),
        Input("req-submit", "n_clicks"),
        Input("req-withdraw", "n_clicks"),
        Input("req-delete", "submit_n_clicks"),
        State("req-selected", "data"),
        State("req-comment", "value"),
        State("req-changed", "data"),
        prevent_initial_call=True,
    )
    def act(approve_n, reject_n, submit_n, withdraw_n, delete_n, selected, comment, changed):
        """Approve / Reject / Submit / Withdraw / Delete -> do it (the stores re-check every permission)."""
        clicks = {"req-approve": approve_n, "req-reject": reject_n, "req-submit": submit_n, "req-withdraw": withdraw_n, "req-delete": delete_n}
        action = ctx.triggered_id if clicks.get(ctx.triggered_id) else None
        if not action or not selected:
            return no_update, no_update, no_update
        data, user = data_service(), current_user()
        try:
            if action == "req-approve":
                request = data.approve(selected, user, comment or "")
                msg = callout(f"Approved and published as data version {request.version}. Everyone will see the change the next time their page refreshes.", tone="good")
            elif action == "req-reject":
                data.reject(selected, user, comment or "")
                msg = callout("The request has been rejected. The author can see your comment and can write a new request with the fixes.", tone="good")
            elif action == "req-submit":
                data.requests.submit(selected, user)
                msg = callout("Submitted for review. A reviewer other than you will look at it next.", tone="good")
            elif action == "req-withdraw":
                data.requests.withdraw(selected, user)
                msg = callout("Withdrawn. The request is a draft again, and reviewers won't act on it until you submit it.", tone="good")
            else:
                data.requests.delete(selected, user)
                msg = callout("The request has been deleted.", tone="good")
        except (RequestError, PublishError) as exc:
            return callout(str(exc), tone="warn"), (changed or 0) + 1, no_update
        return msg, (changed or 0) + 1, ""
