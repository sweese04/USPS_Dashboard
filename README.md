# ChallengeX Analytics Dashboard

A production-ready Python web application built with Dash, Polars, and DuckDB for local analytical workloads.

## Stack

- Dash (multi-page) for the web frontend
- Polars for high-performance data manipulation
- DuckDB for local analytical database processing
- Modular app structure for clean scaling

## Project structure

- `app.py` – application entry point (`app`, `server`)
- `/auth` – user accounts: roles and the SQLite user store (`python -m auth.users`)
- `/dashboard` – Dash app factory, shell layout, sign-in (`dashboard/auth.py`), theme, and `pages/`
- `/data` – local datasets and analytical database files
- `/models` – domain logic and query/repository layer; `models/indicators.py` holds the curated Topics indicators
- `/utils` – DuckDB connection manager, query cache, mock data
- `/tests` – boot and data-layer smoke tests

Pages, in two sidebar groups. **Explore** (the streamlined view): Reports (`/reports`: PDF reports with optional AI write-ups), Welcome (a cinematic glass map of the United States at `/`; click, scroll or press Enter to open the dashboard) and Topics (`/topics`: 15 curated indicators as trend cards, grouped by topic; each opens its own page at `/topics/<indicator>` with a line picker, an optional forecast, the numbers and their source tables). **Analyst workspace** (every table as printed): Overview at `/overview` (what was extracted), Table Explorer (any table as printed), Compare Across Years (a table's rows across every report that printed it), Future Insights (trend projections for any row, and a category tracker ranking rows by projected change), Data Quality (extraction issues). **Administration**: Users (`/users`, administrators only: add accounts, set roles, reset passwords, disable or delete). Everyone has My account (`/account`, from the account menu at the top right) to change their own password. Sidebar filters: report editions and data years.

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

The server keeps running after the terminal is closed. Output goes to `logs\app.out.log` and `logs\app.err.log`; the running process ID is kept in `app.pid`. Set `PORT` before `start.bat` to use another port. Type the `.\` prefix: a bare `start` runs the shell's built-in `start` command instead.

## Loading the report data

The dashboard reads tables extracted from the USPS Household Diary Study PDFs in `pdf/`. Extraction is a separate step that writes to `data/analytics.duckdb` (stop the app first, since it holds the file open):

```bash
.\stop.bat
python -m etl.load_hds pdf\HDS2003.pdf       # one or more reports
python -m etl.load_hds --all --workers 4      # every PDF in pdf/
.\start.bat
```

Re-running a report replaces its rows. Each extracted table is also written as a CSV under `data/staging/<report>/` for checking against the PDF, and anything that needs review (uncaptioned grids, cells that didn't parse) is in the `hds_issues` table. Tables: `hds_reports`, `hds_tables`, `hds_values` (one row per cell), view `v_hds_values`.

## Accounts and sign-in

Everyone signs in at `/login`. Accounts work like an operating system's: each has one role, and each role can do everything the roles below it can.

| Role | Can open |
|---|---|
| Viewer | Explore: Welcome, Topics and Reports (without AI write-ups) |
| Analyst | Also the Analyst workspace (Overview, Table Explorer, Compare, Future Insights, Data Quality) and AI write-ups |
| Administrator | Everything, plus Users (managing accounts) and "Refresh data" |

The sidebar shows only the pages an account can open, and the server checks the role for every page and every callback, so hiding a link isn't the only protection.

**First run:** with no accounts yet, `/login` opens a page that creates the first administrator. For safety it only works from the computer running the dashboard. From anywhere else, or to recover a lost admin password, use the command line (works while the app runs):

```bash
python -m auth.users create alice --role admin     # prompts for the password
python -m auth.users passwd alice                  # reset a password
python -m auth.users list                          # also: role <user> <role>, enable, disable, delete
```

Accounts live in `data/users.db` (SQLite; passwords are stored as salted hashes, never in plain text). The session cookie is signed with `SECRET_KEY`, or with a key generated on first run and kept in `data/.secret_key`. Both files are gitignored. Five wrong passwords for one username lock it for five minutes. Resetting a password or disabling an account signs it out everywhere. The last active administrator can't be demoted, disabled or deleted.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `USE_MOCK_DB` | `false` | Use a seeded in-memory DuckDB instead of the file |
| `DUCKDB_PATH` | `data/analytics.duckdb` | Database file (empty `hds_*` tables are created if missing) |
| `DUCKDB_READ_ONLY` | `true` | Serve the file read-only so multiple workers can share it |
| `DUCKDB_THREADS` / `DUCKDB_MEMORY_LIMIT` | unset | DuckDB tuning |
| `CACHE_TTL_SECONDS` / `CACHE_MAX_ENTRIES` | `86400` / `256` | Query result cache |
| `HOST` / `PORT` / `DEBUG` | `0.0.0.0` / `8050` / `false` | Server |
| `USERS_DB_PATH` | `data/users.db` | Accounts database |
| `SECRET_KEY` | generated, in `data/.secret_key` | Signs the session cookie; set the same value on every worker |
| `SESSION_HOURS` | `12` | How long a sign-in lasts |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |

Health check: `GET /healthz` (no sign-in needed) returns database, table, and cache status.

## PDF reports and AI write-ups

- **Export PDF** on any Topics indicator page saves that page as a report (chart in the chosen type, numbers, sources, forecast working).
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

Then download a model: `ollama pull llama3` (about 5 GB; an 8B model suits a laptop GPU with 8 GB). Bigger models (`llama3.1:70b`) need a GPU server; point `AI_BASE_URL` at it.

**What `start.bat` does:** before starting the dashboard it makes sure Ollama answers at `AI_BASE_URL` (default `http://localhost:11434`):

1. If Ollama already answers, it lists the installed models and moves on.
2. Otherwise, if Ollama for Windows is installed, it starts `ollama serve` in the background.
3. Otherwise, if Ollama is installed in WSL, it boots WSL in the background (a hidden, idle `wsl.exe` that only keeps the distro running) so Ollama's WSL service starts, and waits up to 40 s. `stop.bat` releases that hidden session; it records its PID in `ollama-wsl.pid`.

The step never blocks the dashboard: if Ollama can't be reached, the app starts anyway and the AI buttons say why. It's skipped with `start.bat nollm`, or when `.env` sets another `AI_PROVIDER`.

**How Ollama behaves in WSL on this machine** (settings left as they were):

- It's installed as a systemd service (`/etc/systemd/system/ollama.service`), *enabled*, and WSL boots with systemd (`/etc/wsl.conf`: `[boot] systemd=true`). So **the Ollama server starts every time WSL starts**: when a WSL terminal opens, or when `start.bat` boots WSL. It doesn't start with Windows by itself.
- **Idle, it's light:** the server uses about 100 MB of RAM, no CPU and no GPU memory.
- **The model only loads when asked:** the first AI write-up loads llama3 into GPU memory (about 6 GB, roughly 30 s). It stays loaded while in use and unloads after 5 minutes without requests. Write-ups then take about 10–15 s each on an RTX 4070 laptop GPU.
- `ollama ps` shows what's loaded and when it will unload.

To change when it runs (inside WSL; needs your password):

```bash
sudo systemctl disable --now ollama   # stop it and don't start it with WSL
sudo systemctl start ollama           # start it for this session
sudo systemctl enable --now ollama    # start with WSL again (the current setting)
```

**Windows reaching Ollama in WSL:** Windows reaches WSL's `localhost:11434` through WSL's port relay (`wslrelay.exe`). If the dashboard says Ollama isn't answering while it runs fine inside WSL (`curl http://127.0.0.1:11434/api/tags` works there), run `wsl --shutdown` from Windows, reopen WSL, and start the dashboard again.

## Welcome map art

The Welcome page's terrain, outline and state-line images in `dashboard/assets/welcome/` are generated once and committed. To rebuild them (downloads public-domain US Census shapes, NOAA ETOPO1 elevation and Natural Earth lakes and rivers into `data/welcome_cache/`):

```bash
python -m scripts.build_welcome_map
```

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Production run

```bash
gunicorn --bind 0.0.0.0:8050 app:server
```
