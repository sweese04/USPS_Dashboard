# CLAUDE.md: guide for AI agents working on ChallengeX Analytics

A Dash (Flask) dashboard over the USPS Household Diary Study (HDS) reports: tables
extracted from the PDFs into DuckDB, explored through Topics, analyst pages, an AI
assistant, PDF reports, and a review workflow for changing the data. README.md is
the operator's guide. This file is the map for changing the code; the long versions are:

- `docs/SECURITY_MODEL.md`: every security step the app takes, open gaps, and a change log (living document)
- `docs/AI_ASSISTANT.md`: the AI features, tools, safeguards, how to extend them, and the improvement roadmap
- `docs/DEVELOPMENT.md`: architecture, plug-and-play extension points, impact map, recipes, checklists
- `docs/SECURITY.md`: the dated 2026-10-28 audit (CWE/ATT&CK mapping); a snapshot, not updated
- `docs/GOOGLE_SETUP.md`: turning on Google sign-in and Drive saving
- `understanding_tables.md`: the data itself: how the PDFs were read, the tables, how values join across reports, the forecasts
- `docs/table_inventory.md`: every table title ranked by how many years it covers (generated: `scripts/table_inventory.py`)

**Keep them current:** a change to how security is handled updates `docs/SECURITY_MODEL.md` (the relevant section
and a change-log line) in the same commit; a change to an AI feature, tool, provider or limit updates
`docs/AI_ASSISTANT.md`; a new extension point or gotcha updates `docs/DEVELOPMENT.md`.

## Run and test

The venv is a **Windows** venv (`.venv/Scripts/python.exe`). From WSL, call it directly;
WSL's own `python3` doesn't have the dependencies.

```bash
.venv/Scripts/python.exe -m unittest discover -s tests      # ~3.5 min, 479 tests, must stay green
USE_MOCK_DB=true .venv/Scripts/python.exe app.py           # synthetic data, http://localhost:8050
.venv/Scripts/python.exe scripts/serve_check.py            # mock data + throwaway accounts (password check-pass-1) on :8061
.venv/Scripts/python.exe scripts/docstring_check.py        # public code without a docstring
.venv/Scripts/python.exe scripts/callback_fuzz.py          # every callback sent junk input as root/viewer/analyst; none may 500 (~3 min)
```

Tests build the app with `tests/support.py:MOCK` (mock data, temp users/audit DBs) and
fire callbacks over HTTP with `tests/test_auth.py:_fire`. Copy those patterns for
new tests. Expected noise: "Failed sign-in for ..." lines from the throttle tests.

## Layout

