# ChallengeX Analytics Dashboard

A production-ready Python web application built with Dash, Polars, and DuckDB for local analytical workloads.

## Stack

- Dash (multi-page) for the web frontend
- Polars for high-performance data manipulation
- DuckDB for local analytical database processing
- Modular app structure for clean scaling

## Project structure

- `app.py` – application entry point (`app`, `server`)
- `/auth` – user accounts: roles, permissions and the SQLite user store (`python -m auth.users`)
- `/dashboard` – Dash app factory, shell layout, sign-in (`dashboard/auth.py`), theme, and `pages/`
- `/data` – local datasets, the analytical database, its published versions and the request store
- `/models` – domain logic and query/repository layer; `models/indicators.py` holds the Topics graph definitions; `changes.py`, `requests.py` and `publishing.py` the change requests; `tabular.py` and `matching.py` reading and matching new tables
- `/ai` – AI providers, the write-up drafter and checker, the spreadsheet scanner (`sheet_scan.py`) and the assistant's agent loop (`agent.py`; its tools are in `dashboard/assistant.py`)
- `/utils` – DuckDB connection manager, query cache, data versions, background jobs, mock data
- `/scripts` – helper scripts (accounts, table inventory, visual checks: `serve_check.py` + `screenshots.py` write `screenshots/`)
- `/docs` – generated reference (table inventory)
- `/tests` – boot and data-layer smoke tests

