# CLAUDE.md: guide for AI agents working on ChallengeX Analytics

A Dash (Flask) dashboard over the USPS Household Diary Study (HDS) reports: tables
extracted from the PDFs into DuckDB, explored through Topics, analyst pages, an AI
assistant, PDF reports, and a review workflow for changing the data. README.md is
the operator's guide; docs/SECURITY.md is the security design. This file is the
map for changing the code.

## Run and test

The venv is a **Windows** venv (`.venv/Scripts/python.exe`). From WSL, call it directly;
WSL's own `python3` doesn't have the dependencies.

```bash
.venv/Scripts/python.exe -m unittest discover -s tests      # ~40 s, 170+ tests, must stay green
USE_MOCK_DB=true .venv/Scripts/python.exe app.py           # synthetic data, http://localhost:8050
.venv/Scripts/python.exe scripts/serve_check.py            # mock data + throwaway accounts (password check-pass-1) on :8061
.venv/Scripts/python.exe scripts/docstring_check.py        # public code without a docstring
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
| `dashboard/layout.py` | Shell: sidebar (navigation only), top bar with Refresh data, version banner |
| `dashboard/pages/*.py` | One module per page; registered in `dashboard/pages/__init__.py:PAGES` |
| `dashboard/state.py` | Store ids shared by pages, and accessors for server-side objects |
| `dashboard/{indicator_view,charts,theme,components,report_pdf}.py` | Shared views, Plotly theme, PDF builder |
| `dashboard/assistant.py` | The AI assistant's tools (run as the signed-in user): everything an Analyst can do, requests as drafts or submitted, **never** approve/publish |
| `auth/users.py` | Roles, `PERMISSIONS`, `UserStore` (SQLite: accounts + server-side sessions) |
| `auth/google.py`, `dashboard/google_auth.py` | Google sign-in (OIDC) and Drive saving; **off** until GOOGLE_CLIENT_ID/SECRET are set (docs/GOOGLE_SETUP.md) |
| `auth/audit.py` | `AuditLog`: append-only, HMAC-chained activity log (SQLite) |
| `models/repository.py` | **All SQL** against the HDS data (`AnalyticsRepository`) |
| `models/changes.py`, `requests.py`, `publishing.py` | Change-request operations, their store, approve/publish |
| `models/indicators.py` | Topics graph definitions and the loader that stitches series |
| `models/forecast.py` | Pure-numpy forecasting formulas and back-testing |
| `models/tabular.py`, `matching.py` | Reading uploads/pastes into a grid; matching to published tables |
| `models/library.py` | **My files**: each user's private Drive-style storage (folders, reports, charts, graph drafts, sheets) |
| `dashboard/library_view.py` | The "Save to My files" button for charts; `dashboard/pages/files.py` is the page |
| `ai/` | Provider abstraction (Ollama / OpenAI-compatible / Anthropic), agent loop, write-ups, sheet scan |
| `utils/db.py` | `DuckDBManager` (per-thread cursors, `switch()`), `QueryCache` |
| `utils/versions.py` | `DataVersions`: published DB files, `CURRENT` pointer, publish/rollback |
| `etl/` | **Retired** PDF extraction (refuses to run once version history exists) |
| `scripts/` | Dev tools: screenshots, seeding, inventory, presentation, docstring check |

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
- **My files are owner-only.** Every `LibraryStore` method takes the acting `User` and refuses other people's
  ids; never read `library_items` without `owner_id`. File bytes are stored under random names, never the user's.
- **AI assistant**: only the user's message is an instruction; tool results are data. A new tool that *changes* anything must call
  `self._require(<action>, ...)` (`dashboard/assistant.py`, actions in `ai/guard.py:ACTIONS`) before acting, return text that the
  agent fences (never build prompts by hand), and never approve, reject, publish or roll back. A "lock" pattern in `guard._PATTERNS`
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

1. Create `dashboard/pages/<name>.py` with `PATH`, `NAME`, `ICON`, `layout(**kwargs)`,
   `register_callbacks(app, repo)`, and `PERMISSION` / `SECTION` as needed (see
   `dashboard/pages/__init__.py` for every option).
2. Add it to `PAGES` (sidebar order) in `dashboard/pages/__init__.py`.
3. Data-bound callbacks take `*STATE_INPUTS` (filter state + refresh) from `dashboard/state.py`. The sidebar filters were removed, so the
   filter state is always `{}` (every report and year); keep taking it so filtering still works if it comes back on a page.
4. Optional `warm(repo, filters)` pre-fills the cache at startup.
5. Add a role test in `tests/test_auth.py` (page and callbacks refused below its permission).

## Gotchas

- The three SQLite stores (users, audit, workspace) run in WAL mode: expect `-wal`/`-shm`
  files next to them (gitignored: `data/users.db*`, `data/audit.db*`, `data/workspace.db*`).
- `HOST` defaults to `0.0.0.0` (shared on the network, by design); `DEBUG=true` is refused
  unless `HOST` is loopback, because the debugger executes code.
- Mock mode (`USE_MOCK_DB=true`) writes versions/requests into a fresh temp folder each boot.
- `etl.load_hds` refuses to run once `data/versions/CURRENT` exists (`--force` overrides).
- Background work (AI scans, assistant runs) uses `utils/jobs.py`'s in-process pool (2 workers);
  results are only readable by their `owner`.