| Path | What lives there |
|---|---|
| `app.py` | Entry point (`app`, `server`); waitress in production |
| `dashboard/factory.py` | `create_app`: builds everything, in a deliberate order (read its docstring) |
| `dashboard/config.py` | `Settings`: every env var. `.env.example` documents them |
| `dashboard/security.py` | Headers, CSP (inline scripts by hash), cross-site refusal, size limit |
| `dashboard/auth.py` | Sign-in routes, session check per request, `can()`, `PermissionGatedApp`, `audit()` |
| `dashboard/layout.py` | Shell: sidebar (an icon rail; » shows the names, `assets/nav.js`), slim top bar with Refresh data, version banner |
| `dashboard/privacy.py` | The public privacy notice at `/privacy`, built from the running settings |
| `dashboard/pages/*.py` | One module per page; registered in `dashboard/pages/__init__.py:PAGES`. Paths: `dashboard` /dashboard, `topic_detail` /topics/{id}, `trends` /trends, `report_library` /library, `viewer` /viewer, `assistant` /assistant, `files` /files, `reports` /reports, `quality` /quality, `requests` /requests, `builder` /builder, `add_data` /add-data, `versions` /versions, `users` /users, `audit` /audit, `account` /account. `welcome` is retired (left out of `PAGES`) |
| `dashboard/state.py` | Store ids shared by pages, and accessors for server-side objects |
| `dashboard/{indicator_view,charts,theme,components,report_pdf}.py` | Shared views, Plotly theme, PDF builder |
| `dashboard/{change_view,forecast_explain,sparkline}.py` | A change request's preview and checks (Add data, Requests); the forecast-working panel; small trend graphs |
| `dashboard/command_hub.py`, `assets/command_hub.js` | The searchable picker (Ctrl/Cmd+K) that stands in for long dropdowns |
| `models/schema.py`, `models/table_guide.py` | The DuckDB schema and its idempotent migrations (`VERSIONING_SQL`); plain-English background for any table |
| `dashboard/assistant.py` | The AI assistant's tools (run as the signed-in user): everything an Analyst can do, requests as drafts or submitted, **never** approve/publish |
| `auth/users.py` | Roles, `PERMISSIONS`, `UserStore` (SQLite: accounts + server-side sessions) |
| `auth/google.py`, `dashboard/google_auth.py` | Google sign-in (OIDC) and Drive saving; **off** until GOOGLE_CLIENT_ID/SECRET are set (docs/GOOGLE_SETUP.md) |
| `auth/audit.py` | `AuditLog`: append-only, HMAC-chained activity log (SQLite) |
| `models/repository.py` | **All SQL** against the HDS data (`AnalyticsRepository`) |
| `models/changes.py`, `requests.py`, `publishing.py` | Change-request operations, their store, approve/publish |
| `models/indicators.py` | Topics graph definitions and the loader that stitches series |
| `dashboard/pages/dashboard.py`, `dashboard/dashboard_cards.py`, `models/dashboard_layout.py`, `models/dashboard_metrics.py` | The **Dashboard**, the home page (`auth.HOME`), tabs Outlook · Topics · My dashboard · What if · About. My dashboard: cards (tiles, charts of any Topics graph, risers and fallers, "What changed" worked out in code, top insights) that **each person customises** (Customise: the command-hub picker, move/size/edit/remove, reset); layouts per account in `LayoutStore`, always rebuilt by `validate`; the pure arithmetic is in `dashboard_metrics` |
| `dashboard/outlook_view.py`, `models/outlook.py` | The Dashboard's **Outlook** tab (its default): every series' ten-year projection from the insights scan, classed by `insights.classify` (coming up, in decline, steady, too uncertain), ranked, with a summary the AI writes once per scan from facts (number-checked; `outlook.plain` otherwise) (`docs/DEVELOPMENT.md` §5.14) |
| `dashboard/whatif_view.py`, `models/scenarios.py` | The Dashboard's **What if** tab (`ai`, checked in every callback): a question → AI assumptions about `DRIVERS` (rebuilt by `clean`) → sliders → every series' path under them (`apply`, the code's numbers) → a number-checked story; owner-only jobs, `AI_WHATIF_PER_HOUR` |
| `dashboard/topic_cards.py`, `dashboard/printed_tables.py` | The Dashboard's **Topics** tab (the old `/topics` page) and Trends' **As printed** tab (the old Table Explorer); `/topics`, `/tables`, `/overview` redirect (`MOVED_FROM`) |
| `dashboard/pages/builder.py` | **Make a graph** (`contribute`): paste/upload or a published table → the gallery draws every suitable graph; Let the AI pick (`ai`); Propose as a Topics graph (draft). Graphs aren't edited; topic pages offer "Propose retiring this graph" |
| `models/insights.py`, `dashboard/insights_view.py` | **Trends → Insights**: every series of every table scored (move, surprise vs forecast, outlook and its revision) in a background scan once per data version, ranked like market movers (`docs/DEVELOPMENT.md` §5.13) |
| `models/forecast.py` | Pure-numpy forecasting formulas and back-testing |
| `models/tabular.py`, `matching.py` | Reading uploads/pastes into a grid; matching to published tables |
| `models/library.py` | **My files**: each user's private Drive-style storage (folders, reports, charts, graph drafts, sheets) |
| `models/retention.py` | What happens to an account's data when it is deleted (`retire_account`: My files and AI attachments to the GraveYard, Drive connection revoked, Dashboard layout forgotten), and pruning old uploads (`prune_uploads`) |
| `models/documents.py`, `dashboard/pages/report_library.py` | The **Report Library**: published PDFs (annual: root only; user: anyone, marked ★ Unreviewed until a reviewer reads it) |
| `models/report_template.py`, `dashboard/static/templates/` | The report template's rules, `check_pdf`/`check_bytes` (a dry run of the extraction with plain-language fixes), and the Word/Excel/example files (`scripts/build_report_template.py`) |
| `models/report_import.py` | The extraction pipeline: a library PDF's tables (with pages) → a stored, fingerprinted extraction → a **draft** `import_report` change request |
| `dashboard/pages/viewer.py`, `dashboard/viewer_route.py`, `dashboard/static/pdfjs/` | The in-dashboard viewer: PDF.js (self-hosted, scripting off; `scripts/fetch_pdfjs.py`) for any PDF, previews for spreadsheets |
| `models/table_links.py` | **Linked tables**: older series carried into the redesigned FY2024/FY2025 tables in their layout (renamed, ÷ households, × 52, merged categories), household counts (the reports', else Census), year-in-heading repair, revisions, the report importer's checks; read via `repository.LINKED` (`docs/DEVELOPMENT.md` §5.12; `scripts/link_finder.py`, `scripts/check_links.py`) |
| `models/sources.py`, `dashboard/sources_view.py` | Which printed tables (report, PDF pages) a view's numbers came from; the report-PDF library and `/source-pdf/<report>`; source lists and links |
| `dashboard/library_view.py` | The "Save to My files" button for charts; `dashboard/pages/files.py` is the page |
| `models/table_shape.py`, `models/table_charts.py`, `dashboard/table_graphs.py` | The **Graphs** galleries (Trends' As printed and Over time tabs, Make a graph): a table read as rows × measures × years (repairing years and headings left in column headers), the graphs that suit it, and the big-graph-plus-cards gallery (`docs/DEVELOPMENT.md` §5.11) |
| `ai/` | Provider abstraction (Ollama / OpenAI-compatible / Anthropic; `complete_json` and native tool calling `chat`, streamed via `on_text`), agent loop (Stop, streaming), number check (`verify.py`: unmatched, wrong year/row, source pages), safe arithmetic (`calc.py`), write-ups, sheet scan |
| `dashboard/ai_chat.py`, `assets/aio.*` | The AI chat shared by `/assistant` and the **pop-up on every page**: its stores live in the shell, page context, per-person limits, viewers' no-tools "explain" mode (Topics graph, the Dashboard's Outlook / Topics / My dashboard tabs, report page), and the in-log buttons (Stop, 👍/👎, Save / Submit) as pattern-id shell callbacks |
| `models/report_text.py` | Report PDFs' text per page (cached) and word search, for the assistant's `read_report` and explain mode |
| `utils/db.py` | `DuckDBManager` (per-thread cursors, `switch()`), `QueryCache` |
| `utils/jobs.py`, `utils/chrome_pdf.py`, `utils/mock_data.py` | The 2-worker background pool (owner-checked results); printing HTML to PDF with headless Chrome/Edge; the synthetic dataset and stand-in PDFs for mock mode |
| `utils/versions.py` | `DataVersions`: published DB files, `CURRENT` pointer, publish/rollback |
| `etl/` | **Retired** PDF extraction (refuses to run once version history exists) |
| `scripts/` | Dev tools: browser checks, screenshots, seeding, inventory, link finding, AI evaluation, docstring check (`docs/DEVELOPMENT.md` §1 lists every one) |

## How a request flows

1. `security.refuse_cross_site` / size limit (factory installs security first).
2. `auth.require_login` loads `g.user` from the server-side session (skipped for public `/assets/`).
   Unauthenticated page requests redirect to `/login`; Dash requests (`/_...`) get 401,
   which `assets/auth.js` turns into a redirect.
3. `DataService.sync` switches DuckDB to a newly published version if `CURRENT` moved (at most every 2 s).
4. Dash runs the page layout (wrapped by `guard_layout`) or a callback (wrapped by `PermissionGatedApp`);
   both check the page's `PERMISSION` and write to the activity log.
5. `security.headers` adds headers and a CSP hashed to the page's own inline scripts.

## Rules that keep it secure

- **Permissions are enforced server-side.** Every page declares `PERMISSION` (default
  `"workspace"`); `PermissionGatedApp` gates all of the page's server callbacks with it.
  If one callback on a page needs **more** than the page's permission (e.g. AI on the
  viewer-visible topic page), check `can("<permission>")` **inside that callback**: a
  disabled button isn't protection, because callbacks can be called directly over HTTP.
  Ask for permissions (`user.can("review")`), never compare role names.
- **Everything from the browser is untrusted**: callback inputs, `dcc.Store` contents
  (session storage is client-editable), slider values, upload contents and file names.
  Validate types and ranges where a value sizes work (see `forecast()` clamping
  `horizon`) and re-check limits that widgets only enforce in the browser (upload size).
  Any input can arrive as the wrong type (a dict where a dropdown sends text): read it through `dashboard/state.py`'s
  `as_text` / `as_int` / `as_strings` / `as_dict` / `picked_row`, and rerun `scripts/callback_fuzz.py` after adding callbacks.
- **SQL**: bind values with `?`. Only fixed fragments may be formatted into SQL.
- **Never write to the database being served.** It's opened read-only. Data changes are
  change requests (`models/changes.py` operations) that a reviewer approves;
  `DataVersions.publish` copies the live file, applies them, and moves `CURRENT`.
- **Activity log**: use `dashboard.auth.audit(action, category=..., ...)` for anything a
  person does or is refused. Log *which* control or file, never typed values or passwords.
  Categories and outcomes are fixed lists in `auth/audit.py`.
- **HTML outside Dash** (login page, PDF reports, SVGs): escape every interpolated
  string (`html.escape`, Jinja autoescape). Dash components escape for you; don't use
  `dangerously_allow_html`.
- **CSP**: no inline `<script>` or event handlers in Dash output; put JS in `dashboard/assets/*.js`.
- **Google**: all Google HTTP goes through `auth.google.transport` (tests swap in a fake). Never trust an ID token
  without `verify_id_token`; match accounts by `google_sub` first, then verified email (see `dashboard/google_auth.py`).
  `AUTH_MODE=google` turns password sign-in off: keep `Settings.password_login` the single switch for that.
- **A person's Dashboard layout is theirs alone**: `LayoutStore` is keyed by the session user's id, never a browser value, and
  every layout or change from the browser goes through `dashboard_layout.validate` (known kinds, styles, sizes, graphs, lines).
- **My files are owner-only.** Every `LibraryStore` method takes the acting `User` and refuses other people's
  ids; never read `library_items` without `owner_id`. File bytes are stored under random names, never the user's.
  The one exception is the **GraveYard**: a deleted account's files move to the GraveYard system account
  (`transfer_to_graveyard`), and only `manage_library` reaches them, through `LibraryStore.as_graveyard(actor, graveyard)`.
- **Report Library:** publishing changes no data, so it isn't reviewed (the ★ star and the reviewers' alert cover it), but bringing a
  report's tables into the data is always a change request a reviewer approves. Every library action is checked in `DocumentStore`.
  Link PDFs into the viewer with `sources_view.viewer_href` in the same tab (`dcc.Link`, not `target="_blank"`; the viewer has Back and Full screen); only `/pdfjs/` may be framed (security.FRAMEABLE).
