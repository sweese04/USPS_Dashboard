"""AI assistant: a chat where you give the AI a task and it works through it with the dashboard's tools.

Attach a spreadsheet and ask it to chart it, find and compare published tables,
or draft a new table or Topics graph. Each step it takes (reading a file,
searching tables, drawing a chart, saving a draft) shows up in the chat as it
happens, like a command-line agent. Drafts still go through review; the
assistant can't publish anything.

The conversation is shared with the pop-up chat on every page (dashboard/ai_chat.py): its stores live in the shell
and are kept for the browser tab (session storage), and a running task keeps going on the server while you move
around. Attached files are kept per user and chat under uploads/assistant/.
"""
from __future__ import annotations

import base64
import hashlib
import uuid

from dash import Dash, Input, Output, State, dcc, html, no_update

from ai import agent, providers
from dashboard import ai_chat
from dashboard import assistant as tools
from dashboard.ai_chat import CHAT, LIVE, MESSAGES, PENDING, RUN
from dashboard.auth import audit, audit_log, current_origin, current_user, user_store
from dashboard.components import brand_logo
from dashboard.sources_view import source_library
from dashboard.state import as_strings, as_text, current_repo, data_service, documents, library, proposals, turn_log, uploads_dir

PATH = "/assistant"
NAME = "AI assistant"
ICON = "✉"
SECTION = "AI"
PERMISSION = "ai"

PDF_LINK = ai_chat.PDF_LINK  # kept here too: tests and older code refer to it on this page
MAX_UPLOAD = 20 * 1024 * 1024


def layout(**_kwargs) -> html.Div:
    """The chat: header with the model's status, the message log, and the compose box with attachments."""
    status = providers.get_provider().status()
    return html.Div(
        [
            # The conversation's stores (ai-chat, ai-messages, ai-pending, ai-run, ai-live) and its poll are in the shell
            # (ai_chat.stores), shared with the pop-up chat.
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
                                      "is allowed to do. A data change it prepares is saved only when you press Save as draft or Submit for "
                                      "review, and nothing is published until a reviewer approves it. Always check its numbers against the data."
                             if status.ready else f"The AI model isn't available right now: {status.message}"),
                ],
                className="ai-compose card",
            ),
        ],
        className="ai-page",
    )


def register_callbacks(app: Dash, repo) -> None:
    """Callbacks for attaching files, sending a task, rendering the log and starting a new chat (polling is the shell's)."""
    @app.callback(
        Output(CHAT, "data", allow_duplicate=True),
        Output(PENDING, "data", allow_duplicate=True),
        Output("ai-note", "children", allow_duplicate=True),
        Input("ai-upload", "contents"),
        State("ai-upload", "filename"),
        State(CHAT, "data"),
        State(PENDING, "data"),
        prevent_initial_call=True,
    )
    def attach(contents, names, chat_id, pending):
        """Files attached -> saved into this user's chat folder (type- and size-checked on the server)."""
        if not contents:
            return no_update, no_update, no_update
        chat_id = chat_id if isinstance(chat_id, str) and tools.CHAT_ID_RE.fullmatch(chat_id) else uuid.uuid4().hex
        folder = tools.chat_folder(uploads_dir(), current_user(), chat_id)
        folder.mkdir(parents=True, exist_ok=True)
        saved, refused = as_strings(pending), []
        for content, name in zip(contents if isinstance(contents, list) else [], names if isinstance(names, list) else []):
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

    @app.callback(Output("ai-chips", "children"), Input(PENDING, "data"))
    def chips(pending):
        """Pending attachments -> chips above the input."""
        return [html.Span(["📄 ", name], className="ai-chip") for name in as_strings(pending, 50)]

    @app.callback(
        Output(MESSAGES, "data", allow_duplicate=True),
        Output(CHAT, "data", allow_duplicate=True),
        Output(PENDING, "data", allow_duplicate=True),
        Output("ai-input", "value"),
        Output(RUN, "data", allow_duplicate=True),
        Output(LIVE, "data", allow_duplicate=True),
        Input("ai-send", "n_clicks"),
        State("ai-input", "value"),
        State(MESSAGES, "data"),
        State(CHAT, "data"),
        State(PENDING, "data"),
        State(RUN, "data"),
        prevent_initial_call=True,
    )
    def send(n, text, messages, chat_id, pending, running):
        """Send -> start an agent run in the background as this user (the shell polls it)."""
        text = as_text(text).strip()[:4000]
        busy = agent.get(running) if isinstance(running, str) else None
        if not n or not text or (busy is not None and not busy.done):
            return (no_update,) * 6
        started = ai_chat.start(current_user(), text, messages, chat_id, pending, ai_chat.PageContext(), mode="full", repo=current_repo(),
                                data=data_service(), uploads=uploads_dir(), audit_log=audit_log(), origin=current_origin(), library=library(),
                                users=user_store(), audit=audit, proposals=proposals(), sources=source_library(), documents=documents(),
                                turns=turn_log())
        return started.messages, started.chat_id, [], "", started.run_id, started.live

    @app.callback(
        Output("ai-log", "children"),
        Input(MESSAGES, "data"),
        Input(LIVE, "data"),
    )
    def render(messages, live):
        """Messages (and the live run) -> the chat log."""
        return ai_chat.render(messages, live) or [_welcome()]

    @app.callback(
        Output(MESSAGES, "data", allow_duplicate=True),
        Output(CHAT, "data", allow_duplicate=True),
        Output(PENDING, "data", allow_duplicate=True),
        Output(LIVE, "data", allow_duplicate=True),
        Output(RUN, "data", allow_duplicate=True),
        Input("ai-new", "n_clicks"),
        prevent_initial_call=True,
    )
    def new_chat(n):
        """New chat -> clear the conversation and attachments."""
        if not n:
            return (no_update,) * 5
        return [], None, [], None, None


def _decode(content: str) -> bytes:
    """A dcc.Upload data URL's bytes; empty (refused by the caller) if it's malformed."""
    try:
        return base64.b64decode(content.split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        return b""


TOOL_ICONS = ai_chat.TOOL_ICONS


def _welcome() -> html.Div:
    tips = tools.welcome_tips(current_user())
    return html.Div(
        [
            brand_logo("ai-welcome-mark"),
            html.H2("What should we work on?", className="ai-welcome-title"),
            html.P("The assistant can look things up in the published Household Diary Study tables and the Report Library's reports, make "
                   "charts, and prepare new tables or Topics graphs for you to save or submit. You can also attach a spreadsheet with 📎 "
                   "and ask it to chart or check the numbers. As it works, you'll see every step it takes and every table it reads; under "
                   "its answer, each checked number links to the report page it was printed on.", className="guide-text"),
            html.P("Pick one of the suggestions below to get started, or type your own request.", className="guide-text"),
            html.Div([html.Button(t, className="ai-tip", type="button", **{"data-tip": t}) for t in tips], className="ai-tips"),
        ],
        className="ai-welcome",
    )