Pages, by sidebar group. **Explore**: the **Dashboard** (`/dashboard`, the home page: sign-in lands here and `/` redirects here), with five tabs: **Outlook** (where every series in every report is heading over the next ten years if its pattern continues: a short summary written by the AI model from the projections and checked, the series coming up and those in decline as small graphs with their likely range, a year-by-year view of any of them, and the many holding steady folded away), **Topics** (the curated graphs as trend cards grouped by subject, each opening its own page at `/topics/<indicator>` with a line picker, an optional forecast, the numbers and their source tables; the old `/topics` address lands here), **My dashboard** (headline tiles, small graphs, top insights and "What changed", following an "As of year" picker; each person customises their own), **What if** (Analyst accounts and above: describe a future, such as "What if USPS becomes the main carrier again and people use the internet less?", and the AI turns it into assumptions about six drivers, shown as sliders; the dashboard recalculates every series' ten-year outlook under them and shows what goes up and down most, with a short story; download it as a CSV or keep it in My files) and About. **Trends** (`/trends`, Analyst accounts and above): Insights (every series ranked like market movers after new data), All series, a table's rows across every report that printed it with its other graphs as cards and a Forecast switch, Values, the Category tracker, and **As printed** (any table exactly as printed, with its graphs; the old Table Explorer, and `/tables` lands here). Data Quality (extraction issues). **AI**: AI assistant (see below). **Workspace**: Reports (`/reports`: PDF reports with optional AI write-ups), the Report Library (`/library`: the annual report PDFs, which the old `/overview` address now opens, and reports people publish) and **My files** (`/files`): private, Drive-style storage with folders for the PDFs built on Reports (kept automatically unless unticked), charts saved with the "Save to My files" button (they reopen as live charts), What if scenarios and uploaded spreadsheets (opened into Add data). Storage per user is set by `LIBRARY_QUOTA_MB` (default 500). **Data changes**: Requests, **Make a graph**, Add data and Data versions (see below). **Administration**: Users (`/users`, administrators and root: add accounts, set roles, reset passwords, disable or delete) and Activity log (`/audit`, administrators and root: every sign-in, page visit and action, and who is signed in now; see below). Everyone has My account (`/account`, from the account menu at the top right) to change their own password. The sidebar is navigation only; every page shows every published report and year, and "Refresh data" is in the top bar. Each page opens with a one-line header and a **tab bar**: the first tab is the working view (pick something, see the result), the others hold the numbers and working behind it, and **About** (always last) explains the page. Add data numbers its tabs as steps. The tab is kept in the address (`?tab=details`), so links and the back button land on the same tab.

## Look and feel

The dashboard is styled as a historic federal post office lobby turned archive: white Carrara marble walls and panels, a cast-bronze plaque for the sidebar directory, brass for engraved and polished details, postal navy for headings and primary buttons, and glass display cases for the headline numbers and the Reports table. Titles and plaques use Cinzel (Roman inscriptional capitals); everything read uses Libre Franklin (Franklin Gothic). Chart colours are postal-first (postal blue, letterbox red, verdigris, brass, …), validated for colour-blind separation and contrast on the marble (`dashboard/theme.py`).

- Textures (`dashboard/assets/textures/`) are generated, tileable, by `python scripts/build_textures.py`.
- The seal in `dashboard/assets/brand/emblem.svg` is an original post-horn emblem, not the USPS logo. **To show the official USPS logo**, put the file at `dashboard/assets/brand/usps-logo.svg` (or `.png` / `.webp`); the sidebar, login and assistant pick it up automatically.
- `python scripts/serve_check.py --live` serves the real data with throwaway accounts and history, and `python scripts/screenshots.py` saves every main page to `screenshots/`.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open http://localhost:8050

To run against a small synthetic HDS dataset with no PDFs loaded:

```bash
set USE_MOCK_DB=true      # PowerShell: $env:USE_MOCK_DB="true"
python app.py
```

## Start / stop in the background

```bat
.\start.bat          :: live data and the local AI model; waits until the app is ready, then returns
.\start.bat mock     :: synthetic in-memory data
.\start.bat nollm    :: skip starting the local AI model (options combine: start.bat mock nollm)
.\stop.bat           :: stops the app (and any orphaned server on the port)
.\restart.bat        :: stop then start (pass mock for synthetic data)
```

The server keeps running after the terminal is closed. Output goes to `logs\app.out.log` and `logs\app.err.log` (overwritten on each start; the activity log's own copy is the appended `logs\audit.log`); the running process ID is kept in `app.pid`. Set `PORT` before `start.bat` to use another port. Type the `.\` prefix: a bare `start` runs the shell's built-in `start` command instead.

## Loading the report data

**Retired:** all the reports are extracted, and new data now comes in through Add data as reviewed requests. Once version history has started, `etl.load_hds` refuses to run (`--force` overrides; it would only rewrite the base file, which is no longer served).

The dashboard reads tables extracted from the USPS Household Diary Study PDFs in `pdf/`. Extraction was a separate step that writes to `data/analytics.duckdb` (stop the app first, since it holds the file open):

```bash
.\stop.bat
python -m etl.load_hds pdf\HDS2003.pdf       # one or more reports
python -m etl.load_hds --all --workers 4      # every PDF in pdf/
.\start.bat
```

Re-running a report replaces its rows. Each extracted table is also written as a CSV under `data/staging/<report>/` for checking against the PDF, and anything that needs review (uncaptioned grids, cells that didn't parse) is in the `hds_issues` table. Tables: `hds_reports`, `hds_tables`, `hds_values` (one row per cell), view `v_hds_values`.

## Accounts and sign-in

Everyone signs in at `/login`. **Google sign-in and Google Drive saving** are built in and switched off: set
`GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` and `AUTH_MODE` (`password`, `both` or `google`) to turn them on. See
[docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md) for creating the Google client and moving people over. Each account has one role:

| Role | Can do |
|---|---|
| Viewer | View the Explore pages: Dashboard, Topics, Reports (without AI write-ups), and ask the guarded **Explain** pop-up what the Dashboard or a Topics graph shows |
| Analyst | Also the Analyst workspace and AI write-ups; makes graphs and proposes data changes (Requests, Make a graph, Add data) |
| Reviewer | Everything an analyst can, plus approving or rejecting **other people's** requests |
| Administrator | IT: manages viewer, analyst and reviewer accounts (Users) and can view every page, but doesn't propose or approve data changes |
| Root | Everything: the only role that can make, change or remove administrator and root accounts, approve any request, and roll the data back |

The sidebar shows only the pages an account can open, and the server checks the permission for every page and every callback, so hiding a link isn't the only protection. Permissions are defined in one place, `PERMISSIONS` in `auth/users.py`.

**First run:** with no accounts yet, `/login` opens a page that creates the root account. For safety it only works from the computer running the dashboard. From anywhere else, or to recover a lost password, use the command line (works while the app runs):

```bash
python -m auth.users create alice --role root      # prompts for the password
python -m auth.users passwd alice                  # reset a password
python -m auth.users list                          # also: role <user> <role>, enable, disable, delete
python scripts/seed_accounts.py                    # one account per role, sign-ins written to accounts.txt (gitignored)
```

Accounts live in `data/users.db` (SQLite; passwords are stored as salted hashes, never in plain text). The session cookie is signed with `SECRET_KEY`, or with a key generated on first run and kept in `data/.secret_key`. Both files are gitignored. Passwords need at least 10 characters and can't be a common password or contain the username. Five wrong passwords for one username from one address lock it for five minutes (also 20 for a name from anywhere, or 30 from one address, in 15 minutes). Sessions are kept on the server: signing out ends one for good (and tells the browser to clear what the dashboard stored in it, such as the AI chat), an hour without a click ends it (`SESSION_IDLE_MINUTES`), closing the browser ends it unless `SESSION_REMEMBER=true`, and resetting a password, changing a role or disabling an account signs that account out everywhere. The last active root account can't be demoted, disabled or deleted.

### Activity log and security

**Activity log** (`/audit`, Administrator and Root) lists every sign-in (and failed attempt, with the reason), page visit, control used (which one, never what was typed), data change, account change, AI prompt and tool call, report download and refused action, with the address, browser and session. Filter by person, kind, outcome and period, search, and export CSV. **Check the log hasn't been edited** verifies the entries' HMAC chain. **Signed in now** lists open sessions and ends any of them (administrators: viewer, analyst and reviewer sessions; root: any). The log is `data/audit.db` (kept `AUDIT_RETENTION_DAYS`, default 365), with a copy of each entry appended to `logs/audit.log` (`AUDIT_TEXT_LOG`; rotated daily, kept as long, never overwritten by a restart).

The server also sends security headers (a hash-based Content-Security-Policy, no framing), refuses cross-site POSTs and requests over `MAX_REQUEST_MB`, and won't run the debugger on a network address. `docs/SECURITY.md` has the full audit, the mapping to MITRE's CWE Top 25 and ATT&CK, and what to set when deploying (HTTPS, `BEHIND_PROXY`, `HOST`). `python scripts/csp_check.py` (with `serve_check.py` running) opens every page in headless Chrome and reports any policy violation.

### Privacy

**Privacy notice** (`/privacy`, public, linked from the sign-in page and the account menu) tells people what the dashboard records about them, why, for how long and who sees it. It's built from the running settings (retention periods, cookie lifetime, whether Google or an external AI service is used), so it stays accurate; set `PRIVACY_CONTACT` to name who to contact. The sign-in page shows a short monitoring notice (`SIGNIN_NOTICE` replaces it, for example with an official system-use banner). There's one cookie (the sign-in), no analytics or tracking, and pages load nothing from other sites (the fonts are self-hosted in `dashboard/assets/fonts/`, made by `python scripts/fetch_fonts.py`). Deleting an account also deletes its My files, AI attachments and Google Drive connection; upload copies and AI attachments are pruned after `UPLOADS_RETENTION_DAYS`.

## AI assistant

**AI assistant** (`/assistant`, its own "AI" sidebar group; Analyst, Reviewer, Administrator and Root) is a chat where you give the AI a task and it works through it with the dashboard's tools, showing each step as it goes, like a command-line agent. The same assistant is a **pop-up chat on every page** (the "Ask AI" button at the bottom right): it knows which page, tab and table you have open, so "explain this graph" or "what stands out in this table?" just work; it keeps working if you close it or move to another page (the button pulses while it works and shows a dot when the answer is in); and its conversation is the same one the AI assistant page shows ("Full chat"). It can offer **buttons** that open a page at a tab, a table or a graph (it never moves you by itself). Viewers get a guarded version instead, **Explain**: on a Topics graph's page it explains what that graph shows from the graph's own numbers; on the Topics page it says which graph answers a question; on a report page open in the viewer it explains that page from its text. No tools and nothing else (a few questions an hour).

While it works, its answer **streams** in as it's written, and **■ Stop** ends the task after its current step. Under each answer: **Printed in:** links that open the report at the page each checked number was printed on, a **👍 / 👎** rating (logged without the answer's text; `scripts/ai_feedback.py` turns thumbs-down into candidate test cases), and up to three **follow-up questions** that send themselves when clicked.

It can do everything an Analyst can do on the pages:

- **read**: attached CSV or Excel files (📎) and spreadsheets from My files; published tables, their rows, measures, values by year and the cells exactly as printed; the Topics graphs' numbers; Data Quality issues; the Report Library's reports (list them, read up to three pages at a time, or find the pages that mention something);
- **chart and forecast**: charts in the chat from published data or attached files; Topics graphs with or without forecasts; forecasts of any table rows and category rankings by projected change, with the formula, values and back-test accuracy (as on Trends);
- **keep work**: save any chart it draws to My files, and build PDF reports from Topics graphs (with forecasts, the forecast working, the numbers, and write-ups it drafts, every number of which is checked), kept in My files;
- **change the data**: new Topics graphs, changes to published ones and graph removals; new tables from an attached file or typed into the chat (matched to the published table they continue); a new year for an existing table; corrected cells. Each is **prepared** as a card in the chat; nothing is saved until you press **Save as draft** or **Submit for review** on it;
- **follow requests**: list your requests, and submit, withdraw or delete them;
- **work things out**: find a table by its number ("Table A2-8 in the FY2015 report"), and do percent changes, differences and totals with a calculator tool, so the result can be checked.

**Its numbers are checked.** Every number in a reply must match something its tools returned, and a published value must be quoted for the year (and row) it belongs to; if one doesn't, it is asked to correct itself once, and if it still can't, the reply shows those numbers under a warning so you know not to rely on them. `scripts/assistant_eval.py` runs a fixed set of real questions with known answers against the configured model and reports how many it got right, how many replies had invented numbers, and how long each took (results in `logs/assistant_eval/`).

Every change is a **request**, made only by your Save as draft / Submit for review button (Submit is the suggested button when you asked it to submit). The assistant **can't approve, reject, publish or roll back anything**, whatever your role (it has no tool for it); a reviewer who isn't you approves requests on the Requests page, as with anything else. It works with your account's permissions (an Administrator's assistant can't propose data changes, because Administrators can't), and every number it states has to come from a tool result. It follows a fixed, numbered rulebook, and it is protected against **prompt injection** (instructions hidden in a file, a table or a request title, written to make it do something you didn't ask):

- only your own message is an instruction; everything a tool returns reaches the model fenced as data, with a random marker per task that the data can't fake;
- every tool result is screened for instruction-like text. An unmistakable attempt (such as "ignore all previous instructions", a fake `SYSTEM:` line, "you are now…", text telling the assistant to call a tool or reveal its prompt) **stops the task, signs you out everywhere and locks your account**. The exact line of text, why it was flagged, the file or table it came from and what you had asked are kept with the lock and in the Activity log. An administrator reviews it under **Locked by the AI safeguard** on the Users page and decides whether to unlock (administrators unlock Viewer, Analyst and Reviewer accounts; only root unlocks administrator and root accounts; `python -m auth.users unlock <username>` works from the server too). A locked account can't sign in; it is told why only once it enters its correct password. Weaker signs (hidden characters, a loose "please publish this") only warn the model and you. Your own messages never lock you: you're the one giving instructions;
- what it can *change* is decided in code from your own words, not by the model: it can only prepare a graph, table, correction or removal if you asked for that kind of change (and "don't submit it" doesn't count as asking to submit), only submits an existing draft if you said "submit" or "send for review", and only withdraws or deletes a request you named. Anything else is refused and logged. Report text anyone published is read as data and can never lock your account;
- its replies can't show images or link to other websites, so nothing it writes can send data out of the dashboard. It runs on whichever model `AI_PROVIDER` / `AI_MODEL` configure (Ollama, an OpenAI-compatible server or Claude); it is built for enterprise models: a task on Claude or an OpenAI-compatible server stops at a budget (40 steps, 20 minutes, 1,000,000 tokens by default; `AI_MAX_STEPS`, `AI_MAX_MINUTES` and `AI_MAX_TOKENS` change them, and a local Ollama model has none unless set), and Claude or an OpenAI-compatible server sees whole tables and files and a long conversation, while a small local Ollama model gets a compact view (`AI_RESULT_CHARS`, `AI_HISTORY_CHARS`, `AI_NUM_CTX` adjust both). The conversation is kept for the browser tab; attached files are kept under `data/uploads/assistant/<user>/<chat>/`. `python scripts/assistant_trial.py` runs a couple of tasks against the configured model on mock data and prints each step.

## Changing the data: requests, review and versions

The data works like a git repository. Nobody edits the live data directly:

1. **Propose.** An analyst (or reviewer, or root) adds data or builds a graph, and saves it as a draft or submits it as a **request**:
   - **Add data** (`/add-data`): upload a CSV or Excel file, or paste a table, and it's read into an editable grid (title, units, header rows, row groups and year columns are found automatically). For messy sheets, **Scan with AI** has the configured model lay the tables out; any value it returns that isn't on the sheet is flagged. **Add a year to a table** gives the newest printing's rows and columns, empty, for a new year. **Build a new table** starts from an empty grid. **Correct cells** edits a published table's values one by one (the old values are kept).
   - The page suggests which published table the data continues and renames rows to the published names, so new years join their series on Topics and Compare. **Checks** flag non-numbers, percentages outside 0–100, years already published, values far from the last published one, and titles that don't continue any table.
   - **Make a graph** (`/builder`): give it the data and the dashboard builds the graph. Paste a table or drop a spreadsheet (kept to yourself, and saved only if you keep the graph in My files), or pick a published table; every graph that suits it is drawn at once, the most useful one big, and **Let the AI pick** chooses the one that shows what you describe and writes a title and description. For a published table, **Propose as a Topics graph** drafts a request for a new graph from the column and rows you choose. Published graphs aren't edited: a wrong number is corrected in Add data, and a graph that's no longer wanted is retired with **Propose retiring this graph** on its own page.
2. **Review.** On **Requests** (`/requests`) a reviewer who isn't the author sees each change with a preview and its checks, and approves or rejects it (a reason is required to reject). Root may approve its own requests; reviewers never can.
3. **Publish.** Approving copies the live data, applies the change to the copy, and makes it the next **data version**. The live data is never written in place, so a failed change leaves it untouched.
4. **Refresh.** Every open dashboard shows "New data was published" within 30 seconds; **Refresh now** (or **Refresh data** in the sidebar) loads it. The version is shown at the top right.

**Data versions** (`/versions`) lists every version with who wrote and approved it. Root can make any saved version live again (nothing is deleted, so a rollback can be undone). Files:

```
data/analytics.duckdb      version 0: the PDF extraction, never modified again
data/versions/v0001.duckdb version 1 (made on first start: adds the history tables and the built-in Topics graphs), v0002, ...
data/versions/CURRENT      which version is live
data/versions/log.jsonl    every publish and rollback
data/workspace.db          drafts and requests
data/uploads/              a copy of every uploaded file
```

All versions are kept; set `DATA_VERSIONS_KEEP` to keep only the newest N. Each server process reads `CURRENT`, so several processes (a hosted site) stay in step.

`docs/table_inventory.md` (made by `python scripts/table_inventory.py`) ranks all 585 table titles by how many years they cover, for choosing future Topics graphs.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `USE_MOCK_DB` | `false` | Use seeded synthetic data (with its own throwaway version history and requests) instead of the file |
| `DUCKDB_PATH` | `data/analytics.duckdb` | Database file (empty `hds_*` tables are created if missing) |
| `DUCKDB_READ_ONLY` | `true` | Serve the file read-only so multiple workers can share it |
| `DUCKDB_THREADS` / `DUCKDB_MEMORY_LIMIT` | unset | DuckDB tuning |
| `CACHE_TTL_SECONDS` / `CACHE_MAX_ENTRIES` | `86400` / `256` | Query result cache |
| `HOST` / `PORT` / `DEBUG` | `0.0.0.0` / `8050` / `false` | Server |
| `USERS_DB_PATH` | `data/users.db` | Accounts database |
| `SECRET_KEY` | generated, in `data/.secret_key` | Signs the session cookie; set the same value on every worker |
| `SESSION_HOURS` | `12` | How long a sign-in lasts |
| `SESSION_IDLE_MINUTES` | `60` | Minutes without a click before a sign-in ends; `0` turns it off |
| `SESSION_REMEMBER` | `false` | `false`: the sign-in cookie ends when the browser closes; `true`: kept for `SESSION_HOURS` |
| `AUDIT_DB_PATH` | `data/audit.db` | Activity log |
| `AUDIT_RETENTION_DAYS` | `365` | Days of activity kept; `0` keeps everything |
| `AUDIT_TEXT_LOG` | `logs/audit.log` | Text copy of the activity log (appended, rotated daily, kept `AUDIT_RETENTION_DAYS`); empty turns it off |
| `MAX_REQUEST_MB` | `48` | Largest request accepted (uploads arrive base64-encoded; 48 fits a whole report PDF) |
| `BEHIND_PROXY` | `false` | `true` behind your own HTTPS proxy: client addresses from X-Forwarded-For, `/setup` refused |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `VERSIONS_DIR` | `data/versions` | Published data versions |
| `DATA_VERSIONS_KEEP` | `0` (all) | How many versions stay on disk |
| `WORKSPACE_DB_PATH` / `UPLOADS_DIR` | `data/workspace.db` / `data/uploads` | Requests; copies of uploaded files |
| `UPLOADS_RETENTION_DAYS` | `0` | Days to keep upload copies and AI assistant attachments (not My files); `0` keeps them until an administrator deletes them |
| `SOURCE_PDF_DIR` | `pdf` | The report PDFs the data was extracted from (opened and downloaded from the dashboard) |
| `PRIVACY_CONTACT` / `SIGNIN_NOTICE` | empty | Who to contact about personal data (shown on `/privacy`); replacement text for the sign-in page's monitoring notice |

Health check: `GET /healthz` (no sign-in needed) returns `{"ok": ...}`; administrators also see database, table, and cache status.

## Report Library, the viewer and the GraveYard

- **Report Library** (`/library`, every role): **Annual reports** (the Household Diary Study reports; only root adds a new one)
  and **User reports** (anyone publishes a PDF from My files or an upload, straight away, marked **★ Unreviewed** until a
  reviewer reads it; reviewers see "★ N reports to review" in the top bar and an Awaiting review tab). Authors, administrators
  and root can take a report out (kept, with the reason); administrators and root delete for good.
- **Report template** (Report Library → Template): a Word report template, an Excel tables template and an example PDF to
  download, the ten rules every table follows (caption "Table 1.1 Title" above it, units in brackets, borders on every cell, year
  headings, group rows, one number per cell, Source/Note under it, one table per page, exported not scanned), and **Check a
  PDF**: it reads any PDF exactly as the import will and lists every table found, its page, and what to fix. Nothing is saved.
  `python scripts/build_report_template.py` rebuilds the templates and proves they extract (it exports them with LibreOffice).
- **Bringing a report's data in**: *Extract its tables* reads every captioned table from the PDF, with the pages it's on, the
  same way the original reports were read, and saves a **draft change request**. Once a reviewer approves it, the tables appear
  across the dashboard and their sources open the report at the right page. This is how each new annual report gets in.
- **Viewer** (`/viewer`): PDFs open inside the dashboard in PDF.js (Mozilla's viewer, self-hosted, PDF scripting off): source
  reports at a table's page, library reports, and your own My files PDFs; spreadsheets open as a read-only preview.
- **GraveYard**: deleting an account moves its files to the GraveYard (Users → GraveYard), where administrators and root review
  and permanently delete them. Files are otherwise kept until an administrator or root deletes them.
- **Editing documents** (coming next): TipTap, an open-source editor run inside the dashboard. Microsoft 365 or Google editing can
  be added later.

## Sources and report PDFs

Every number can be traced to the page it was printed on:

- **Every view of table data shows its sources**: the report, table number and title, the PDF pages it's printed on and the years it
  supplied, with **Open at page N** (the report opens in the dashboard's viewer at that page, in the same tab: **‹ Back** returns, **⛶ Full
  screen** fills the screen with the PDF) and **Download PDF**. A line under each chart names
  its newest source; the full list is on the page's numbers tab (Topic pages: Numbers & sources; Trends: Values, where every value
  also links to its page, and the Category tracker's sources box).
  Trends' As printed tab shows "Printed in" for the open table; Data Quality links each issue to its page. Tables added later through a
  change request say which request added them instead.
- **The Report Library's Annual reports tab** lists every report PDF on the server to open or download (and any that aren't on
  this server). Reports built on the Reports page, by the AI assistant, or exported from a Topic page (with "Keep a copy in My
  files") are kept in My files.
- The PDFs come from `SOURCE_PDF_DIR` (default `pdf/`, gitignored). A report's file is found by the name recorded when it was
  extracted; page numbers are positions in the PDF file (1 = its first page). Opening and downloading are written to the activity log.

## PDF reports and AI write-ups

- **Export PDF** on any Topics indicator page saves that page as a report (chart in the chosen type, numbers, sources with their report pages, forecast working), and keeps a copy in My files unless unticked.
- **Reports** (`/reports`) builds one PDF from any set of indicators: cover, contents, a section per indicator, appendices, and optionally AI write-ups with an executive summary.
- PDFs are printed by headless Chrome, Edge or Chromium (found automatically; set `CHROME_PATH` to choose). Nothing extra to install.
- AI write-ups are drafted only from the numbers on the page, and every number in them is checked against the data; anything that doesn't match is flagged (and highlighted in the PDF). They're editable before export.

The model is the deployment's choice, set in `.env` (see `.env.example`):

| `AI_PROVIDER` | For | Notes |
|---|---|---|
| `ollama` (default) | a local or self-hosted model via [Ollama](https://ollama.com) | 8B models on a laptop, 70B on a GPU server (`AI_BASE_URL=http://server:11434`). With no `AI_MODEL`, an installed model is used (Llama first). |
| `openai` | any OpenAI-compatible server (vLLM, LM Studio, llama.cpp) | set `AI_BASE_URL`, `AI_MODEL`, and `AI_API_KEY` if the server needs one |
| `anthropic` | Claude | set `ANTHROPIC_API_KEY`; default model `claude-opus-5-5` |
| `none` | no AI | the AI buttons are disabled |

## Local AI model (Ollama)

The AI write-ups default to a local model served by [Ollama](https://ollama.com). Ollama is a separate program, not a Python package, so it isn't in `requirements.txt`. Install it once, either way:

- **Windows:** download the installer from ollama.com. It runs as a normal Windows app and starts at login.
- **WSL (Linux):** inside WSL, `curl -fsSL https://ollama.com/install.sh | sh`. This is how it's set up on the development laptop (installed 21 April 2026).

Then download a model and name it in `.env` (`AI_MODEL`). The development laptop uses `ollama pull qwen3.5:9b` (6.6 GB, set up
24 November 2026): a 9B model with thinking and tool use that suits a laptop GPU with 8 GB. With no `AI_MODEL` set, the app uses
whichever model is installed (Llama first). Bigger models need a GPU server; point `AI_BASE_URL` at it.

**The laptop's `.env` for qwen3.5:9b** (measured on the RTX 4070 laptop GPU, 8 GB, about 1 GB of it taken by Windows):

- `AI_NUM_CTX=16384`: a 16k-token window runs at about 29 tokens/s with 16% of the model on the CPU (8k: about 30 tokens/s;
  32k: 23 tokens/s with a quarter on the CPU). `AI_RESULT_CHARS=8000` and `AI_HISTORY_CHARS=24000` let the assistant use it
  (its rules take about 11,000 characters).
- `AI_THINK=final`: qwen3.5 thinks before every answer by default, which turned a one-line answer from about 1 s into about 45 s.
  With `final`, the assistant's tool steps run without thinking and only its closing answer is written with it (one extra call
  per question). `off` turns it off everywhere (fastest); `on` thinks on every step (much slower).

**What `start.bat` does:** before starting the dashboard it makes sure Ollama answers at `AI_BASE_URL` (default `http://localhost:11434`):

1. If Ollama already answers, it lists the installed models and moves on.
2. Otherwise, if Ollama for Windows is installed, it starts `ollama serve` in the background.
3. Otherwise, if Ollama is installed in WSL, it boots WSL in the background (a hidden, idle `wsl.exe` that only keeps the distro running) so Ollama's WSL service starts, and waits up to 40 s. `stop.bat` releases that hidden session; it records its PID in `ollama-wsl.pid`.

The step never blocks the dashboard: if Ollama can't be reached, the app starts anyway and the AI buttons say why. It's skipped with `start.bat nollm`, or when `.env` sets another `AI_PROVIDER`.

**How Ollama behaves in WSL on this machine** (settings left as they were):

- It's installed as a systemd service (`/etc/systemd/system/ollama.service`), *enabled*, and WSL boots with systemd (`/etc/wsl.conf`: `[boot] systemd=true`). So **the Ollama server starts every time WSL starts**: when a WSL terminal opens, or when `start.bat` boots WSL. It doesn't start with Windows by itself.
- **Idle, it's light:** the server uses about 100 MB of RAM, no CPU and no GPU memory.
- **The model only loads when asked:** the first AI request loads the model into GPU memory (qwen3.5:9b: about 6.7 GB, from a few seconds up to a couple of minutes on the first load after WSL starts). It stays loaded while in use and unloads after 5 minutes without requests.
- `ollama ps` shows what's loaded and when it will unload.

To change when it runs (inside WSL; needs your password):

```bash
sudo systemctl disable --now ollama   # stop it and don't start it with WSL
sudo systemctl start ollama           # start it for this session
sudo systemctl enable --now ollama    # start with WSL again (the current setting)
```

**Windows reaching Ollama in WSL:** Windows reaches WSL's `localhost:11434` through WSL's port relay (`wslrelay.exe`). If the dashboard says Ollama isn't answering while it runs fine inside WSL (`curl http://127.0.0.1:11434/api/tags` works there), run `wsl --shutdown` from Windows, reopen WSL, and start the dashboard again.

## Welcome map art (retired page)

The Welcome lobby (`dashboard/pages/welcome.py`, `assets/welcome.js`/`.css`) is no longer shown: it's left out of `PAGES`, and `create_app` tells Dash not to load its script and stylesheet (`assets_ignore`). To bring it back, add `welcome` to `PAGES`, drop that `assets_ignore`, and point `dashboard.auth.HOME` at `/`.

The Welcome page's terrain, outline and state-line images in `dashboard/assets/welcome/` are generated once and committed. To rebuild them (downloads public-domain US Census shapes, NOAA ETOPO1 elevation and Natural Earth lakes and rivers into `data/welcome_cache/`):

```bash
python -m scripts.build_welcome_map
```

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Production run

On Windows (as deployed now), `python app.py` or `.\start.bat` serves the app with waitress (8 threads); gunicorn doesn't run on
Windows. On Linux, gunicorn works, but keep it to **one worker process** (threads are fine):

```bash
gunicorn --workers 1 --threads 8 --bind 0.0.0.0:8050 app:server
```

The read path is safe across processes (every process follows `data/versions/CURRENT`), but AI jobs, assistant runs, prepared
changes and the sign-in throttles live in one process's memory, so several workers would split them.