- **Privacy:** the privacy notice (`dashboard/privacy.py`) states what is collected, how long it's kept and where it goes.
  Anything that changes one of those (a new logged field, a new store of personal data, a retention period, a new
  external service) updates the notice's template and `docs/SECURITY_MODEL.md` section 12 in the same change. Nothing may
  load from another site (fonts are self-hosted; the CSP names only `'self'`). Personal data a page keeps in the browser
  goes in session storage (cleared at sign-out), never local storage.
- **Linked tables:** cross-report queries read `repository.LINKED` (printed values plus `models/table_links.py` rows, built in
  memory per data version); never write link rows to the database, and keep one printed table (Trends → As printed, PDF links) as
  printed. A carried-over value always points at the table it was printed in, and any view showing one says so (`WARNING`).
- **Sources:** every view of table data shows where its numbers were printed (`models.sources` + `sources_view.sources_list` /
  `source_line`; `docs/DEVELOPMENT.md` §5.9). Link PDFs only with `sources_view.pdf_href` (report id + page); report PDFs are found
  by the file name recorded at extraction, never from browser input.
- **Register page callbacks through the `app` the page is given** (`PermissionGatedApp`): that's what gates them and
  what hides them from the callback map (`/_dash-dependencies`) for accounts that can't open the page.
