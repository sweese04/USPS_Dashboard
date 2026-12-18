# Developing ChallengeX Analytics

A guide for anyone, human or AI agent, who changes this app: how it's put together, what each kind of change touches,
which parts are plug-and-play, and the checklists that keep it secure and green. Checked against the code on 2026-12-14.

`CLAUDE.md` is the short map and the rules. This is the long version. `README.md` is for operators (pages, settings, backups).
`docs/SECURITY_MODEL.md` and `docs/AI_ASSISTANT.md` go deeper on security and AI; `understanding_tables.md` explains the data.

**Keep it current:** when you add an extension point, change what a change affects, or find a new gotcha, update this file
in the same commit.

---

## Contents

1. [Set up, run, test](#1-set-up-run-test)
2. [Architecture in one picture](#2-architecture-in-one-picture)
3. [The layers and their rules](#3-the-layers-and-their-rules)
4. [Plug-and-play: what you can add without touching the core](#4-plug-and-play-what-you-can-add-without-touching-the-core)
5. [Recipes](#5-recipes): 5.1 a page · 5.2 a query · 5.3 a setting · 5.4 a forecast formula · 5.5 an AI provider or tool ·
   5.6 a change-request operation · 5.7 a schema change · 5.8 sub-page tabs · 5.9 sources · 5.10 the Report Library ·
   5.11 the Graphs tab · 5.12 linked tables · 5.13 the Dashboard and Insights · 5.14 Outlook, What if, Make a graph
6. [Impact map: if you change X, it affects Y](#6-impact-map-if-you-change-x-it-affects-y)
7. [Data model and versions](#7-data-model-and-versions)
8. [Conventions](#8-conventions)
9. [Testing](#9-testing)
10. [Gotchas](#10-gotchas)
11. [Checklists](#11-checklists)
12. [Notes for AI agents](#12-notes-for-ai-agents)

---

## 1. Set up, run, test

The venv is a **Windows** venv. From WSL, call `.venv/Scripts/python.exe` directly: WSL's own `python3` doesn't have the
dependencies.

```bash
# Windows, first time
python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt

# Run
USE_MOCK_DB=true .venv/Scripts/python.exe app.py            # synthetic data, http://localhost:8050
.venv/Scripts/python.exe app.py                             # live data from data/versions/CURRENT
.venv/Scripts/python.exe scripts/serve_check.py             # mock data + throwaway accounts (password check-pass-1) on :8061
.\start.bat [mock] [nollm]  /  .\stop.bat  /  .\restart.bat # background server on Windows (logs/app.*.log)

# Check
.venv/Scripts/python.exe -m unittest discover -s tests      # 479 tests, ~3.5 min, must stay green
.venv/Scripts/python.exe scripts/docstring_check.py         # public code without a docstring
.venv/Scripts/python.exe scripts/callback_fuzz.py 2>/dev/null  # every callback sent junk of each type (root, viewer, analyst): none may 500
.venv/Scripts/python.exe scripts/csp_check.py               # with serve_check running: CSP, fonts, third-party requests, storage cleared at sign-out
.venv/Scripts/python.exe scripts/browser_exposure_check.py  # what a browser receives: the decoded cookie, headers, the callback map
.venv/Scripts/python.exe scripts/subpages_check.py --flows  # every page's tabs in Chrome, plus the tab-linked interactions
.venv/Scripts/python.exe scripts/fetch_fonts.py             # re-download the self-hosted fonts (only to change weights)
.venv/Scripts/python.exe scripts/fetch_pdfjs.py             # re-download PDF.js for the viewer (pinned version and SHA-256)
.venv/Scripts/python.exe scripts/build_report_template.py   # rebuild the report templates and prove they extract (needs LibreOffice)
.venv/Scripts/python.exe scripts/screenshots.py             # with serve_check running: every page to screenshots/
.venv/Scripts/python.exe scripts/assistant_trial.py         # the AI assistant against the configured model, on mock data
```

Expected test noise: "Failed sign-in for ..." lines from the throttle tests.

Settings live in `.env` (copy `.env.example`); most are fields on `dashboard/config.py:Settings`, and a few AI limits are read where
they're used (`ai/agent.py`, `ai/providers.py`, `dashboard/ai_chat.py`, `dashboard/whatif_view.py`, `utils/jobs.py`). README's
Configuration section lists every one.

### Every script

Run them from the project root with the venv's Python. "serve_check" means `scripts/serve_check.py` running in another terminal
(mock data and throwaway accounts on :8061; `--live` serves a throwaway copy of the real data). Browser checks need Chrome or Edge.
Output that isn't a report goes to `screenshots/` (gitignored).

| Script | What it does | Needs |
|---|---|---|
| `serve_check.py` | Serves the dashboard for visual checks: mock (or `--live`) data, one throwaway account per role (password `check-pass-1`), sample requests and My files | — |
| `seed_accounts.py` | Makes one account per role in the real `users.db` and writes their sign-ins to `accounts.txt` (gitignored) | — |
| `app-control.ps1` | Starts, stops or checks the background server and the local AI model (behind `start.bat` / `stop.bat` / `restart.bat`) | Windows |
| `docstring_check.py` | Lists modules, classes and public functions without a docstring; exits 1 if any | — |
| `callback_fuzz.py` | Sends every callback junk of each wrong type as root, a viewer and an analyst; lists any that answer 500 | — |
| `csp_check.py` | Every page in headless Chrome: CSP violations, self-hosted fonts, no requests to other sites, storage cleared at sign-out | serve_check, Chrome |
| `browser_exposure_check.py` | Prints what a browser receives: the decoded cookie, headers, the callback map, what answers without a session | — |
| `subpages_check.py` | Clicks through every page's tabs in Chrome (`--flows` adds the tab-linked interactions); per-tab screenshots | serve_check, Chrome |
| `screenshots.py` | Screenshots every main page as different accounts | serve_check, Chrome |
| `printed_follow_check.py` | Trends' As printed tab follows the Over time pick, and PDFs open at 100% | serve_check `--live`, Chrome |
| `same_tab_check.py` | Links in Trends' tables open in the same tab | serve_check `--live`, Chrome |
| `pick_reload_probe.py` | A full page load with an older pick in session storage still opens the table named in the address (§10) | serve_check `--live`, Chrome |
| `assistant_trial.py` | Runs a couple of tasks through the configured model on mock data, printing each step | an AI model |
| `assistant_eval.py` | The assistant's test set: real questions with known answers on the real data, graded and timed (`logs/assistant_eval/`) | an AI model, real data |
| `ai_feedback.py` | Turns people's 👍 / 👎 ratings into candidate cases for `assistant_eval.py` | the activity log |
| `ai_features_check.py` | Drives the AI chat in Chrome against the real model: streaming, source links, follow-ups, Stop, Save, explain mode | serve_check, an AI model, Chrome |
| `scan_report_text.py` | Checks the report PDFs' text against the AI safeguard's patterns, page by page (no lock pattern may match) | the PDFs |
| `table_inventory.py` | Ranks every table title by the years it covers; writes `docs/table_inventory.md` | real data |
| `link_finder.py` | Suggests which older tables a newer report's series continue (for `models/table_links.py`) | real data |
| `check_links.py` | Checks every linked table against the data: what each link found and how well it agrees | real data |
| `merge_split_tables.py` | One-off, already applied as data version 2: joined tables the extraction split into pieces. Kept for the record | — |
| `build_report_template.py` | Rebuilds the Word/Excel report templates and the example PDF, and proves they extract | LibreOffice |
| `build_textures.py` | Regenerates the marble, bronze and granite textures in `dashboard/assets/textures/` | — |
| `build_welcome_map.py` | Rebuilds the retired Welcome page's map art (downloads public map data into `data/welcome_cache/`) | network |
| `fetch_fonts.py` | Downloads the two self-hosted web fonts into `dashboard/assets/fonts/` | network |
| `fetch_pdfjs.py` | Downloads PDF.js (pinned version and SHA-256) into `dashboard/static/pdfjs/` and configures it | network |

---

## 2. Architecture in one picture

```
Browser ──HTTP──► Flask (app.server) ─────────────────────────────────────────────────────────────┐
                   │ before_request, in order:                                                    │
                   │  1 security.refuse_cross_site (+ MAX_CONTENT_LENGTH)   dashboard/security.py  │
                   │  2 auth.require_login → g.user from server-side session  dashboard/auth.py   │
                   │  3 DataService.sync → switch DuckDB if CURRENT moved     models/publishing.py │
                   ▼                                                                              │
                 Dash: shell layout (dashboard/layout.py) + pages (dashboard/pages/*.py)          │
                   │  layout  → guard_layout(page.layout, PERMISSION)                             │
                   │  callbacks → PermissionGatedApp(app, PERMISSION)                             │
                   ▼                                                                              │
     ┌──────────── models/ (domain) ──────────────┐     ai/ (providers, agent, guard, writer)     │
     │ repository.py  ← ALL SQL on HDS data       │     dashboard/assistant.py (AI tools)         │
     │ indicators.py  Topics graph definitions    │                                               │
     │ forecast.py    pure-numpy formulas         │     auth/ users.py (roles, sessions, SQLite)  │
     │ changes.py / requests.py / publishing.py   │           audit.py (HMAC-chained log)         │
     │ library.py     My files (owner-only)       │           google.py (OIDC, Drive)             │
     │ tabular.py / matching.py  uploads          │                                               │
     └────────────────────┬───────────────────────┘                                               │
                          ▼                                                                       │
     utils/ db.py (DuckDB, read-only, per-thread cursors, QueryCache)   versions.py (publish/rollback)
            jobs.py (2-worker background pool)   chrome_pdf.py (headless Chrome)                  │
                          ▼                                                                       │
     data/ versions/vNNNN.duckdb + CURRENT · users.db · audit.db · workspace.db · uploads/        │
                   ◄─────────────── after_request: security.headers (CSP by hash) ─────────────────┘
```

Start-up order (`dashboard/factory.py:create_app`) is deliberate: data → stores → security → sign-in → Google → pages →
cache warm-up. Read its docstring before reordering anything.

---

## 3. The layers and their rules

| Layer | Folder | May import | Must not | Notes |
|---|---|---|---|---|
| Entry | `app.py` | factory, config | — | waitress in production; debugger only on loopback |
| Web shell & pages | `dashboard/`, `dashboard/pages/` | models, ai, auth, utils | Touch DuckDB; hold server state in module globals | One module per page; `dashboard/state.py` fetches server-side objects |
| Shared views | `dashboard/{indicator_view,charts,theme,components,report_pdf,change_view,library_view,command_hub,forecast_explain}.py` | models | — | Reused by pages, PDFs and the assistant so they always match |
| Domain | `models/` | utils, auth (for `User`), etl.normalize | Import Dash or Flask | Pure Python; testable without a server |
| AI | `ai/` | models (writer, sheet scan) | Import Dash; build prompts from untrusted text without fencing | The assistant's tools live in `dashboard/assistant.py` because they need dashboard views |
| Accounts & log | `auth/` | stdlib, werkzeug, cryptography | Import dashboard code (except the CLI helpers) | SQLite, one connection per call |
| Infrastructure | `utils/` | duckdb, polars | Import models (except `versions.py` → `models.schema.migrate`) | |
| Retired | `etl/` | — | Run once version history exists | `etl/normalize.py` is still used for parsing values and title keys |
| Dev tools | `scripts/` | anything | Ship in the app | Screenshots, seeding, inventories, checks |

**Server-side state** lives on objects in `app.server.extensions` (`cx_data`, `cx_repo`, `cx_users`, `cx_audit`,
`cx_library`, `cx_documents`, `cx_sources`, `cx_insights`, `cx_layouts`, `cx_imports`, `cx_uploads`, `cx_proposals`,
`cx_settings`, `cx_google`, `cx_drive`, `cx_turns`; `dashboard/state.py` has an accessor for each), never in module globals. The sign-in
throttles count in `data/users.db` (`auth._Failures`), so every process shares them. Documented exceptions: `_page_opened` (audit noise filter), the job pool (`utils/jobs.py`), assistant runs (`ai/agent.py:_runs`),
the AI provider (`ai/providers.py:_current`) and Google's JWKS cache.

---

## 4. Plug-and-play: what you can add without touching the core

"Plug-and-play" means: add an entry or a file in one place, and the rest of the app picks it up.

| What | Effort | How | Picked up by |
|---|---|---|---|
| **A Topics graph (no code)** | None | Make a graph (`/builder`): pick a published table, Propose as a Topics graph → submit → a reviewer approves (or the assistant prepares one) | The Dashboard's Topics tab and cards, topic pages, Reports, the Outlook, the assistant, PDFs |
| **A What if driver** | Low | A `Driver` in `models/scenarios.py:DRIVERS` (a Topics line the insights scan has) | What if's sliders, the AI's parse schema and prompt, `apply` |
| **A new year or table of data (no code)** | None | Add data (`/add-data`) or the assistant → request → approval | Every page, after Refresh |
| **A built-in Topics graph (code)** | Low | Add an `Indicator` to `INDICATORS` in `models/indicators.py` (and `ABOUT` text) | `catalog()` inserts code-only graphs after their topic's last graph until a reviewer edits or removes them |
| **A page** | Low | New `dashboard/pages/<name>.py` + one entry in `PAGES` | Sidebar (filtered by permission), routing, permission gate on layout and every callback, activity log |
| **Sources on a view of table data** | Low | `models.sources` (`series_sources`, `category_sources`, `stitched_sources`, `table_source`) + `sources_view.sources_list` / `source_line` / `markdown_pdf_link` (section 5.9) | Pages, PDF links at the right page, the change request for tables added later |
| **A published report** | None | Report Library → Publish (any PDF from My files or uploaded); root adds annual reports there | The library, the viewer, reviewers' alert |
| **A report that extracts cleanly** | None | Report Library → Template: download the Word or Excel template, write, export to PDF, **Check a PDF**, publish | The import pipeline reads every table with its page |
| **A new annual report's data** | None (root + a reviewer) | Report Library → Annual reports: add the PDF, **Extract its tables**, then a reviewer approves the draft request | Every page: the new edition's tables, with sources at their PDF pages |
| **Open a file in the dashboard** | Low | Link to `sources_view.viewer_href(doc=|pub=|file=|grave=, page=)` with `dcc.Link` (same tab, never `target="_blank"`: the viewer's Back button returns; DataTable markdown uses `link_target: "_self"`) | `pages/viewer.py`: PDF.js for PDFs, a preview for spreadsheets |
| **A report PDF** | None | Put it in `SOURCE_PDF_DIR` (default `pdf/`, committed) under the file name its report recorded (`hds_reports.source_file`); a PDF with no data appears in the Report Library's Annual reports tab as "Never extracted" | Every source link and the PDF library; the fingerprint check |
| **A tab on a page** | None–Low | One more `Subpage(...)` in the page's `subpages([...])` list | The tab bar, switching, `?tab=` links, keyboard navigation (section 5.8) |
| **A forecast formula** | Low | A `Formula(key, label, description, fit)` in `models/forecast.py:FORMULAS`, and its place in `_PREFERENCE` | "Auto" back-testing, Trends, Topics forecasts, the assistant's `forecast` tool, the forecast-working panel and PDF appendix |
| **A chart type** | Low–Medium | An entry in `dashboard/theme.py:CHART_TYPES` and a branch in `restyle` | Every chart-type picker, PDFs |
| **An AI provider** | Low | Subclass `Provider` in `ai/providers.py`, add to `PROVIDERS` and `DEFAULTS` | The assistant, write-ups and AI scans (all call `complete_json`) |
| **An assistant tool** | Low–Medium | Method on `_Tools` + entry in `_tool_list` (`dashboard/assistant.py`); change tools also need `guard.ACTIONS` + `_require` | Screening, logging, the system prompt's tool list (automatic) |
| **A permission** | Low | Add to `PERMISSIONS` and `PERMISSION_LABELS` (`auth/users.py`), use as a page's `PERMISSION` or `can("...")` | Gates, sidebar, No access page wording |
| **A setting** | Low | Field on `Settings` + line in `.env.example` | Everywhere `settings` / `cfg` is passed |
| **An activity-log category** | Low | Add to `auth/audit.py:CATEGORIES` | Activity log filters and labels (unknown categories are stored as `ui`) |
| **The official logo** | None | Drop `usps-logo.svg` (or `.png`/`.webp`) in `dashboard/assets/brand/` | Sidebar, login, assistant |
| **A stylesheet or script** | None | Drop a file in `dashboard/assets/` | Dash loads every asset automatically on **every** page (scripts stay CSP-safe because they're files); a page-specific script must check a marker before acting, as `signin.js` does |
| **A font** | Low | Add it to `FAMILIES` in `scripts/fetch_fonts.py` and run it | `assets/fonts/fonts.css` (never link a font from another site: the CSP names only `'self'`) |
| **Privacy notice wording** | None (settings) / Low (template) | `PRIVACY_CONTACT`, `SIGNIN_NOTICE`, retention settings fill it in; the template is `dashboard/privacy.py:PAGE` | `/privacy`, the sign-in page |
| **The job backend** | Medium | Replace `utils/jobs.py` keeping `submit`, `status` (owner-checked) | AI scans, assistant runs |
| **A dropdown → command hub** | Medium | `dashboard/command_hub.py` (trigger + stores; `catalog()`), read `Input(hub_id, "data")` | `assets/command_hub.js` overlay, Ctrl/Cmd+K |
| **"Save to My files" on a chart** | Low | `library_view.save_button(prefix)` + `register_save_chart(...)` | My files (reopens as a live chart) |
| **A Graphs tab on a page that picks a table** | Low | `table_graphs.gallery(prefix)` in a `Subpage`, and `table_graphs.register(app, repo, prefix, inputs, load, page=, name=)` with a `load` that returns `Loaded(from_cells(repo.get_chart_cells(...)), mode)` (section 5.11) | The big graph and its cards, the source line, Save to My files, the page's permission |
| **Something the AI pop-up knows about a page** | Low | Add the picker's session-storage key to `PICKS` in `dashboard/ai_chat.py` and `assets/aio.js`, and a branch in `ai_chat.read_context` that resolves it against the data (never trust the value) | The page summary sent to the model with every pop-up question |
| **A page the assistant can open for the user** | Low | An entry in `dashboard/assistant.py:OPEN_VIEW_PAGES`; if it takes a table, read `pick` in its layout and apply it on the first call only (see `dashboard/printed_tables.py:table_catalog`) | `open_view` buttons |
| **An assistant test case** | None | A `Case` in `scripts/assistant_eval.py:CASES` (question, expected numbers/words/tools); `scripts/ai_feedback.py` lists thumbs-down answers worth turning into cases | The test set run before and after AI changes |
| **A follow-up suggestion** | None | A rule in `dashboard/assistant.py:followups` (which tools ran → which question) | The buttons under the last reply |
| **A link from a renamed or re-measured table to its history** | Low | A `Link` in `models/table_links.py:LINKS` (the newer table's title_key, row and column, and a `From` per place older reports printed it, with its conversion); `scripts/link_finder.py` suggests them by matching values, `scripts/check_links.py` checks them (section 5.12) | Trends, the Category tracker, Topics, title-wide table graphs, sources, Data Quality → Revisions, the report importer's checks |
| **A kind of Dashboard card** | Low | A kind in `models/dashboard_layout.KINDS` (+ `KIND_SIZES`; a chart style in `STYLES`), a renderer in `dashboard/dashboard_cards.render`'s table, and its picker item in `pages/dashboard.add_catalog` / `card_from_pick` (section 5.13) | Every person's Customise picker; `validate` keeps it safe |
| **An insight rule or guard** | Low | `models/insights.py`: a field in `score`, a ranking in `RANKINGS` (+ `_measure`), or a flag in `FLAGS` / `flags` (section 5.13) | Trends → Insights, the Dashboard's Top insights card, the next scan |
| **A kind of table graph** | Low–Medium | A rule in `models/table_charts.recommend` that adds a `Chart(kind=...)`, a builder in `dashboard/table_graphs.figure`, and a `KIND_LABELS` entry (section 5.11) | Every Graphs tab whose tables suit it |

**Not plug-and-play** (touch several files and need care): a new change-request operation, a new My files kind, a new
role, schema changes, anything in the request pipeline (security, auth, sync), the Topics stitching rules.

---

## 5. Recipes

### 5.1 Add a page

1. Create `dashboard/pages/<name>.py`:

   ```python
   """One-line purpose. Then: what each callback reacts to and updates ("Input -> what changes")."""
   from dash import Dash, Input, Output, html
   from dashboard.components import Subpage, about_card, page_header, panel, subpages
   from dashboard.state import STATE_INPUTS
   from models.repository import AnalyticsRepository, HdsFilters

   PATH = "/my-page"
   NAME = "My page"
   ICON = "◇"
   SECTION = "Workspace"           # Explore | AI | Workspace (the default) | Data changes | Administration (pages/__init__.py:SECTIONS)
   PERMISSION = "workspace"        # explore | workspace | ai | contribute | review | manage_users | audit ...

   def layout(tab: str = "", **_kwargs) -> html.Div:
       """Tabs: Main (the working view) and About. `tab` is the URL's ?tab= (untrusted; subpages ignores unknown keys)."""
       return html.Div([
           page_header(NAME, "One sentence: what the page is for."),
           subpages("my-page", [
               Subpage("main", "Main", [panel("Title", html.Div(id="my-page-body"))]),
               Subpage("about", "About", [about_card("About my page", ["How it works, why, what to look for."])]),
           ], tab),
       ], className="stack")

   def register_callbacks(app: Dash, repo: AnalyticsRepository) -> None:
       """Callbacks: filter state or refresh -> the body."""
       @app.callback(Output("my-page-body", "children"), *STATE_INPUTS)
       def body(filter_state, _refresh):
           """Filters / Refresh data -> the body."""
           filters = HdsFilters.from_state(filter_state)
           ...
   ```

   Optional: `NAV = False` (no sidebar link), `PATH_TEMPLATE = "/x/<id>"`, `PARENT` (sidebar entry to highlight),
   `warm(repo, filters)` (fill the cache at start-up).
2. Add it to `PAGES` in `dashboard/pages/__init__.py` (sidebar order).
3. **Lay it out as tabs** (section 5.8): a short header, the working view as the first tab, explanation in an About tab last,
   starting with `how_it_works` (how to use the page).
   Add the page and its tabs to `ROOT_TABS` in `tests/test_subpages.py` and to `PAGES` in `scripts/subpages_check.py`.
4. Data-bound callbacks take `*STATE_INPUTS` (the filter state is always `{}` now; keep taking it).
5. If one callback needs **more** than the page's permission, check `can("<permission>")` inside it and `audit(...)` the refusal.
6. Add a role test in `tests/test_auth.py`: the page and its callbacks are refused below its permission.
7. Run `scripts/subpages_check.py` (and `scripts/csp_check.py` if the page has anything unusual in the browser).

### 5.2 Add a query

Add a method to `AnalyticsRepository` (`models/repository.py`): bind values with `?`, query `v_hds_values` for anything
year-based, keep "newest edition wins" (`QUALIFY row_number() ... = 1`), return Polars. Results are cached by
(SQL, params) and the cache clears on every version switch. Pages call the method; they never touch DuckDB.

### 5.3 Add a setting

Field on `Settings` with its env var and default (use `_env_bool` / `_env_int`), a commented line in `.env.example`, and a
row in README's configuration table if operators need it. Tests build settings with `dataclasses.replace(Settings(), ...)`.

### 5.4 Add a forecast formula

Write `_my_formula(x, y) -> Fitted` next to the others in `models/forecast.py` (it must estimate its numbers from the
series and explain them for the working panel), register `Formula("key", "Label", "One-line assumption.", _my_formula)`
in `FORMULAS`, and add the key to `_PREFERENCE` (simpler formulas first, they win ties). Add tests in
`tests/test_forecast.py`. Everything else (auto selection, back-test table, PDFs, the assistant) picks it up.

### 5.5 Add an AI provider or assistant tool

See `docs/AI_ASSISTANT.md` §10. A tool that changes anything needs an action in `guard.ACTIONS` and `self._require(...)`, and makes
requests only through `_save`. `_require` records a refusal in the chat's turn record (`_asked`, `guard.TurnLog`), so the user's
"yes" can confirm it; a refusal of your own (as `_request_action` does for an unnamed request number) should call `self._asked(what)`
with a plain description written by code (never the model's words) for the same reason. Requests go through `_save`, which prepares them for the user's Save / Submit button (never create one directly). A tool that reads
published values should return `cites` (`verify.cite`), so the year/row check and the "Printed in:" links cover it.

Gotcha: the chat log is drawn twice (the AI assistant page and the pop-up), so any button inside it needs a pattern id with
`"where": "page" | "aio"` (see `ai_chat._rating`, `_proposal_card`) and a shell callback in `ai_chat.register` that checks the
account itself. Message positions in those ids come from session storage: re-check them on the server.

### 5.6 Add a change-request operation (not plug-and-play)

1. Builder function and docstring entry in `models/changes.py`; add to `OP_LABELS`.
2. `describe`, `kind_of`, `table_id_of` if relevant.
3. `check` / a `_check_*` function: what the author and reviewer should see; mark blocking problems.
4. `apply` → an `_apply_*` that writes **only to the connection it's given** (the copy) and tags rows with `change_id`.
5. Preview in `dashboard/change_view.py` so reviewers can see it.
6. Tests in `tests/test_changes.py`: apply, conflict, check, publish and rollback.

### 5.7 Add a schema change

Add idempotent DDL to `VERSIONING_SQL` in `models/schema.py` (`CREATE ... IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`).
It runs on the **copy** at the next publish (`DataVersions.publish` → `migrate`), not on the live read-only file. Until
then, the repository must cope with the column or table being missing (or publish a change to carry the migration).
Update `utils/mock_data.py` so mock mode has it too.

### 5.8 Sub-page tabs

Every page (except the AI assistant) puts a tab bar under a short header: `components.subpages(group, [Subpage(key,
label, content, badge=None), ...], tab, steps=False)`. How it works and the rules:

- **All tabs' content is in the layout from the start, only hidden.** Component ids, callbacks and what people picked survive
  switching tabs, and callbacks don't know or care which tab is open. Don't move a component into a tab that isn't always drawn.
- **One clientside callback switches every page's tabs** (`layout.register_shell_callbacks`, `assets/subpages.js`), by the
  pattern-matching ids `{"type": "cx-tab" | "cx-panel" | "cx-goto", "group": <page>, "tab": <key>}`. It keeps `?tab=<key>` in
  the address bar (the first tab leaves it out) and resizes charts in a newly shown panel.
- **The page reads the tab from its layout's `tab` keyword.** It's untrusted: `subpages` only ever compares it with the keys
  it was given, and an unknown key opens the first tab.
- **Role-dependent tabs:** pass `None` instead of a `Subpage` (e.g. Roll back for non-root); the tab and its components aren't
  drawn at all. If another callback outputs to a component inside a role-dependent tab, render a hidden placeholder with that
  id for the other roles (see Requests' `req-badge-review`).
- **Switching tabs from a server callback:** output `subpage_tab_id(group, key)`'s `n_clicks` = `bump_clicks(current)` (the
  Category tracker row click and Add data's step 2 do this).
- **Context lines:** a tab that shows results of choices made on another tab starts with `context_line(id)`, filled with
  `showing(title, detail, ...)`.
- **Steps:** `steps=True` numbers the tabs; end each step with `step_nav(group, here, back=..., next_=...)`.
- **Shared content under several tabs** (Topics' All, Requests' three lists): marker panels plus a CSS rule in
  `assets/subpages.css`; prefer separate content per tab unless it would be drawn twice.
- **Badges:** `Subpage(..., badge="<id>")` draws an empty count a callback fills (`To review`, `Locked`).
- **About tabs start with "How <page> works"**: `components.how_it_works([(heading, text), ...], page=...)`, numbered steps that
  start folded. Write it about *using* the page (what you can click, choose or type, and what you get back), with the controls'
  on-screen names; describe tables generally, not by name. Shared controls use the shared sentences (`PICK_ONE`, `PICK_MANY`,
  `CTRL_K`, `CHART_TYPE`, `CHART_HOVER`, `SAVE_CHART`, `SORT_TABLE`, `OPEN_PAGE` in `components.py`). **When you change a page's
  controls, labels or outputs, update its steps in the same change.** The page's own background ("About …" card) follows it.
  `tests/test_subpages.py` checks every About tab has the card, first, folded.

### 5.9 Show where a view's numbers come from

Any view that shows table data shows its sources (a rule in `CLAUDE.md`):

1. Find the printed tables with `models.sources`: `series_sources(repo, title_key, rows, measure, filters)` for a Trends
   series (the same values the chart uses), `category_sources` for every printing in one measure,
   `stitched_sources(repo, df)` for a Topics graph (`iv.compute` already fills `view.sources`), `table_source(repo, table_id)` for one table.
2. Render them with `dashboard.sources_view`: `sources_list(sources, available)` (newest first, long lists fold) on the numbers
   tab, `source_line(sources, available, "<where the list is>")` under the chart, `markdown_pdf_link(...)` for a DataTable cell
   (`components.data_table` already gives every table `markdown_options={"link_target": "_self", "html": False}`, so the
   link stays in this tab; a table built another way needs the same). `available = source_library().available()`.
3. Links go to `pdf_href(report_id, page)` (opens at the page) or `pdf_href(report_id, download=True)`; never build a file path.
4. Page numbers are positions in the PDF file (1-based), as recorded at extraction (`hds_tables.page_start`/`page_end`), which is
   what `#page=N` opens; they're not the page numbers printed on the paper.

### 5.10 The Report Library, the import pipeline and the viewer

- **Documents** (`models/documents.py`): `DocumentStore.publish/mark_reviewed/remove/restore/delete` each take the acting
  `User` and check its permission; bytes are stored once under their SHA-256 in `uploads/published/`. Categories: `annual`
  (root) and `user` (anyone, ★ until reviewed).
- **Import** (`models/report_import.py`): `extract()` reuses `etl.pdf_tables` + `etl.normalize` exactly as the original load
  did; `save_extraction()` stores the result by SHA-256; `import_op()` makes the `import_report` operation;
  `run_import()` does all of it as a background job and saves a **draft** request. `changes._apply_import` writes it at
  approval after re-verifying the fingerprint (`DataService(imports_dir=...)`). Imported editions record the PDF's store name
  in `hds_reports.source_file`; `SourceLibrary` finds it in the document store. User-report editions are `UR-<id>`.
- **Viewer** (`pages/viewer.py`): add a new kind of file by resolving it (with an access check) to a same-origin PDF URL and
  calling `_pdf_frame`. PDF.js options live in `scripts/fetch_pdfjs.py` (CONFIG_JS); upgrade by changing VERSION and SHA256.
- **Report template** (`models/report_template.py`): `RULES` (the format the extraction reads, in plain words), `check_pdf` /
  `check_bytes` (a dry run of `report_import.extract` that explains problems via `ISSUE_HELP`), and `TEMPLATES` (the files served
  at `/library/template/<name>`). `scripts/build_report_template.py` writes the Word template as raw Office XML (no extra
  dependency), the Excel template with openpyxl, exports both with LibreOffice, and fails unless every example table extracts
  with its units, groups and values; the Word template was also checked through Microsoft Word's own PDF export. If the
  extraction's rules change (`etl/pdf_tables.py`, `etl/normalize.py`), update `RULES` and rebuild.
- **Editing documents** isn't built: **TipTap** (an open-source, self-hosted rich-text editor) was the chosen direction for
  write-ups and memos, and is on hold. Cloud editing (Microsoft 365 / Google Workspace) can be added later behind the same
  "the dashboard keeps the file and the permissions, the editor borrows it" idea; nothing here assumes a cloud provider.

### 5.11 The Graphs tab (a whole table as a set of graphs)

Trends' **As printed** tab (`dashboard/printed_tables.py`, formerly the Table Explorer) has a gallery under the printed table,
Make a graph draws the person's own data with it, and Trends has the same gallery on its Over time tab (forecasts when Forecast is
ticked): the picked table drawn as one big graph with the table's other graphs as cards below; clicking a card swaps it
with the big graph. Three layers:

1. **`models/table_shape.py`** reads a table's cells (`AnalyticsRepository.get_chart_cells(table_id=|title_key=)`) as rows ×
   measures × years. It repairs two extraction faults **when reading** (the data isn't changed): years left inside the column
   header ("Pieces Per Household Per Week | 1987 Financial:" → measure + 1987, `split_column`), and cells whose column header
   was replaced by a row-group heading ("Merchants:" → the same column's real header, `_restore_headings`). Rows are matched
   across reports by their tidied label (the group only when a label repeats in one printing); measure spellings that differ
   only by case, spacing or line breaks are merged; `newest` marks the value the newest report printed for each row, measure
   and year. Totals ("Total …") are found and kept out of graphs beside their parts.
2. **`models/table_charts.py`** decides which graphs suit the table (`recommend(shape, mode)`, modes `table` / `years` /
   `forecast`): bars, lines, every column side by side, split to 100%, shares, change, heat map, forecast, plus one graph per
   row group; at most 12. Forecasts only use rows with `fc.MIN_POINTS` years that are still printed (`STALE_YEARS`); columns
   that can't be forecast are named in `Plan.notes` instead of drawing an empty chart.
3. **`dashboard/table_graphs.py`** draws them (`figure(shape, chart, mini=...)`) and runs the tab. Cards are fixed slots
   (`<prefix>-tg-card-<i>`) whose contents change, so a click is a plain n_clicks input and the callback can be fired in tests
   with `tests/test_auth.py:_fire`. The order of graphs lives in `<prefix>-tg-order` (browser memory, untrusted): it's used
   only when it names exactly the current table's graphs. Long tables get taller graphs (`_category_height`); with more than
   eight rows only the largest are coloured (`COLORED`), the rest grey; the left margin is sized from the longest label.
   A page can add a **lead** chart of its own (`Loaded.lead = Lead(figure, title, blurb, sources=...)`): it's the big graph
   whenever an input changes, sits among the cards (key `LEAD`) after a card click, and swaps like any card; controls that
   apply only to it go in `gallery(..., lead_actions=...)`, shown only while it's up top. Trends uses it for the picked rows.

To add a **graph kind**: a rule in `recommend` that appends a `Chart(key, kind, title, blurb, measure=, group=)` (keys must be
unique and stable for the same table), a builder in `figure`'s table returning `(figure, height)`, and a `KIND_LABELS`
entry; `_mini` turns any figure into a card preview, and `key(fig)` reads the card's key from the preview's traces (the Topics
cards' swatch-and-name style: give each trace a `name`, a colour and, for parts of one row, a shared `legendgroup`; mark grey
remainder traces `legendgroup="other"` or name them "Other rows (n)"). `tests/test_table_graphs.py` draws every kind big and small.

### 5.12 Linked tables: joining the redesigned FY2024/FY2025 reports to their history

The FY2024 report redesigned the study and FY2025 changed it again: tables were renamed, rows relabelled, national totals in
billions became pieces per household per year, weekly figures became yearly, and some categories were merged. Without help
every series stops at 2023 under its old title. `models/table_links.py` joins them **in the newest reports' layout**:

1. **`LINKS`**: one `Link(title_key, row, measure, sources)` per series a newer table prints. Each source is a `From(title_keys,
   rows, measures, convert, before)` (aliases, earlier wins within a report; only reports before `before`) or a `Sum` of
   several (categories the new report merged). `convert` is `SAME` (renamed), `HH_BILLIONS` / `HH_MILLIONS` (national totals
   ÷ households), or `WEEK` (× 52). For each year the newest report wins; between sources from one report, the earlier.
2. **`households(repo)`**: the household count per year: the reports' own ("Total Households" of the internet-access table,
   FY2024 Table 1.4, FY2025 Table 1.3, via `get_household_counts`), else `CENSUS_HOUSEHOLDS` (Census Bureau HH-1 via FRED
   TTLHH; the reports' counts are these same figures). Converted values cite the household table as a source.
3. **`repair_year`**: FY2024+ cells whose year sits in the column heading ("2019 All Households") get a real year.
4. **`build(repo)`** turns all that into rows shaped like `v_hds_values` (pointing at the table each number was *printed* in,
   so sources and PDF links stay true) plus `link_kind`, `link_how` (one sentence), `link_value`, `link_units`,
   `link_hh_report`/`link_hh_table`; and the cells the year repair replaces. `AnalyticsRepository._links()` builds them once per
   data version and registers them on every cursor (`DuckDBManager.set_relations`: in memory, never written).
5. **Reading**: cross-report queries read `repository.LINKED` (printed values + linked rows − replaced cells); one printed table
   (Trends → As printed, `get_table_grid`, `get_chart_cells(table_id=...)`) reads `v_hds_values` and stays as printed. Ties between a
   printed and a linked value of the same report go to the printed one (`link_how NULLS FIRST`).
6. **Showing it**: Topics graphs reading a link target get a warning, a **Printed & converted** tab (`iv.comparison`,
   `iv.households_used`) and the `EXPLAINED` text in About; the Dashboard and Trends show `WARNING`; `revisions(repo)` feeds Data
   Quality → **Revisions**; `import_checks` flags a new report's changed numbers and renamed-looking tables in its draft request.

To add a link: run `scripts/link_finder.py` (candidates whose values agree in the years both printed, under each conversion),
add the `Link`, run `scripts/check_links.py` (every link's years, and its gap to the newer table's own printing; drop links
that disagree beyond rounding), and point any Topics graph at the newer title. Keep `tests/test_table_links.py` green.

### 5.13 The customisable Dashboard and Trends → Insights

**Dashboard.** A person's Dashboard is a list of cards (`models/dashboard_layout.py`): `tile` (a Topics line, or the sum of
several), `chart` (lines of one Topics graph in a `STYLES` style), `movers`, `changes`, `insights`. Everyone starts on
`DEFAULT`; `LayoutStore` (in `workspace.db`) keeps a layout once its owner changes it, keyed by the session user's id.
`validate` rebuilds every layout from known values before it's drawn or saved, so the browser can't smuggle anything in.
`pages/dashboard.py` draws it through `dashboard/dashboard_cards.py` (`Board` = the graphs' views, the year, the insights scan)
and handles Customise: the Add a card command hub (`add_catalog`, values `tile|<graph>|<line>`, `chart|<graph>`, or a list's
kind), each card's pattern-id buttons (`dash-act`: left, right, size, edit, remove), the edited card's lines hub / style /
size, Reset. Every change bumps `dash-rev`, which redraws. Card ids are positions (`c1`…), renumbered on save.

**Insights.** `models/insights.py` scores every series (`AnalyticsRepository.get_series_points`: every table, row and column,
linked rows included, one value per year; plus every Topics line): move, surprise against the forecast fitted to the earlier
years, next year's outlook, and its revision since the previous scan. `InsightService` runs `scan` in a daemon thread once per
data version (at start-up when `INSIGHTS_ON_START`, and whenever the tab is opened after a publish), writes
`<data>/insights/insights-vNNNN.json.gz` (KEEP newest) and serves `latest()`. Each saved scan records `insights.FORMAT`;
**bump FORMAT whenever `scan` adds or changes a row field a page reads**: a scan saved in an older format is shown until a
background scan redoes it (`InsightService.current` / `ensure`), so a code update never leaves the Outlook or Insights reading rows
without the fields they need. `rank` orders rows (by move, surprise or
revision; rises/falls; every table or Topics only; flags and stale series left out unless asked) and folds duplicates
(the same numbers printed twice). `dashboard/insights_view.py` holds two Trends tabs, registered by `trends.py` through its
gated app: **Insights** (one line of controls, the colour key, ticker, mover cards and five graphs: biggest rises and falls,
how everything moved, which sections moved, forecast against outcome, Topics small multiples) and **All series** (the ranked
table, following the same controls). Colours live in `insights_view.COLOURS` (green rose, red fell, blue forecast, amber
check first, purple carried over, grey no change; text uses each hue's darker ink) and are explained by `colour_key()` on
Trends' About tab. Red and green aren't separable by colour alone for many readers, so every use also carries direction by
sign, arrow, position (left/right of zero) or marker shape. Each row links to `insights.series_href`
(`/trends?tab=chart&pick=&measure=&row=`, checked by Trends).
A full scan of the real data (~47,000 series) takes about 25 seconds.

### 5.14 The Dashboard's Outlook and What if, and Make a graph

**One page.** The Dashboard (`pages/dashboard.py`) has five tabs: **Outlook** (`dashboard/outlook_view.py`), **Topics**
(`dashboard/topic_cards.py`, the old `/topics` page's cards; `/topics` redirects with `MOVED_FROM`), **My dashboard** (the cards
of §5.13, now with a lighter `DEFAULT` and the `small` chart style drawn like a Topics card), **What if**
(`dashboard/whatif_view.py`; `None` for accounts without `ai`) and About. The Table Explorer became Trends' **As printed** tab
(`dashboard/printed_tables.py`, same `tables-*` ids, `/tables?pick=` → `/trends?tab=printed&table=`), and Overview's PDF list is
the Report Library's Annual reports tab (`/overview` redirects there).

**Outlook.** The insights scan (`models/insights.py:score`) forecasts every series `HORIZON` (10) years from the year after the
data's newest year (`path_years`, `path`, `path_low`/`path_high`, `outlook10_pct`, `error_pct`) and `classify` sorts it: rising
(≥ `RISE_PCT`%, or `POINTS` for a share), declining, steady, or uncertain (fewer than `MIN_HISTORY` years, nothing recent, a
survey-method or non-answer row, a straight line run into zero or a share's 0/100, beyond `BEYOND`%, or a big move the formula
can't back up). `models/outlook.py` ranks a class (confidence-weighted, Topics lines first, the same printed numbers once:
compared by their last three values), counts, and writes the summary: `InsightService` asks the configured model once per scan,
after saving it (`state.writing`), from `outlook.facts` only, keeps it only if `verify.unverified` finds nothing, and stores it
as `summary-vNNNN.json` (pruned with the scans); otherwise the tab shows `outlook.plain`. The small graphs are
`sparkline.projection` (history in grey, forecast dashed in the class colour over its shaded range; with `base=`, a scenario's
own forecast dashed in grey).

**What if.** `models/scenarios.py`: `DRIVERS` (six Topics lines), an assumption `{driver, change_pct, by_year, why}` against the
driver's own forecast, phased in by `ramp`. `sensitivity` is the correlation and elasticity of year-to-year percentage changes
(levels would link any two trending series); a series follows the changed driver it tracked most closely if |r| ≥ `MIN_R`
over `MIN_OVERLAP` changes, elasticity capped at `MAX_ELASTICITY`, and never falls below `MIN_FACTOR` × its own forecast;
only series with a solid class of their own are moved. `effect_pct` is measured against the larger of the series' own
forecast and its level today, so a loss is never more than 100%. `parse` (the AI → assumptions, rebuilt by `clean`) and
`story` (number-checked) run in an owner-only `utils/jobs` job; sliders redraw at once without the AI. `AI_WHATIF_PER_HOUR`
is an in-process throttle like `AI_EXPLAIN_PER_HOUR`. The CSV escapes cells that start with `= + - @`.

**Make a graph** (`pages/builder.py`, replacing the Graph builder): a paste or upload is read with `models/tabular.py` into
chart cells kept in `mg-data` (browser memory) and rebuilt by `frame` on every use; a published table is read like Trends.
Both go through `table_graphs.register` (prefix `mg`); Let the AI pick (`ai`) chooses among `recommend`'s charts in a job and
sets `mg-pick` / the gallery's `show` store. Propose as a Topics graph builds an `Indicator` from a published table's column
and rows and saves a **draft** `put_indicator` request. Graphs aren't edited any more: a topic page's About tab offers
"Propose retiring this graph" (`remove_indicator`, draft, `contribute` checked in the callback). Old graph drafts in My files are
kept (kind `graph`) but no longer open anywhere.

---

## 6. Impact map: if you change X, it affects Y

| If you change… | It affects… | Watch out for |
|---|---|---|
| `auth/users.py:PERMISSIONS` | Every page gate, callback gate, sidebar, `assignable_roles`, assistant tools, README role table, `tests/test_auth.py` | Never compare role names in code; update `PERMISSION_LABELS` and `docs/SECURITY_MODEL.md` §5 |
| A page's `PERMISSION` | Who can open it and run **all** its callbacks | Viewer-visible pages with AI or write actions need in-callback checks |
| `dashboard/security.py` (CSP, headers) | Every page | Run `scripts/csp_check.py`; Plotly needs `'unsafe-eval'` |
| Adding inline JS or `on*=` handlers | CSP blocks them | Put JS in `dashboard/assets/*.js` |
| `dashboard/auth.py` (sessions, `require_login`, throttles) | Every request | Tests in `test_auth.py`, `test_security.py`; security doc |
| `SECRET_KEY` | Cookies (everyone signed out), audit HMAC (verification breaks from the start), Drive tokens (unreadable) | Set it once per install; back it up |
| `models/repository.py` queries | Pages, Topics, PDFs, assistant answers, cache keys, `warm()` | Keep `?` binding; "newest edition wins"; `_row_key` and its SQL must agree |
| `models/indicators.py` `Indicator`/`Line` fields | Stored JSON in `hds_indicators` (every published graph) | `from_dict` raises on **unknown** fields and `catalog()` silently skips definitions it can't read: **adding** a field with a default is safe; **renaming or removing** one hides published graphs. Migrate stored definitions via a change request |
| Seed `INDICATORS` text | Unedited built-in graphs follow the code; edited ones keep their published version | New seed graphs appear automatically until a reviewer edits or removes them |
| `models/forecast.py` | Every forecast, back-test, the "auto" choice, PDFs, write-up facts, assistant numbers | `tests/test_forecast.py`, `test_forecast_explain.py` |
| `models/changes.py` apply/check | What publishing writes; what reviewers see | Must write only to the copy; conflicts must raise `ChangeConflict` |
| `models/schema.py` | Versions (migrated on next publish), mock data, ETL | See §5.7 |
| `dashboard/theme.py` palette (`SERIES` order) | Every chart's colours | The order is validated for colour-blind separation: don't reorder casually |
| `dashboard/indicator_view.py` | Topic pages, PDFs, write-up facts, the assistant's report tool | They're meant to match: change once here |
| `ai/agent.py` (loop, reply tidying, number check) | The assistant page, the pop-up, explain mode | `tests/test_ai_upgrade.py`, `test_assistant.py`; then `scripts/assistant_eval.py` against the real model, before and after |
| `dashboard/ai_chat.py` (shell callbacks) | Every page for every account with `ai` or `explain` | Each callback checks the permission itself; keep store ids in step with `pages/assistant.py` |
| `models/dashboard_layout.py` (`DEFAULT`, `validate`, kinds, sizes) | Every account's Dashboard (saved layouts are re-validated, so a removed kind or graph quietly drops that card) | Keep `DEFAULT` valid against the built-in graphs (`tests/test_dashboard_page.py:LayoutTest`); changing a size's columns changes everyone's layout |
| `models/insights.py` (scores, flags, `rank`, `classify`) | Trends → Insights, the Dashboard's Outlook tab and Top insights card, What if | Old scans on disk keep their fields: a new field must tolerate being missing (`row.get`); bump nothing else |
| `models/table_links.py` (`LINKS`, conversions, household counts) | Every cross-report view (Trends, Category tracker, Topics, Dashboard, title-wide graphs), sources, Revisions, report import checks | Run `scripts/check_links.py` against the real data; a link that disagrees with the newer table's own printing joins two different things. Never write link rows to the database |
| `models/table_shape.py` / `table_charts.py` | Every table gallery (Trends' As printed and Over time tabs, Make a graph) | `tests/test_table_graphs.py`; check a change against real tables (the extraction's quirks are many), not only mock data |
| `ai/guard.py` lock patterns | Accounts get locked on a match | Check against every distinct text in the real data and every tool message (no match allowed); else use "warn" |
| `ai/guard.py:ACTIONS` | Which assistant actions the user's words unlock | Tests in `test_guard.py`, `test_assistant.py` |
| `dashboard/assistant.py:system_prompt` | Model behaviour | Enforce anything important in code too |
| `auth/audit.py` fields or signing | Every existing entry's HMAC | Changing `FIELDS` or `_sign` breaks verification of old entries |
| `utils/jobs.py` | AI scans and write-ups, What if, report checks, assistant runs | Keep owner checks and `jobs.shown` for errors |
| `STATE_INPUTS` / `dashboard/state.py` store ids and input helpers | Every data-bound callback, every callback that reads a browser value | Keep the helpers total: junk in, a safe empty value out |
| `requirements.txt` | Install, security posture | Pin exact versions; run `pip-audit` |
| What's logged or stored about people, retention periods, or a new external service | The privacy notice and `docs/SECURITY_MODEL.md` §12 | Update `dashboard/privacy.py` in the same change: the notice must stay true |
| Registering a page callback on the real `Dash` app instead of the `app` the page is given | It runs without the page's permission check **and** shows in every role's callback map | Always use the `app` passed to `register_callbacks` |
| `UPLOADS_RETENTION_DAYS`, `models/retention.py` | Which files start-up deletes | Never touch `uploads/library/` (My files) |
| `hds_tables.page_start` / `hds_reports.source_file` | Every source link and the PDF library | Pages are PDF file positions; renaming a PDF on disk breaks its link (the Report Library shows it as "not on this server") |
| A tab's key | Its `?tab=` links (bookmarks, links the assistant or docs give) and `tests/test_subpages.py` | Keys are part of the URL: rename only with care |
| `components.subpages` / `assets/subpages.js` / the shell's clientside callback | Every page's tabs | Run `scripts/subpages_check.py --flows` |

---

## 7. Data model and versions

- **HDS tables** (`models/schema.py`): `hds_reports`, `hds_tables`, `hds_values` (one row per cell, long form),
  `hds_issues`, view `v_hds_values` (adds `data_year`). Version history adds `hds_changes`, `hds_value_history`,
  `hds_indicators` (Topics graphs as JSON) and `change_id`/`source` columns.
- **Identity:** a table is `<report_id>:<table_number>` (e.g. `FY2024:1.1`); its **title_key** links printings across
  editions; a row's display key is `Group › Row`.
- **Newest edition wins:** when several reports printed the same year, the highest fiscal year's value is used (and every
  value it replaces is listed on Data Quality → Revisions).
- **Linked tables** (`models/table_links.py`, §5.12): older series carried into the FY2024/FY2025 tables in their layout,
  worked out in memory per data version and read through `repository.LINKED`; the stored data is never changed.
- **Versions** (`utils/versions.py`): `data/analytics.duckdb` is version 0 (never modified); `data/versions/vNNNN.duckdb`
  are published versions; `CURRENT` names the live one; `log.jsonl` records publishes and rollbacks. Publish = copy live
  → migrate → apply → checkpoint → atomic rename → move `CURRENT`. A file lock serialises publishers across processes.
- **Split tables:** the extraction stores a printed table it cut into pieces as `<id>`, `<id>#2`, `<id>#3` (`part`). Version 2
  (2026-11-24, `scripts/merge_split_tables.py`, change id `merge-split-tables`) joined the 585 clean cases back into the first
  piece's id (side by side when the rows match, stacked when the columns match); ~70 irregular groups still have `#N` pieces.
  New imports (`models/report_import.py`) still split the same way.
- **Other stores (SQLite, WAL):** `users.db` (accounts, sessions, Drive tokens), `audit.db`, `workspace.db` (requests and
  My files metadata). Uploaded bytes under `data/uploads/`.
- **Mock mode** seeds a deterministic dataset into a fresh temp folder on every boot (versions and requests included).

---

## 8. Conventions

- **Docstrings everywhere:** every module and public function. Pages document each callback as "Input -> what changes".
  `scripts/docstring_check.py` lists what's missing.
- **User-facing text:** plain, friendly English ("That table is no longer published."), shown with
  `components.callout(text, tone="info"|"good"|"warn")`. Errors tell the person what to do next.
- **Pages never touch DuckDB**; they call `AnalyticsRepository` or the models.
- **Permissions:** ask `user.can("...")` / `can("...")`, never compare role names.
- **Logging:** `dashboard.auth.audit(action, category=..., target=..., outcome=..., detail=...)` for anything a person does
  or is refused. Log *which* control or file, never typed values or passwords.
- **HTML outside Dash:** escape every interpolated value (`html.escape`, Jinja autoescape). Never `dangerously_allow_html`.
- **Style:** long lines (~140 characters) and compact expressions; match the file you're in. Type hints on public
  functions. `from __future__ import annotations` at the top of modules.
- **Line endings:** a few files are CRLF (`etl/*.py`, `models/__init__.py`); keep each file's existing style.
- **Dev artefacts:** scripts go in `scripts/`; screenshots go in `screenshots/`, which is gitignored (the checks regenerate it), never a temp folder.

---

## 9. Testing

- **Framework:** stdlib `unittest`, discovered from `tests/`. Run the whole suite before committing; it must stay green.
- **App fixture:** `tests/support.py:MOCK` (mock data, temp users and audit databases, fixed secret). `account(app, role)`
  and `signed_in_client(app, role)` give signed-in test clients.
- **Firing callbacks:** `tests/test_auth.py:_fire` posts to `/_dash-update-component` like the browser does. Use it for
  permission tests: the refusal must hold when the callback is called directly.
- **AI:** script a provider that returns predetermined steps (`tests/test_assistant.py`); never call a real model in tests.
- **Google:** swap `auth.google.transport` for the fake in `tests/test_google.py`.
- **Browser checks:** `scripts/serve_check.py` + `scripts/csp_check.py` / `scripts/screenshots.py`.
- **Junk input:** `scripts/callback_fuzz.py` fires every callback with a value of each wrong type (text, dict, list, huge and
  negative numbers) in every input and state, as root, a viewer and an analyst, and lists any that answer 500.
  `tests/test_security.py:CallbackFuzzTest` runs a quicker sweep (root, two kinds). Rerun the script after adding callbacks.

| Test file | Area |
|---|---|
| `test_smoke.py` | Cache, DuckDB manager, repository queries, routes, every page layout builds, every callback executes |
| `test_dashboard_page.py`, `test_outlook.py` | The Dashboard: cards, each person's layout and its validation, the metrics; the Outlook's classes, What if scenarios, Make a graph |
| `test_trends.py`, `test_insights.py`, `test_table_graphs.py` | Trends (old addresses redirect, Forecast switch, tracker); the Insights scan and ranking; the Graphs galleries |
| `test_table_links.py` | Linked tables: conversions, household counts, year repair, sources of carried-over values, threads sharing the relations |
| `test_auth.py`, `test_security.py`, `test_google.py` | Sign-in, permissions, hardening, Google |
| `test_assistant.py`, `test_ai_upgrade.py`, `test_ai_features.py` | The assistant: the agent loop and tools, native tool calling, the number check, streaming, Stop, follow-ups, ratings, the pop-up and explain mode |
| `test_ai_lock.py`, `test_guard.py`, `test_ai.py`, `test_reports.py` | The injection lock and guard, providers and write-ups, PDF reports |
| `test_changes.py` | Requests, publishing, rollback, uploads, sheet scan |
| `test_indicators.py`, `test_forecast.py`, `test_forecast_explain.py`, `test_chart_types.py` | Topics, forecasts, charts |
| `test_library.py` | My files |
| `test_privacy.py` | Privacy notice, cookie, storage clearing, audit text log, retention, fonts, callback map, `Server` header |
| `test_report_library.py` | The report templates (installed, follow the rules, the example extracts), the PDF check and its advice, template downloads, checks running as their owner; library store and roles, the import pipeline end to end (pages, tamper check), library page by role, reviewers' alert, the viewer's access checks, PDF.js headers |
| `test_sources.py` | Source lookups, the PDF library and its statuses, `/source-pdf` and My files download routes, page links on every page, PDF report sources escaped, chat link rules |
| `test_subpages.py` | The tab component, every page's tabs and deep links, role-dependent tabs, the tabs' callbacks gated |
| `test_command_hub.py`, `test_table_guide.py`, `test_etl.py` | Components, table guide, (retired) extraction |

---

## 10. Gotchas

- **The served database is read-only.** Any write must be a change request applied at publish time.
- **Schema changes reach the live data only at the next publish** (§5.7).
- **Renaming an `Indicator` field hides published graphs** (§6).
- **Callbacks are public endpoints** for any signed-in user: a disabled button protects nothing. Check permissions server-side.
- **`dcc.Store` contents are client-editable** (session storage): validate types and ranges, and never trust a stored
  "already running" or "allowed" flag. The same goes for every Input and State: a hand-made request can send a dict where a
  dropdown sends text. `dashboard/state.py` has the helpers: `as_text(v, limit)`, `as_int(v)`, `as_strings(v)`, `as_dict(v)`,
  `picked_row(active_cell, rows)` (a DataTable's selected row, `{}` if none is valid) and `bump(counter)` (a refresh
  counter + 1). Stores and the repository also refuse ids that aren't whole numbers (`UserStore.get`, `RequestStore.get`,
  `repository._table_id`, which wants text), so junk returns "not found" rather than a database error.
- **Mock mode uses a fresh temp folder per boot**: versions, requests and My files vanish on restart.
- **Column headers aren't always what they seem.** About 830 tables keep their years inside the header text and about 490
  have cells whose header is a row-group heading. The Graphs tab repairs both when reading (`models/table_shape.py`); the
  Trends Column picker still lists those columns as printed (one "column" per year).
- **SQLite WAL files** (`-wal`, `-shm`) appear next to `users.db`, `audit.db`, `workspace.db` (gitignored).
- **`HOST` defaults to `0.0.0.0`** (shared on the network, by design). `DEBUG=true` is refused unless `HOST` is loopback.
- **`etl.load_hds` refuses to run** once `data/versions/CURRENT` exists (`--force` overrides; it only rewrites version 0).
- **Background work** shares a 2-worker pool (`utils/jobs.py`); long tasks there block each other. `jobs.submit(..., owner=)`
  raises `jobs.Busy` once that person has `JOBS_PER_PERSON` (3) jobs waiting or running: catch it where you submit and show
  its message (`callout(str(exc), tone="warn")`), as every current caller does. A failed job's error reaches the person only
  if it was written for people (`ValueError`, or an app-defined `RuntimeError` such as `AIError`; `jobs.shown`); anything else
  is logged with its traceback and shown as `jobs.UNEXPECTED`. Raise `ValueError` with a plain sentence for a refusal you
  want shown.
- **A request's status changes only through `RequestStore`**, under `RequestStore.lock` and from the status it expects
  (`_move`, `MOVED_ON`); `DataService.approve` holds the same lock while it publishes. A new transition follows that pattern,
  or it can race a publish.
- **Show `AIError` text, never the exception chain.** `str(AIError)` is written for people; upstream specifics go in its
  `detail` (logged). Don't put an exception's text in front of users elsewhere either (paths, hosts): log it.
- **Anything that calls a model runs as a job**, never in the callback: start it with `jobs.submit(..., owner=user.id)`, keep the
  job id in a `dcc.Store`, poll with a `dcc.Interval` (the topic page's `draft` / `drafted`, Reports' `build` / `drafting` /
  `finish`). Read the result back on the server with `jobs.status(id, owner=...)`; never trust a result sent from the browser.
- **The CSP allows only Dash's own inline scripts** (`security.trust_scripts_from(server, app.index)`, wired in `create_app`):
  a new inline `<script>` in any response gets no hash and doesn't run (a warning is logged). Put JavaScript in `assets/`.
- **The app holds `data/` files open**: stop it (`.\stop.bat`) before replacing database files.
- **Logs:** `logs/audit.log` is the activity log's appended text copy (rotated daily); `logs/app.*.log` are console output, overwritten on each start.
- **Start-up deletes old files:** sessions ended over 30 days ago, and, when `UPLOADS_RETENTION_DAYS` is above 0 (the default, 0,
  keeps them), upload copies and AI chat folders older than that. My files are never pruned.
- **The sign-in cookie** is `cx_session` over HTTP and `__Host-cx_session` with `SESSION_COOKIE_SECURE=true`; scripts that set it by hand (`screenshots.py`, `csp_check.py`) assume HTTP.
- **Session storage is wiped at sign-out** (and on the sign-in page): don't keep anything there that must survive signing out.
- **Mock mode writes stand-in PDFs** (`utils/mock_data.write_mock_pdfs`) into its temp folder, so source links work there; live mode
  reads `SOURCE_PDF_DIR`. `scripts/serve_check.py --live` shows the real PDFs.
- **Registered relations are shared by every thread's cursor** (`DuckDBManager.set_relations`, the linked-table rows). A Polars
  frame converts itself to Arrow when registered, and two threads converting the same frame at once fail with "RuntimeError:
  Already mutably borrowed", so `set_relations` converts each frame to an immutable Arrow table once and cursors register that,
  under the lock (`tests/test_table_links.py: test_many_threads_opening_cursors_at_once`). Register anything new the same way.
- **Hidden tabs still run their callbacks** (their components are in the page): a heavy callback on a rarely used tab costs
  the same as before the tabs existed.
- **"First load" isn't `ctx.triggered_id is None`.** On a full page load the shell's `refresh` callback (it writes
  `REFRESH_STORE`) can reach a page callback before that callback's own initial call, so the first call arrives with a trigger.
  Anything that must happen once per page load, such as opening a table named in the address, keeps a memory `dcc.Store`
  marker that the callback sets on its first call (Trends: `trends-opened` in `table_options`; As printed: `tables-followed`
  in `printed_tables.table_catalog`). `scripts/printed_follow_check.py` checks this in Chrome.
- **Dash logs "Circular Dependencies"** in the browser console on every page. It predates the tabs (checked against commit
  180697d) and nothing breaks; `scripts/subpages_check.py` ignores exactly that message.
- **Windows venv from WSL:** call `.venv/Scripts/python.exe`; paths in output are Windows paths.

---

## 11. Checklists

### Before any commit

- [ ] Tests green (`-m unittest discover -s tests`).
- [ ] Docstrings on new modules and public functions (`scripts/docstring_check.py`).
- [ ] New user-facing text is plain and friendly; errors say what to do.
- [ ] `CLAUDE.md`, this file, `docs/SECURITY_MODEL.md` or `docs/AI_ASSISTANT.md` updated if what they describe changed.

### Security review for a change (from `CLAUDE.md`)

- [ ] Every new page has the right `PERMISSION`; any callback needing more checks `can(...)` inside.
- [ ] Every browser input is validated (types, ranges, sizes); upload limits re-checked on the server; `scripts/callback_fuzz.py` finds no crash.
- [ ] SQL binds values with `?`; only fixed fragments are formatted.
- [ ] Nothing writes to the served database; data changes are change requests.
- [ ] Actions and refusals are logged with `audit(...)`, without typed values.
- [ ] HTML outside Dash is escaped; no inline scripts or handlers.
- [ ] File paths from user input go through `safe_name` / `chat_folder` (or an allow-list) and are checked to stay in their folder.
- [ ] My files access always carries the acting user (`owner_id`).
- [ ] New assistant tools that change anything call `_require(...)` and never approve, reject, publish or roll back.
- [ ] Google HTTP goes through `auth.google.transport`; ID tokens only via `verify_id_token`.
- [ ] A test proves the refusal, not just the happy path.
- [ ] A change-log line in `docs/SECURITY_MODEL.md`.

---

## 12. Notes for AI agents

- Read `CLAUDE.md` first; it's loaded automatically and its rules override defaults. Then the docstring of any module you
  edit; they're written to be the source of truth for that module.
- Prefer the smallest change that fits the existing pattern; copy the nearest similar page, tool or test.
- Don't add dependencies without pinning an exact version in `requirements.txt` and saying why in a comment there.
- Never weaken a control to make a test pass. If a test encodes a security rule, the rule wins.
- Don't touch real data in `data/`; use mock mode or `scripts/serve_check.py`.
- Keep generated scripts in `scripts/` and screenshots in `screenshots/` (gitignored). The repo is shared with the USPS: don't
  commit presentation decks, personal notes or screenshots.
- When you change how security or AI works, update `docs/SECURITY_MODEL.md` (and its change log) or
  `docs/AI_ASSISTANT.md` in the same change.
