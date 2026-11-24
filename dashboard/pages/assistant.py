"""AI assistant: a chat where you give the AI a task and it works through it with the dashboard's tools.

Attach a spreadsheet and ask it to chart it, find and compare published tables,
or draft a new table or Topics graph. Each step it takes (reading a file,
searching tables, drawing a chart, saving a draft) shows up in the chat as it
happens, like a command-line agent. Drafts still go through review; the
assistant can't publish anything.

The conversation is kept for the browser tab (session storage); attached files
are kept per user and chat under uploads/assistant/.
"""
from __future__ import annotations

import base64
import re
import hashlib
import uuid
from datetime import datetime

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update

from ai import agent, guard, providers
from dashboard import assistant as tools
from dashboard.auth import audit, audit_log, current_origin, current_user, user_store
from dashboard.components import brand_logo, callout
from dashboard.state import current_repo, data_service, library, uploads_dir

PATH = "/assistant"
NAME = "AI assistant"
ICON = "✉"
SECTION = "AI"
PERMISSION = "ai"

POLL_MS = 1000
# Addresses served by Flask rather than Dash: a report PDF (dashboard.sources_view.pdf_href) or a My files download. Links come
# back from the browser's session storage with the conversation, so only exactly these shapes become plain links (a new tab);
# anything else must be an in-app path, followed with dcc.Link.
PDF_LINK = re.compile(r"/source-pdf/[A-Za-z0-9_.-]{1,64}(\?download=1)?(#page=\d{1,5})?|/files/item/\d{1,12}/download(\?inline=1)?"
                      r"|/viewer\?(doc=[A-Za-z0-9_.-]{1,64}|file=\d{1,12}|pub=\d{1,12})(&page=\d{1,5})?")
MAX_UPLOAD = 20 * 1024 * 1024