- **AI pop-up**: its callbacks are registered in the shell, not through a page, so each one checks `ai` / `explain` itself
  (`ai_chat.mode_for`). What the browser says about the page is untrusted (`ai_chat.read_context`); it goes to the model fenced
  as data and never widens what tools may change. Explain mode (viewers) has no tools.
- **AI assistant**: only the user's message is an instruction; tool results are data. A new tool that *changes* anything must call
  `self._require(<action>, ...)` (`dashboard/assistant.py`, actions in `ai/guard.py:ACTIONS`) before acting, return text that the
  agent fences (never build prompts by hand), and never approve, reject, publish or roll back. New requests are only *prepared*
  (`_Tools._save` → `ProposalStore`); the owner's Save / Submit button in the chat makes them: never create a request from a tool.
  Tools that read published values return `cites` (year, row, printed page) for the number check and the "Printed in:" links;
  text anyone can publish unreviewed (user reports) comes back with `screen="warn"` so it can't lock the reader's account. A "lock" pattern in `guard._PATTERNS`
  locks the user's account on a match, so keep those narrow: check a new one against every distinct text in the real data and every
  string the tools return (none may match) before adding it; anything looser belongs in the "warn" tier.
- File paths built from user input go through `assistant.safe_name` / `chat_folder` (or an
  equivalent allow-list) and are checked to stay inside their folder.

## Conventions

- Every module and public function has a docstring; pages document what each callback
  reacts to and updates ("Input -> what changes"). Keep that up when adding code.
