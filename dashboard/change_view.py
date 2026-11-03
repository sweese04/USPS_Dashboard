"""Shared pieces of the pages that make and review change requests (Add data, Graph builder, Requests)."""
from __future__ import annotations

from typing import Optional

from dash import dcc, html

from dashboard import indicator_view as iv
from dashboard.auth import current_user
from dashboard.components import callout, panel
from dashboard.state import data_service
from models import changes
from models import indicators as ind
from models.repository import AnalyticsRepository, HdsFilters
from models.requests import Request, RequestError, can_review

PREVIEW_ROWS = 25


def problems_view(problems: list) -> html.Div:
    """Checks as a list; blocking ones first and marked."""
    items = [p if isinstance(p, dict) else {"message": p.message, "blocking": p.blocking} for p in problems]
    if not items:
        return callout("No problems found.", tone="good")
    items.sort(key=lambda p: not p["blocking"])
    return html.Ul(
        [html.Li([html.Span("Blocking" if p["blocking"] else "Check", className=f"problem-tag {'problem-block' if p['blocking'] else ''}"),
                  p["message"]], className="problem") for p in items[:40]]
        + ([html.Li(f"…and {len(items) - 40} more.", className="problem")] if len(items) > 40 else []),
        className="problem-list",
    )


def commit_panel(prefix: str, default_title: str = "", extra_buttons: Optional[list] = None) -> html.Section:
    """Request title and message, with Save draft and Submit for review. Ids: <prefix>-req-title, -req-message, -save, -submit, -result."""
    return panel(
        "Commit",
        html.Div(
            [
                html.Div([html.Label("Request title", className="field-label", htmlFor=f"{prefix}-req-title"),
                          dcc.Input(id=f"{prefix}-req-title", value=default_title, className="text-input", debounce=True)]),
                html.Div([html.Label("Message for the reviewer (optional)", className="field-label", htmlFor=f"{prefix}-req-message"),
                          dcc.Textarea(id=f"{prefix}-req-message", className="text-area", placeholder="Where the numbers come from, anything to check")]),
                html.Div(
                    [html.Button("Save draft", id=f"{prefix}-save", className="btn btn-ghost", n_clicks=0),
                     html.Button("Submit for review", id=f"{prefix}-submit", className="btn btn-primary", n_clicks=0), *(extra_buttons or [])],
                    className="filter-actions",
                ),
                html.P("Nothing changes for anyone until a reviewer (not you) approves it; then it's published as a new data version.",
                       className="guide-text"),
                dcc.Loading(html.Div(id=f"{prefix}-result"), type="dot", color="#22d3ee"),
            ],
            className="form-stack",
        ),
        subtitle="Saves your change as a request, like a commit waiting to be merged.",
    )


def save(repo: AnalyticsRepository, ops: list[dict], title: str, message: str, submit: bool) -> html.Div:
    """Check `ops` and store them as a request; returns what to show the author."""
    user = current_user()
    problems = changes.check(repo, ops)
    plain = [{"message": p.message, "blocking": p.blocking} for p in problems]
    try:
        request = data_service().requests.create(user, kind=changes.kind_of(ops) if ops else "data", title=title or "",
                                                 message=message or "", ops=ops, problems=plain, submit=submit)
    except RequestError as exc:
        return html.Div([callout(str(exc), tone="warn"), problems_view(problems)], className="stack-sm")
    done = "submitted for review" if request.status == "submitted" else "saved as a draft"
    return html.Div(
        [callout(f"Request #{request.id} {done}.", tone="good"),
         dcc.Link(f"Open request #{request.id} →", href=f"/requests?id={request.id}", className="text-link"),
         problems_view(problems) if problems else None],
        className="stack-sm",
    )


def op_view(repo: AnalyticsRepository, op: dict) -> html.Div:
    """One operation of a request, described, with a preview (the new table's cells, or the graph drawn on current data)."""
    body = [html.Div([html.Span(changes.OP_LABELS.get(op["op"], op["op"]), className="op-tag"), changes.describe(op)], className="op-line")]
    if op["op"] == "add_table":
        body.append(_table_preview(op))
    elif op["op"] == "put_indicator":
        try:
            indicator = ind.Indicator.from_dict(op["indicator"])
            view = iv.compute(repo, indicator, None, False, HdsFilters())
            body.append(dcc.Graph(figure=iv.figure(view), config={"displaylogo": False}, style={"height": "300px"}, className="graph"))
        except Exception as exc:  # a definition the current data can't draw; say so instead of failing the page
            body.append(callout(f"Can't draw a preview: {exc}", tone="warn"))
    return html.Div(body, className="op")


def _table_preview(op: dict) -> html.Div:
    cells = op["cells"]
    columns = list(dict.fromkeys(c["column_label"] for c in cells))
    rows = list(dict.fromkeys((c["row_group"] or "", c["row_label"]) for c in cells))
    value = {((c["row_group"] or "", c["row_label"]), c["column_label"]): c["raw_text"] for c in cells}
    head = html.Tr([html.Th("Group"), html.Th("Row")] + [html.Th(c) for c in columns])
    body = [html.Tr([html.Td(g), html.Td(r)] + [html.Td(value.get(((g, r), c), "")) for c in columns]) for g, r in rows[:PREVIEW_ROWS]]
    more = html.P(f"…and {len(rows) - PREVIEW_ROWS} more rows.", className="guide-text") if len(rows) > PREVIEW_ROWS else None
    meta = op["table"]
    facts = [("Edition", f"{op['report']['report_id']} ({op['report']['fiscal_year']})"), ("Units", meta["units"] or "—"), ("Notes", meta["notes"] or "—")]
    return html.Div(
        [html.Dl([part for k, v in facts for part in (html.Dt(k), html.Dd(v))], className="facts"),
         html.Div(html.Table([html.Thead(head), html.Tbody(body)], className="preview-table"), className="preview-scroll"), more],
        className="stack-sm",
    )


def request_summary(request: Request) -> list:
    """Title, status, author, reviewer and messages of a request, for the Requests page."""
    facts = [
        ("Status", request.status_label + (f" as data version {request.version}" if request.version else "")),
        ("Author", request.author),
        ("Submitted", (request.submitted_at or "not yet").replace("T", " ")[:16]),
    ]
    if request.reviewer:
        facts.append(("Reviewed by", request.reviewer))
    if request.review_comment:
        facts.append(("Review comment", request.review_comment))
    return [
        html.H2(f"#{request.id} · {request.title}", className="panel-title"),
        html.Dl([part for k, v in facts for part in (html.Dt(k), html.Dd(v))], className="facts"),
        html.P(request.message, className="guide-text") if request.message else None,
    ]


def review_note(request: Request) -> Optional[str]:
    """Why the current user can't review this request (None if they can)."""
    return can_review(current_user(), request)
