"""One-off (2026-11 audit): insert docstrings where they were missing. Safe to rerun: existing docstrings are never touched.

    python scripts/add_docstrings.py

DOCS maps a file to {"Qualified.name": docstring}; "<module>" is the module docstring. Newline style (LF/CRLF)
follows each file. Kept for the record; to find gaps today, run scripts/docstring_check.py.
"""
import ast
import sys
from pathlib import Path

DOCS = {
    "app.py": {
        "main": "Serve the app: waitress in production, Dash's dev server (with the debugger) only for DEBUG on loopback.",
    },
    "dashboard/__init__.py": {
        "<module>": "The Dash web app: factory, shell layout, sign-in, HTTP hardening, theme, shared views, and `pages/`.",
    },
    "dashboard/config.py": {
        "<module>": (
            "Settings, read once from the environment (and a .env file next to app.py) at import time.\n\n"
            "Every knob the app has is a field on `Settings`; `.env.example` documents them for operators.\n"
            "Tests build their own copy with `dataclasses.replace(Settings(), ...)` (see tests/support.py)\n"
            "rather than changing the environment."
        ),
        "Settings": "Every setting, with its environment variable and default. Frozen: build a new one with `replace` to change it.",
        "Settings.data_mode": "\"mock\" or \"live\", for the top-bar badge and the logs.",
        "_env_bool": "An environment flag: 1 / true / yes / on (any case) is True.",
        "_env_int": "An integer environment variable, or `default` when it's unset or empty.",
    },
    "dashboard/factory.py": {
        "<module>": (
            "The app factory: builds the data layer, the stores and the Dash app, and wires them together.\n\n"
            "Start-up order matters and is spelled out in `create_app`:\n"
            "1. data: the version store and a read-only DuckDB connection on the live version;\n"
            "2. stores: users (SQLite), activity log (SQLite), change requests (SQLite);\n"
            "3. HTTP hardening first, then sign-in, so refused requests never reach Dash;\n"
            "4. pages, each with its layout and callbacks gated by the page's PERMISSION;\n"
            "5. a cache warm-up so the first visitor doesn't wait.\n\n"
            "Server-side state lives on objects made here and kept in `app.server.extensions`\n"
            "(see dashboard/state.py), never in module globals."
        ),
        "DataPaths": "Where the data files live: real data/ paths, or a throwaway temp folder in mock mode.",
        "data_paths": "The data file locations for `cfg` (the *_DIR / *_PATH settings override the defaults).",
        "create_db": "Just the database manager (for scripts and tests that don't need the version store).",
        "create_app": "Build the whole app. `users` lets tests pass their own UserStore; everything else comes from `cfg`.",
        "create_app.healthz": "Uptime check. Public, but only administrators see details (file paths, table names, cache stats).",
    },
    "dashboard/state.py": {
        "uploads_dir": "Where uploaded spreadsheets are kept (a copy of each, so a request's source can be checked later).",
    },
    "dashboard/security.py": {
        "init_app": "Install the size limit, proxy handling, cross-site refusal, 413 handler and security headers on `server`.",
        "init_app.refuse_cross_site": "Refuse state-changing requests that another site started (CSRF), and log them.",
        "init_app.too_large": "Answer requests over MAX_REQUEST_MB with a plain message, and log them.",
        "init_app.headers": "Add the security headers to every response, and a CSP with this page's inline-script hashes to HTML.",
    },
    "dashboard/auth.py": {
        "current_user": "The signed-in `User` for this request (set by `require_login`), or None outside a request.",
        "user_store": "The app's `UserStore`.",
        "audit_log": "The app's `AuditLog`.",
        "current_origin": "Address, browser and session of this request, to hand to background work for the activity log.",
        "can": "Whether the signed-in user has `permission` (see PERMISSIONS in auth/users.py). False when signed out.",
        "access_denied": "The \"No access\" page body, naming what the page needs and what the account is.",
        "init_app": "Install sign-in on `app`: stores, cookie settings, the per-request user check and the /login, /setup, /logout routes.",
        "init_app.login": "Sign-in form. Throttled three ways (name+address, name, address) against guessing and spraying.",
        "init_app.setup": "First run: create the root account. Only answers requests from this machine, never via a proxy.",
        "init_app.logout": "End this browser's session on the server and clear its cookie.",
        "guard_layout.guarded": "Render the page if the user may open it (logging the visit), else the No access page (logging the refusal).",
        "PermissionGatedApp.callback": "Like `Dash.callback`, but the registered function refuses (PreventUpdate) without the page's permission.",
        "PermissionGatedApp.callback.decorator": "Wrap `func` in the permission check and register it with Dash.",
        "PermissionGatedApp.callback.decorator.gated": "The permission check run before every call of the page's callback.",
        "_Throttle.locked": "Whether `key` has reached the failure limit within the window.",
        "_Throttle.fail": "Count one failure for `key`.",
        "_Throttle.clear": "Forget `key`'s failures (after a successful sign-in).",
        "_Recent.first": "True the first time `key` is seen within the window (one click often fires several callbacks).",
    },
    "dashboard/layout.py": {
        "build_shell": "The page frame every page sits in: sidebar (nav + filters), top bar, version banner and the page container.",
        "register_shell_callbacks": "Callbacks for the shell itself: nav highlighting, filters, Refresh data and the new-version banner.",
        "register_shell_callbacks.highlight_nav": "URL change -> highlight the current page's sidebar link and set the top-bar title.",
        "register_shell_callbacks.sync_filters": "Sidebar filter controls -> the shared filter-state store every page reads.",
        "register_shell_callbacks.reset_filters": "Reset button -> all reports and the full year range.",
        "register_shell_callbacks.check_version": "Every 30 s: show the banner when a newer data version was published (or rolled back) elsewhere.",
    },
    "dashboard/components.py": {
        "brand_logo": "The logo as an <img> (see `brand_logo_src` for which file).",
        "page_header": "Eyebrow, title and one-line subtitle at the top of a page.",
        "table_columns": "DataTable column specs for a Polars frame: friendly headers (COLUMN_LABELS), numeric formatting, `hidden` left out.",
        "callout": "A tinted message box; `tone` is info, good or warn (styles.css .callout-*).",
    },
    "dashboard/pages/__init__.py": {
        "section": "The sidebar group the page sits in.",
        "required_permission": "What an account needs to open the page and run its callbacks.",
        "in_nav": "Whether the page has a sidebar link (some are reached from elsewhere, e.g. My account, topic pages).",
    },
    "dashboard/change_view.py": {
        "op_view": "One operation of a request, described, with a preview (the new table's cells, or the graph drawn on current data).",
        "request_summary": "Title, status, author, reviewer and messages of a request, for the Requests page.",
    },
    "dashboard/command_hub.py": {
        "category": "One entry in the hub's left-hand category list.",
    },
    "dashboard/indicator_view.py": {
        "View": "An indicator computed for one set of choices (lines, forecast on/off, filters).",
        "View.caveats": "The indicator's own note, plus the forecast caveat when forecasts are shown.",
        "figure": "The indicator's chart (history, plus dashed forecasts and bands when on) in `chart_type`.",
    },
    "dashboard/report_pdf.py": {
        "Section": "One indicator's part of a report: its view, chart type, optional write-up and check, and whether to print the table.",
        "build_pdf": "The report as PDF bytes (HTML built here, printed by headless Chrome; raises PdfError).",
        "build_html": "The report as one self-contained HTML document. Every piece of text is escaped; charts are drawn by plotly.js.",
    },
    "dashboard/theme.py": {
        "empty_figure": "A blank figure with `message` in the middle, for \"nothing to show\" states.",
    },
    "dashboard/crystal_chart.py": {
        "empty": "The chart's empty state: an SVG with just `message`.",
    },
    "dashboard/welcome_map.py": {
        "projection_for": "The map projection for a state (Alaska and Hawaii are insets with their own).",
    },
    "dashboard/assistant.py": {
        "Context": "What the assistant's tools act on: who is asking, the data, and this chat's folder (plus where the task came from, for the log).",
        "chat_folder": "This user's folder for one chat. The chat id comes from the browser, so it must be 32 hex characters.",
        "safe_name": "A file name safe to join onto the chat folder: no directories, no odd characters, at most 100 characters.",
        "system_prompt": "The model's instructions for this user (their name and role, whether they can save drafts, attached files, the tools).",
        "build_tools": "The assistant's tools for `ctx`, each logged to the activity log as the user when it runs.",
        "welcome_tips": "Starter prompts for the empty chat; the drafting ones only for accounts that can save requests.",
        "_logged.run": "Run the tool, then record the call (arguments clipped) in the activity log.",
        "_Tools.list_files": "Tool: the attached files and the tables found in each.",
        "_Tools.read_file": "Tool: an attached file's tables (title, units, columns, the first rows).",
        "_Tools.chart_file": "Tool: chart rows of a table from an attached file.",
        "_Tools.suggest_matches": "Tool: published tables a file's table looks like, and row renames to match the best one.",
        "_Tools.search_tables": "Tool: published table titles matching some words, best first.",
        "_Tools.table_details": "Tool: a published table's measures, rows and years.",
        "_Tools.get_values": "Tool: values by year for rows of a published table.",
        "_Tools.chart_data": "Tool: chart rows of published tables.",
        "_Tools.list_graphs": "Tool: the Topics graphs currently published.",
        "_Tools.draft_graph": "Tool: save a new Topics graph as a draft request (needs \"contribute\"), and show its preview.",
        "_Tools.draft_table": "Tool: save a table from an attached file as a draft add-table request (needs \"contribute\").",
    },
    "dashboard/pages/account.py": {
        "layout": "Profile facts and the change-password form.",
        "register_callbacks": "The change-password callback.",
        "register_callbacks.change_password": "Change password: check the current one (repeated misses sign the account out everywhere), then set the new one.",
    },
    "dashboard/pages/add_data.py": {
        "layout": "Mode tabs, each mode's inputs, the editable grid with details and matches, checks, and the commit panel.",
        "register_callbacks": "Callbacks for reading data into the grid, the AI scan, matching, checks and saving the request.",
        "register_callbacks.show_mode": "Mode tab -> show that mode's inputs (and the grid editor for the grid modes).",
        "register_callbacks.correct_options": "Opening Correct cells -> the list of every published table.",
        "register_callbacks.uploaded": "File dropped -> read its sheets (size-checked on the server), keep a copy, offer the sheet picker.",
        "register_callbacks.fill": "Every way of filling or editing the grid (read, paste, AI pick, add a year, blank, match, rename, add row/col).",
        "register_callbacks.start_scan": "Scan with AI -> start a background job reading the sheet or paste with the model.",
        "register_callbacks.poll_scan": "While a scan runs -> its progress; when done, the tables it found (first one into the grid).",
        "register_callbacks.suggest": "Title or columns change -> published tables this data looks like.",
        "register_callbacks.show_renames": "Picked match -> the row renames that would line the grid up with it.",
        "register_callbacks.run_checks": "Run the checks -> problems with the request as it stands (blocking ones first).",
        "register_callbacks.commit": "Save draft / Submit for review -> store the request (checks are saved with it).",
        "register_callbacks.load_cells": "Table picked in Correct cells -> its cells, with an editable Value column.",
    },
    "dashboard/pages/assistant.py": {
        "layout": "The chat: header with the model's status, the message log, and the compose box with attachments.",
        "register_callbacks": "Callbacks for attaching files, sending a task, polling the run, rendering the log and starting a new chat.",
        "register_callbacks.attach": "Files attached -> saved into this user's chat folder (type- and size-checked on the server).",
        "register_callbacks.chips": "Pending attachments -> chips above the input.",
        "register_callbacks.send": "Send -> start an agent run in the background as this user, and start polling it.",
        "register_callbacks.poll": "Every second while a run is going -> its steps so far; when done, the reply joins the conversation.",
        "register_callbacks.render": "Messages (and the live run) -> the chat log.",
        "register_callbacks.new_chat": "New chat -> clear the conversation and attachments.",
    },
    "dashboard/pages/audit.py": {
        "layout": "KPI tiles, filters and actions, the event table, and who is signed in now.",
        "register_callbacks": "Callbacks for the event list, export, the integrity check and ending sessions.",
        "register_callbacks.load": "Filters, refresh or the 30 s poll -> matching events and the period's KPIs.",
        "register_callbacks.export": "Export CSV -> the matching events (up to 50,000) as a download, formula-safe.",
        "register_callbacks.verify": "Check button -> walk the HMAC chain and say whether any entry was changed, added or removed.",
        "register_callbacks.sessions": "Open sessions, and the ones this administrator may end.",
        "register_callbacks.end_session": "End session -> end the picked session, if this administrator manages that account's role.",
    },
    "dashboard/pages/builder.py": {
        "layout": "Start-from picker, the graph's details, add-a-line and combine panels, the lines table, preview and commit.",
        "register_callbacks": "Callbacks for editing the lines, the table pickers, the preview and saving the request.",
        "register_callbacks.edit_lines": "Load a graph, add a line, add a combined line, or delete rows in the table -> the graph's lines.",
        "register_callbacks.also_titles": "Table picked -> other titles of the same table to stitch in (pre-selected).",
        "register_callbacks.rows_and_measures": "Table (and its other titles) -> the measures and rows to pick from.",
        "register_callbacks.default_name": "Row picked -> a default line name.",
        "register_callbacks.show_lines": "Lines -> the lines table and the choices for combining.",
        "register_callbacks.preview": "Any change -> the graph drawn as the Topics page will draw it, and its checks.",
        "register_callbacks.commit": "Save draft / Submit / Request removal -> store the request.",
    },
    "dashboard/pages/compare.py": {
        "layout": "Pickers for table, column and rows; the chart, the values and how they were picked.",
        "register_callbacks": "Callbacks for the table list, its columns and rows, and the chart.",
        "register_callbacks.table_options": "Filters -> tables printed in 2+ reports (keeping the current pick if it's still there).",
        "register_callbacks.series_options": "Table picked -> its columns and rows (first column, first few rows chosen).",
        "register_callbacks.update_series": "Choices -> the chart, the values table and the explanation.",
    },
    "dashboard/pages/insights.py": {
        "layout": "Section A (forecast any rows) and Section B (rank a category's rows by projected change).",
        "register_callbacks": "Callbacks for both sections' pickers, forecasts and the tracker.",
        "register_callbacks.table_options": "Filters -> forecastable tables for both sections; a tracker click only moves Section A.",
        "register_callbacks.series_options": "Section A table (or a tracker click) -> its columns, rows and start years.",
        "register_callbacks.update_forecast": "Section A choices -> forecast chart, notes, values, back-test scores and the working.",
        "register_callbacks.category_measures": "Section B table -> its columns.",
        "register_callbacks.category_groups": "Section B table and column -> row groups with two or more rows.",
        "register_callbacks.update_tracker": "Section B choices -> projected change per row: chart, tracker table and working.",
        "register_callbacks.open_in_forecast": "Tracker row clicked -> open that row in Section A.",
    },
    "dashboard/pages/overview.py": {
        "<module>": "Overview: what has been extracted (KPIs, a stone column chart of values per year, and the reports table).",
        "layout": "KPI tiles, the values-by-year chart, the reports table and how the numbers are counted.",
        "register_callbacks": "The one callback that fills the page from the filters.",
        "register_callbacks.update_overview": "Filters or refresh -> KPIs, the chart (an SVG data URI, memoised on the data) and the reports table.",
    },
    "dashboard/pages/quality.py": {
        "layout": "Counts by issue type, and the issues themselves filtered by type.",
        "register_callbacks": "Callbacks for the summary and the issue list.",
        "register_callbacks.update_summary": "Filters -> issue counts by type, with what each type means.",
        "register_callbacks.update_issues": "Types picked and filters -> the matching issues.",
    },
    "dashboard/pages/reports.py": {
        "include_options": "The Include checklist; AI write-ups are shown disabled for accounts without the \"ai\" permission.",
        "catalog": "Every published Topics graph, grouped by topic, for the report-contents hub.",
        "layout": "Report contents, title, what to include, chart type, and the Build PDF button.",
        "register_callbacks": "Callbacks for the AI status line and building the PDF.",
        "register_callbacks.ai_status": "The configured model's status, next to the Build button.",
        "register_callbacks.build": "Build PDF -> compute every picked indicator, draft and check write-ups if asked, print and download.",
    },
    "dashboard/pages/requests.py": {
        "layout": "The request list (waiting / mine / all) and the selected request with its actions.",
        "register_callbacks": "Callbacks for the list, selection, the detail view and the review actions.",
        "register_callbacks.load_table": "View tab or a change -> the requests in that view.",
        "register_callbacks.select": "Row clicked -> select that request.",
        "register_callbacks.show": "Selected request -> its details, and which action buttons this user gets.",
        "register_callbacks.act": "Approve / Reject / Submit / Withdraw / Delete -> do it (the stores re-check every permission).",
    },
    "dashboard/pages/tables.py": {
        "layout": "The report/table picker, then the table's facts, background and cells.",
        "register_callbacks": "Callbacks for the lazy report/table catalog and showing a table.",
        "register_callbacks.show_table": "Table picked -> its facts, the About this table guide and its cells as printed.",
    },
    "dashboard/pages/topic_detail.py": {
        "layout": "Line picker, forecast toggle, PDF export, the chart, AI write-up, numbers, sources and forecast working.",
        "register_callbacks": "Callbacks for the chart and table, the AI write-up and its check, and the PDF export.",
        "register_callbacks.view_for": "The indicator computed for the page's current choices (None if the id no longer exists).",
        "register_callbacks.show_indicator": "Lines, forecast, chart type or filters -> chart, notes, table, sources and working.",
        "register_callbacks.check_text": "Write-up edited -> which of its numbers match the data.",
        "register_callbacks.export": "Export -> the page as a one-section PDF, with the write-up if there is one.",
        "check_display": "The number check's result as a line under the write-up, with unmatched numbers highlighted.",
        "page_count": "Pages in a PDF, counted from its page objects (good enough for a status line).",
    },
    "dashboard/pages/topics.py": {
        "layout": "The page header and the container the topic sections are drawn into.",
        "register_callbacks": "The one callback that draws every card.",
        "register_callbacks.show_topics": "Filters or refresh -> one section per topic, one card per published graph.",
    },
    "dashboard/pages/users.py": {
        "role_options": "The roles the signed-in administrator may hand out (root: all; admin: the data roles).",
        "layout": "Role descriptions, the account list, and the add / change account forms.",
        "register_callbacks": "Callbacks for managing accounts and loading the picked account into the form.",
        "register_callbacks.manage": "Add / Save / Reset / Delete -> do it if this administrator manages that role; then refresh the list.",
        "register_callbacks.load_account": "Account picked -> its role and status in the form.",
    },
    "dashboard/pages/versions.py": {
        "layout": "Version history, plus the roll-back panel for root.",
        "register_callbacks": "Callbacks for the history and rolling back.",
        "register_callbacks.load": "The version history, newest first.",
        "register_callbacks.options": "Versions to roll back to.",
        "register_callbacks.rollback": "Make this version live -> switch everyone to it (DataService re-checks the rollback permission).",
    },
    "dashboard/pages/welcome.py": {
        "layout": "The lobby scene: sky, the glass map table, the title, and the hidden link the entrance animation clicks.",
    },
    "ai/agent.py": {
        "ToolResult": "What a tool hands back: text for the model, and a summary, charts and links for the chat.",
        "Tool": "A function the model may call, with the argument descriptions it's shown.",
        "Event": "One thing that happened in a run (a tool step, the reply, or an error), for the chat to show.",
        "step_schema": "The JSON schema the model's every answer must match: one tool call, or the reply.",
        "describe_tools": "The tool list as text for the system prompt.",
        "Run": "One request to the assistant: the loop of model steps and tool calls, run on a background thread.",
        "Run.snapshot": "(events so far, finished?) - read by the chat page's poll.",
        "Run.execute": "Run the loop to the end; errors become an error event so the chat never waits forever.",
        "start": "Start `run` in the background; returns its id for polling. A few finished runs are kept for late polls.",
        "get": "The run with this id, or None. Callers must check `run.owner` themselves.",
    },
    "ai/providers.py": {
        "Status": "Whether the provider can answer now, and a message for the user either way.",
        "Provider": "Base class and the \"none\" provider (AI turned off). Subclasses implement status() and complete_json().",
        "Provider.description": "\"<label> · <model>\" for status lines and the activity log.",
        "Provider.status": "Whether AI is usable (always not, for the \"none\" provider).",
        "Provider.complete_json": "Ask the model; return its answer as a dict matching `schema`. Raises AIError.",
        "OllamaProvider": "A model served by Ollama (local or remote), via its HTTP API.",
        "OllamaProvider.status": "Ready when Ollama answers and the configured model (or, with no AI_MODEL, any model) is installed.",
        "OllamaProvider.complete_json": "One chat request with the answer constrained to `schema` (Ollama's structured output).",
        "OpenAICompatibleProvider": "Any server speaking the OpenAI chat-completions API (vLLM, LM Studio, llama.cpp server, ...).",
        "OpenAICompatibleProvider.status": "Ready when AI_MODEL is set and the server lists its models.",
        "OpenAICompatibleProvider.complete_json": "One chat request in JSON mode (retried without it for servers that don't support it).",
        "AnthropicProvider": "Claude through the Anthropic API (the `anthropic` package; key from AI_API_KEY or ANTHROPIC_API_KEY).",
        "AnthropicProvider.status": "Ready when the package is installed and a key is set (no network call).",
        "AnthropicProvider.complete_json": "One message with structured JSON output.",
        "get_provider": "The provider for this process, made from the environment on first use.",
    },
    "ai/sheet_scan.py": {
        "prompt": "The user message for one sheet: its first rows as CSV, and what to return for each table.",
    },
    "ai/writer.py": {
        "compose": "The model's JSON answer as editable text: headline, summary, \"- \" bullet points and a Note line.",
        "Check": "The numbers in a text, sorted into those that match the facts and those that don't.",
        "Check.ok": "True when every number matched.",
        "Facts.years": "Every year with a value or forecast.",
    },
    "auth/audit.py": {
        "Filters": "What the Activity log page asks for; empty fields don't filter.",
        "request_user": "The signed-in user of the current web request, or None.",
        "AuditLog.query": "Entries matching `filters`, newest first. `text` is matched literally (LIKE wildcards escaped).",
        "AuditLog.usernames": "Every name that appears in the log, for the person filter.",
    },
    "auth/users.py": {
        "User": "An account as stored (never with its password hash). `can()` is how code asks about permissions.",
        "User.name": "Display name, or the username when there's none.",
        "User.role_label": "The role as shown to people (\"Administrator\").",
        "User.can": "Whether this account may do `permission` (disabled accounts may do nothing).",
        "role_can": "Whether `role` grants `permission` (see PERMISSIONS).",
        "check_password_rules": "Raise UserError unless `password` is long enough, not common or repetitive, and doesn't contain the username.",
        "Session": "A sign-in as stored: who, when, from where. `ref` is the short form shown in the activity log.",
        "UserStore.count": "How many accounts exist (0 means first run: /login sends people to /setup).",
        "UserStore.get": "The account with this id, or None.",
        "UserStore.find": "The account with this username (case-insensitive), or None.",
        "UserStore.all": "Every account, by username.",
        "UserStore.create": "A new account. Raises UserError for a bad username, role or password, or a taken name.",
        "UserStore.set_password": "Set a new password; rotates the session key and ends every session of the account.",
        "UserStore.update": "Change role, status or display name. Refuses to demote or disable the last active root.",
        "UserStore.delete": "Delete the account and end its sessions. Refuses the last active root.",
        "UserStore.end_sessions": "End every open session of one account; returns how many.",
        "main": "The `python -m auth.users` command line (see the module docstring). Changes are written to the activity log.",
    },
    "models/__init__.py": {
        "<module>": (
            "Domain logic: the query layer (`repository`), Topics indicators, forecasting, change requests\n"
            "(`changes`, `requests`, `publishing`), reading and matching new tables, and the table guide."
        ),
    },
    "models/changes.py": {
        "Problem": "Something the author or reviewer should look at; `blocking` ones stop a submit.",
        "add_table": "An add_table operation (see the module docstring).",
        "cell": "One cell of a new table, with its value parsed from the text as printed.",
        "set_cell": "A set_cell operation: a corrected value, with the value the cell had when the correction was written.",
        "put_indicator": "A put_indicator operation: publish (or replace) a Topics graph.",
        "remove_indicator": "A remove_indicator operation: take a Topics graph off.",
        "table_id_of": "The table id an add_table operation will create (\"<report>:<number>\").",
        "kind_of": "\"data\", \"graph\" or \"data + graph\", for the request list.",
        "describe": "One line describing an operation, for the request page and the version log.",
        "check": "Problems with a request's operations, checked against the published data.",
        "record": "Note a published change in hds_changes (one row per published request).",
    },
    "models/forecast.py": {
        "Formula": "A forecasting formula: its key, label, a one-line description, and its fitting function.",
        "ForecastResult": "A forecast and everything needed to show and explain it. `ok` is False when there's no forecast (see `note`).",
        "ForecastResult.ok": "Whether there are forecast years (False: history only, `note` says why).",
        "summarize_trend": "First and last points of a series and its average yearly change (compound %, or points for shares).",
        "_damped.predict": "Damped-trend values for years `t` (flat before the last fitted year).",
    },
    "models/indicators.py": {
        "Line": "One line of a graph: where it's read from (rows, measures, tables), or how it combines other lines.",
        "Indicator": "A Topics graph: what it answers, where its numbers come from, and how it's shown. Stored as JSON (to_dict).",
        "Indicator.shown_lines": "Lines that are drawn (hidden ones only feed combined lines).",
        "Indicator.to_dict": "The definition as plain JSON-able data (what hds_indicators stores).",
        "Indicator.from_dict": "A definition back from JSON. Raises TypeError for unknown fields.",
        "find": "A published graph by id, or None.",
    },
    "models/matching.py": {
        "suggest_tables": "Published titles ranked by title similarity and shared row names (best `limit`, score >= 0.3).",
    },
    "models/publishing.py": {
        "DataService": "The app's view of the data: the live version, the request store, publishing and rolling back.",
        "DataService.version": "The live version number (read from the version pointer, so it sees other processes' changes).",
        "DataService.sync": "Switch the database to the live version if another process changed it (checked at most every SYNC_EVERY s).",
        "DataService.approve": "Approve and publish a request as a new data version. Raises RequestError or PublishError; the data is untouched on failure.",
        "DataService.reject": "Reject a request with the reviewer's comment.",
        "DataService.rollback": "Make an earlier saved version live (root only). Nothing is deleted.",
        "DataService.approve.write": "Applied to the copy of the live data: the request's operations, then its record in hds_changes.",
        "start_history.first": "Applied to the copy that becomes version 1: the built-in Topics graphs and the history's first record.",
    },
    "models/repository.py": {
        "HdsFilters.where": "SQL predicate over `report_id` and (on value rows, when `years`) `data_year`, with its parameters.",
        "AnalyticsRepository.get_filter_options": "Report ids, the data-year range and the value count, for the sidebar and top bar.",
        "AnalyticsRepository.get_totals": "Overview KPIs: reports, tables, cells, numeric cells and the year range, under `filters`.",
        "AnalyticsRepository.get_report_summary": "One row per report: tables, cells and issues to review.",
        "AnalyticsRepository.get_report_tables": "A report's tables in page order, for the Table Explorer's picker.",
        "AnalyticsRepository.get_table": "One hds_tables row as a dict, or None.",
        "AnalyticsRepository.get_compare_options": "A title's rows and measures under `filters` (rows with the most years first), with counts.",
        "AnalyticsRepository.get_all_tables": "Every table's id, report, number and title.",
        "AnalyticsRepository.get_report_ids": "{report_id: fiscal_year}, oldest first.",
        "AnalyticsRepository.get_issue_summary": "Extraction issues counted by kind.",
        "AnalyticsRepository.get_issues": "Extraction issues, optionally of some `kinds` only.",
    },
    "models/requests.py": {
        "Request": "A change request as stored, with its operations and saved check results decoded from JSON.",
        "Request.status_label": "The status as shown to people (\"Waiting for review\").",
        "RequestStore": "The SQLite store of change requests. Every method checks the user may do what it asks, and logs it.",
        "RequestStore.get": "The request with this id, or None.",
        "RequestStore.list": "Requests, most recently updated first, optionally by status and/or author.",
        "RequestStore.create": "Save a new request as a draft, or submit it straight away (refused with blocking problems).",
        "RequestStore.submit": "Author: send a draft for review.",
        "RequestStore.withdraw": "Author: pull a submitted request back to draft.",
        "RequestStore.delete": "Author: delete a draft or rejected request.",
        "RequestStore.reject": "Reviewer: reject with a comment (required, so the author knows what to fix).",
        "RequestStore.mark_published": "Record that a request was approved and published as `version` (called by DataService.approve).",
        "RequestStore.reviewable": "The request, if `reviewer` may approve or reject it now; else RequestError.",
    },
    "models/table_guide.py": {
        "Topic": "A report section: its label, what it covers and why USPS tracks it.",
        "TableGuide": "Everything the \"About this table\" panel shows.",
        "describe": "The guide for one table, from its number, the report year, title, units and row groups.",
    },
    "models/tabular.py": {
        "Grid": "A table being edited on the Add data page: title, units, notes, column headers and rows.",
        "Grid.records": "Rows as DataTable records (columns group, row, c0, c1, ...).",
        "Grid.from_records": "A grid from DataTable records and column labels; empty rows are dropped.",
        "Grid.datatable_columns": "DataTable column specs (data columns can be renamed and deleted).",
        "Grid.cells": "The grid as add_table cells (models/changes.py), blanks left out; header years become period years.",
        "detect": "Work out a table's shape from raw cells (see the module docstring for the rules).",
    },
    "utils/__init__.py": {
        "<module>": "Infrastructure: DuckDB access and caching, data versions, background jobs, PDF printing and mock data.",
    },
    "utils/chrome_pdf.py": {
        "find_browser": "CHROME_PATH if it exists, else the first Chrome/Edge/Chromium found in the usual places or on PATH.",
    },
    "utils/db.py": {
        "CacheStats": "Hit, miss and eviction counts (shown by /healthz to administrators).",
        "QueryCache.get": "The cached frame for `key`, or None if missing or expired.",
        "QueryCache.set": "Cache `value` under `key` for `ttl` seconds (default: the cache's TTL), evicting the least recently used.",
        "QueryCache.clear": "Forget everything (on a version switch or refresh).",
        "QueryCache.stats": "A snapshot of the counters.",
        "DuckDBManager.is_memory": "Whether this is an in-memory database (no file).",
        "DuckDBManager.close": "Close every connection, including ones kept for queries started before a switch.",
        "DuckDBManager.scalar": "The first column of the first row, or None.",
        "DuckDBManager.list_tables": "Table names in the main schema (never cached).",
        "DuckDBManager.table_exists": "Whether a table of that name exists.",
        "DuckDBManager.health": "Connection status, file, tables and cache stats, for /healthz.",
    },
    "utils/mock_data.py": {
        "seed_mock_database": "Fill `conn` with the synthetic reports (replacing any HDS tables already there).",
    },
    "utils/versions.py": {
        "Version": "A saved version: its number and its database file.",
        "DataVersions": "The saved versions on disk, the pointer to the live one, and the log of publishes and rollbacks.",
        "DataVersions.path_of": "The file of version `number` (0 is the base extraction file).",
        "DataVersions.numbers": "Saved version numbers, oldest first (the base file, version 0, isn't listed).",
        "DataVersions.current": "The live version, from the CURRENT pointer (version 0 before history starts).",
    },
    "etl/load_hds.py": {
        "main": "The loader's command line (see the module docstring). Returns the exit code.",
    },
    "etl/normalize.py": {
        "is_number": "Whether the text parses as a value.",
    },
}