def layout(**_kwargs) -> html.Div:
    """The chat: header with the model's status, the message log, and the compose box with attachments."""
    status = providers.get_provider().status()
    return html.Div(
        [
            dcc.Store(id="ai-chat", storage_type="session"),          # chat id
            dcc.Store(id="ai-messages", storage_type="session", data=[]),
            dcc.Store(id="ai-pending", storage_type="session", data=[]),  # files attached since the last message
            dcc.Store(id="ai-run"),
            dcc.Store(id="ai-live"),
            dcc.Interval(id="ai-poll", interval=POLL_MS, disabled=True),
            html.Div(
                [
                    html.Div([html.Div("AI", className="page-eyebrow"), html.H1(NAME, className="page-title")], className="page-header"),
                    html.Div(
                        [html.Span(status.message, className=f"ai-model {'ai-model-ok' if status.ready else 'ai-model-off'}"),
                         html.Button("New chat", id="ai-new", className="btn btn-ghost", n_clicks=0)],
                        className="ai-head-actions",
                    ),
                ],
                className="ai-head",
            ),
            html.Div(id="ai-log", className="ai-log", role="log", **{"aria-live": "polite"}),
            html.Div(
                [
                    html.Div(id="ai-chips", className="ai-chips"),
                    html.Div(
                        [
                            dcc.Upload(html.Button("📎", className="ai-attach", title="Attach CSV or Excel files for the assistant to work with", type="button",
                                                   **{"aria-label": "Attach files"}),
                                       id="ai-upload", multiple=True, max_size=MAX_UPLOAD, accept=".csv,.txt,.tsv,.xlsx,.xlsm"),
                            dcc.Textarea(id="ai-input", className="ai-input", placeholder="Describe what you'd like the assistant to do…  (press Enter to send, or Shift+Enter for a new line)",
                                         disabled=not status.ready),
                            html.Button("Send", id="ai-send", className="btn btn-primary ai-send", n_clicks=0, disabled=not status.ready),
                        ],
                        className="ai-compose-row",
                    ),
                    html.Div(id="ai-note", className="chat-note",
                             children="Charts the assistant makes appear in the conversation. The assistant can only do what your own account "
                                      "is allowed to do, and any data change it drafts is saved as a request on the Requests page; nothing is "
                                      "published until you submit it and a reviewer approves it. Always check its numbers against the data."
                             if status.ready else f"The AI model isn't available right now: {status.message}"),
                ],
                className="ai-compose card",
            ),
        ],
        className="ai-page",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for attaching files, sending a task, polling the run, rendering the log and starting a new chat."""
    @app.callback(
        Output("ai-chat", "data", allow_duplicate=True),
        Output("ai-pending", "data", allow_duplicate=True),
        Output("ai-note", "children", allow_duplicate=True),
        Input("ai-upload", "contents"),
        State("ai-upload", "filename"),
        State("ai-chat", "data"),
        State("ai-pending", "data"),
        prevent_initial_call=True,
    )
    def attach(contents, names, chat_id, pending):
        """Files attached -> saved into this user's chat folder (type- and size-checked on the server)."""
        if not contents:
            return no_update, no_update, no_update
        chat_id = chat_id or uuid.uuid4().hex
        folder = tools.chat_folder(uploads_dir(), current_user(), chat_id)
        folder.mkdir(parents=True, exist_ok=True)
        saved, refused = list(pending or []), []
        for content, name in zip(contents, names or []):
            name = tools.safe_name(name)
            data = _decode(content) if name.lower().endswith(tools.ALLOWED_SUFFIXES) else b""
            if not data or len(data) > MAX_UPLOAD:  # the widget's limit only runs in the browser
                refused.append(name)
                audit("attach file", category="ai", target=name, outcome="denied", detail={"chat": chat_id, "bytes": len(data)})
                continue
            (folder / name).write_bytes(data)
            audit("attach file", category="ai", target=name, detail={"chat": chat_id, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            if name not in saved:
                saved.append(name)
        note = f"Only CSV and Excel files up to {MAX_UPLOAD // 2**20} MB can be attached, so these were skipped: {', '.join(refused)}." if refused else no_update
        return chat_id, saved, note

    @app.callback(Output("ai-chips", "children"), Input("ai-pending", "data"))
    def chips(pending):
        """Pending attachments -> chips above the input."""
        return [html.Span(["📄 ", name], className="ai-chip") for name in pending or []]

    @app.callback(
        Output("ai-messages", "data", allow_duplicate=True),
        Output("ai-chat", "data", allow_duplicate=True),
        Output("ai-pending", "data", allow_duplicate=True),
        Output("ai-input", "value"),
        Output("ai-run", "data"),
        Output("ai-live", "data", allow_duplicate=True),
        Output("ai-poll", "disabled", allow_duplicate=True),
        Input("ai-send", "n_clicks"),
        State("ai-input", "value"),
        State("ai-messages", "data"),
        State("ai-chat", "data"),
        State("ai-pending", "data"),
        State("ai-run", "data"),
        prevent_initial_call=True,
    )
    def send(n, text, messages, chat_id, pending, running):
        """Send -> start an agent run in the background as this user, and start polling it."""
        text = (text or "").strip()
        if not n or not text or (running and agent.get(running) and not agent.get(running).done):
            return (no_update,) * 7
        provider = providers.get_provider()
        user = current_user()
        chat_id = chat_id or uuid.uuid4().hex
        messages = list(messages or [])
        status = provider.status()
        user_msg = {"role": "user", "text": text, "files": list(pending or []), "at": datetime.now().strftime("%H:%M")}
        if not status.ready:
            return (messages + [user_msg, {"role": "assistant", "text": "", "error": status.message, "steps": []}],
                    chat_id, [], "", None, None, True)
        context = tools.Context(user=user, repo=current_repo(), data=data_service(), folder=tools.chat_folder(uploads_dir(), user, chat_id),
                                audit=audit_log(), origin=current_origin(), library=library(),
                                # What the tools may change is decided from the user's own words here, never by the model.
                                intent=guard.Intent.from_messages(text, messages or []),
                                shown=tools.COMPACT_SHOWN if provider.compact else tools.FULL_SHOWN,
                                users=user_store())  # a prompt injection locks this account (assistant._screened)
        audit("ask the assistant", category="ai", target=chat_id, detail={"prompt": text[:2000], "files": list(pending or []), "model": provider.description})
        toolset = tools.build_tools(context)
        run = agent.Run(provider, toolset, tools.system_prompt(context, toolset), messages,
                        text + (f"\n(Just attached: {', '.join(pending)})" if pending else ""), owner=user.id,
                        max_steps=agent.max_steps_from_env(), fence_id=context.fence_id)
        run_id = agent.start(run)
        return messages + [user_msg], chat_id, [], "", run_id, {"steps": [], "running": True}, False

    @app.callback(
        Output("ai-messages", "data", allow_duplicate=True),
        Output("ai-live", "data", allow_duplicate=True),
        Output("ai-poll", "disabled", allow_duplicate=True),
        Output("ai-run", "data", allow_duplicate=True),
        Input("ai-poll", "n_intervals"),
        State("ai-run", "data"),
        State("ai-messages", "data"),
        prevent_initial_call=True,
    )
    def poll(_n, run_id, messages):
        """Every second while a run is going -> its steps so far; when done, the reply joins the conversation."""
        run = agent.get(run_id)
        if run is None or run.owner != current_user().id:
            return no_update, None, True, None
        events, done = run.snapshot()
        steps = [_step(e) for e in events if e.kind == "step"]
        if not done:
            return no_update, {"steps": steps, "running": True}, False, no_update
        final = next((e for e in reversed(events) if e.kind in ("reply", "error")), None)
        reply = {"role": "assistant", "steps": steps, "text": final.text if final and final.kind == "reply" else "",
                 "error": final.text if final and final.kind == "error" else None, "at": datetime.now().strftime("%H:%M")}
        return list(messages or []) + [reply], None, True, None

    @app.callback(
        Output("ai-log", "children"),
        Input("ai-messages", "data"),
        Input("ai-live", "data"),
    )
    def render(messages, live):
        """Messages (and the live run) -> the chat log."""
        items = [_render(m) for m in messages or []]
        if live and live.get("running"):
            items.append(_render({"role": "assistant", "steps": live.get("steps", []), "text": ""}, working=True))
        if not items:
            items = [_welcome()]
        return items

    @app.callback(
        Output("ai-messages", "data", allow_duplicate=True),
        Output("ai-chat", "data", allow_duplicate=True),
        Output("ai-pending", "data", allow_duplicate=True),
        Output("ai-live", "data", allow_duplicate=True),
        Output("ai-poll", "disabled", allow_duplicate=True),
        Output("ai-run", "data", allow_duplicate=True),
        Input("ai-new", "n_clicks"),
        prevent_initial_call=True,
    )
    def new_chat(n):
        """New chat -> clear the conversation and attachments."""
        if not n:
            return (no_update,) * 6
        return [], None, [], None, True, None


def _decode(content: str) -> bytes:
    """A dcc.Upload data URL's bytes; empty (refused by the caller) if it's malformed."""
    try:
        return base64.b64decode(content.split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        return b""


def _step(event: agent.Event) -> dict:
    return {"tool": event.tool, "args": event.args, "summary": event.summary, "charts": event.charts, "links": event.links}


TOOL_ICONS = {"read_file": "📄", "list_files": "📁", "search_tables": "🔎", "table_details": "📋", "get_values": "🔢", "chart_data": "📈",
              "chart_file": "📈", "suggest_matches": "🧩", "list_graphs": "🗂", "draft_graph": "📝", "draft_table": "📝",
              "table_cells": "🔢", "graph_values": "🔢", "show_graph": "📈", "forecast": "✦", "track_category": "📊", "data_quality": "◎",
              "list_my_files": "🗀", "save_chart": "🗀", "open_my_file": "🗀", "build_report": "⎙", "remove_graph": "📝",
              "draft_typed_table": "📝", "add_year": "📝", "correct_cells": "📝", "my_requests": "⇄", "submit_request": "⇄",
              "withdraw_request": "⇄", "delete_request": "⇄"}


def _render(m: dict, working: bool = False) -> html.Div:
    if m.get("role") == "user":
        files = [html.Span(["📄 ", f], className="ai-chip") for f in m.get("files") or []]
        return html.Div(html.Div([html.Div(files, className="ai-chips") if files else None, html.Div(m.get("text", ""), className="chat-text")],
                                 className="ai-bubble ai-bubble-user"), className="ai-row ai-row-user")
    parts = []
    for s in m.get("steps") or []:
        parts.append(html.Div([html.Span(TOOL_ICONS.get(s["tool"], "⚙"), className="ai-step-icon", **{"aria-hidden": "true"}),
                               html.Span(s["tool"].replace("_", " "), className="ai-step-tool"), html.Span(s.get("summary", ""), className="ai-step-text")],
                              className="ai-step"))
        for fig in s.get("charts") or []:
            parts.append(dcc.Graph(figure=fig, config={"displaylogo": False, "responsive": True}, className="graph ai-chart", style={"height": "340px"}))
        for link in s.get("links") or []:
            href, label = str(link.get("href", "")), str(link.get("label", ""))
            if PDF_LINK.fullmatch(href):  # a report PDF: a new tab, not in-app navigation
                parts.append(html.A(label + " ↗", href=href, target="_blank", rel="noopener", className="ai-link"))
            elif href.startswith("/") and not href.startswith("//"):
                parts.append(dcc.Link(label + " →", href=href, className="ai-link"))
    if working:
        parts.append(html.Div([html.Span(className="chat-dot"), html.Span(className="chat-dot"), html.Span(className="chat-dot"),
                               html.Span("Working…", className="ai-working-text")], className="ai-working"))
    if m.get("text"):
        parts.append(dcc.Markdown(m["text"], className="chat-text chat-markdown"))
    if m.get("error"):
        parts.append(callout(m["error"], tone="warn"))
    return html.Div(html.Div([brand_logo("ai-avatar"), html.Div(parts, className="ai-body")],
                             className="ai-bubble ai-bubble-assistant"), className="ai-row")


def _welcome() -> html.Div:
    tips = tools.welcome_tips(current_user())
    return html.Div(
        [
            brand_logo("ai-welcome-mark"),
            html.H2("What should we work on?", className="ai-welcome-title"),
            html.P("The assistant can look things up in the published Household Diary Study tables, make charts, and draft new tables or "
                   "Topics graphs for review. You can also attach a spreadsheet with 📎 and ask it to chart or check the numbers. As it "
                   "works, you'll see every step it takes and every table it reads, so you can follow its reasoning.", className="guide-text"),
            html.P("Pick one of the suggestions below to get started, or type your own request.", className="guide-text"),
            html.Div([html.Button(t, className="ai-tip", type="button", **{"data-tip": t}) for t in tips], className="ai-tips"),
        ],
        className="ai-welcome",
    )