- User-facing text is plain, friendly English ("That table is no longer published."),
  shown with `components.callout(text, tone="info"|"good"|"warn")`.
- Pages never touch DuckDB; they call `AnalyticsRepository` (cached) or the models.
- Server-side state lives on objects in `app.server.extensions` (see `dashboard/state.py`),
  not in module globals, except a few documented in-process caches/throttles.
- Long lines (~140 chars) and compact expressions are the house style; match the file you're in.
- A few files use CRLF line endings in the working tree (`etl/*.py`, `models/__init__.py`);
  keep each file's existing style.

## Adding a page

1. Create `dashboard/pages/<name>.py` with `PATH`, `NAME`, `ICON`, `layout(tab="", **kwargs)`,
   `register_callbacks(app, repo)`, and `PERMISSION` / `SECTION` as needed (see
   `dashboard/pages/__init__.py` for every option). Lay it out with `components.subpages`: a one-sentence header, the
   working view as the first tab, explanation in an About tab last, starting with `components.how_it_works` (numbered, folded steps on
   how to use the page: what to click and what you get; keep it in step when the page changes). `docs/DEVELOPMENT.md` §5.8 has the rules.
2. Add it to `PAGES` (sidebar order) in `dashboard/pages/__init__.py`.
3. Data-bound callbacks take `*STATE_INPUTS` (filter state + refresh) from `dashboard/state.py`. The sidebar filters were removed, so the
   filter state is always `{}` (every report and year); keep taking it so filtering still works if it comes back on a page.
4. Optional `warm(repo, filters)` pre-fills the cache at startup.
5. Add a role test in `tests/test_auth.py` (page and callbacks refused below its permission), and the page's tabs to
   `tests/test_subpages.py:ROOT_TABS` and `scripts/subpages_check.py:PAGES`.

## Gotchas

- **This repo is shared with the USPS.** Commit the app, its tests, docs, dev tools and the source report PDFs (`pdf/`, kept binary by
  `.gitattributes`) only: no presentation decks, personal notes or screenshots. `screenshots/` (written by the browser checks) and `data/insights/` (the Insights scan's cache) are gitignored.
- The three SQLite stores (users, audit, workspace) run in WAL mode: expect `-wal`/`-shm`
  files next to them (gitignored: `data/users.db*`, `data/audit.db*`, `data/workspace.db*`).
- `HOST` defaults to `0.0.0.0` (shared on the network, by design); `DEBUG=true` is refused
  unless `HOST` is loopback, because the debugger executes code.
- Mock mode (`USE_MOCK_DB=true`) writes versions/requests into a fresh temp folder each boot.
- `etl.load_hds` refuses to run once `data/versions/CURRENT` exists (`--force` overrides).
- Background work (AI scans, assistant runs) uses `utils/jobs.py`'s in-process pool (2 workers);
  results are only readable by their `owner`.
- Dash loads **every** `.js` in `dashboard/assets/` on every Dash page. A script meant for one page (like
  `signin.js`, which clears session storage) must check a marker on that page before acting.
- The activity log's text copy is `logs/audit.log` (appended, rotated daily). `logs/app.*.log` are console output and are
  overwritten on each `start.bat`. Tests point `AUDIT_TEXT_LOG` at a temp folder (`tests/support.py:MOCK`).
- Start-up deletes upload copies and AI chat folders older than `UPLOADS_RETENTION_DAYS`. The default, 0, keeps them forever; My files are never touched.
- The GraveYard is a system account (`auth.users.GRAVEYARD_USERNAME`): disabled, not counted or listed, can't be changed; `UserStore.all()`
  leaves it out.
- The report templates are generated (`scripts/build_report_template.py`): change `models/report_template.RULES` or the examples there,
  re-run it (it needs LibreOffice to export and check them), and commit the files. Keep the rules in step with `etl/pdf_tables.py`.
- PDF.js lives in `dashboard/static/pdfjs/`, not `assets/` (Dash loads every asset into every page). Re-run `scripts/fetch_pdfjs.py` to upgrade.
- Source page numbers are positions in the PDF file (1-based, what `#page=N` opens), not the printed page numbers. Mock mode
  writes stand-in PDFs so source links work there.
- **Tabs:** every tab's content is in the page from the start (only hidden), so ids and callbacks don't change between tabs.
  `?tab=` is untrusted (unknown keys open the first tab). A tab a role can't use is left out with `None`; if a callback
  outputs into it, give other roles a hidden placeholder with the same id. Dash logs "Circular Dependencies" on every page;
  it predates the tabs and is harmless.