def qualname_map(tree):
    out = {}

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                out.setdefault(name, child)
                walk(child, name)
            else:
                walk(child, prefix)

    walk(tree, "")
    return out


def docstring_lines(text, indent, eol="\n"):
    body = text.replace('"""', '\\"\\"\\"').split("\n")
    if len(body) == 1:
        return [f'{indent}"""{body[0]}"""{eol}']
    lines = [f'{indent}"""{body[0]}{eol}']
    lines += [(f"{indent}{line}{eol}" if line else eol) for line in body[1:]]
    lines.append(f'{indent}"""{eol}')
    return lines


def apply(path: Path, docs: dict) -> list[str]:
    source = path.read_bytes().decode("utf-8")
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    names = qualname_map(tree)
    eol = "\r\n" if source.count("\r\n") > source.count("\n") / 2 else "\n"
    inserts = []  # (line index to insert before, lines)
    done = []
    for qual, text in docs.items():
        if qual == "<module>":
            if ast.get_docstring(tree) is None:
                inserts.append((0, docstring_lines(text, "", eol)))
                done.append(qual)
            continue
        node = names.get(qual)
        if node is None:
            raise SystemExit(f"{path}: no {qual}")
        if ast.get_docstring(node) is not None:
            continue
        first = node.body[0]
        start = first.lineno - 1
        if getattr(first, "decorator_list", None):
            start = first.decorator_list[0].lineno - 1
        indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
        inserts.append((start, docstring_lines(text, indent, eol)))
        done.append(qual)
    for index, new in sorted(inserts, key=lambda x: -x[0]):
        lines[index:index] = new
    path.write_bytes("".join(lines).encode("utf-8"))
    ast.parse("".join(lines))  # still valid Python
    return done


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    total = 0
    for rel, docs in DOCS.items():
        done = apply(root / rel, docs)
        total += len(done)
        print(f"{rel}: {len(done)}")
    print("total", total)
