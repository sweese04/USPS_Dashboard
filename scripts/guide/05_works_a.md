# How it works {#part-works}

<p class="intro">What the system is built on, how a request travels through it, how 6,126 PDF pages became one checked dataset, and how the forecasts, insights, AI, governance and security work inside.</p>

## The technology stack, and why {#stack}

A deliberately small, local, all-Python stack: no database server to run, nothing loaded from another website, and an AI that can run on the same laptop.

| Layer | Technology | Role |
|---|---|---|
| Interface | **Dash 2.18** | Pages and callbacks written in Python |
| | **Plotly** | Every chart, with one shared theme |
| | **PDF.js 4.10** | The in-page PDF viewer, self-hosted, scripting off |
| | CSS + JavaScript assets | The post-office lobby look; no CDN, fonts self-hosted |
| Server | **Flask** | Routes, sign-in, security headers |
| | **waitress 3** | Production server, 8 threads; runs on Windows |
| | Server-side sessions | Nothing secret kept in the browser |
| | Job pool | AI runs and scans in the background (2 workers) |
| Data | **DuckDB 1.1** | Columnar, in-process analytics database, opened read-only |
| | **Polars + Apache Arrow** | Fast data frames, zero-copy from DuckDB |
| | **SQLite × 3** | Users and sessions, the activity log, the workspace |
| | **NumPy** | The forecasting formulas |
| Ingest | **pdfplumber** | Finds tables from their ruled lines |
| | **pypdfium2** | Finds captions, reads page rotation and page text |
| | **headless Chrome** | Prints PDF reports; takes screenshots for testing |
| AI | **Ollama** (local), **Anthropic Claude**, any OpenAI-compatible server | One provider layer; the default is a local model |

**Why this shape:**

- **It runs on one laptop:** `start.bat` and go. No database server, no cloud account.
- **No data leaves the building:** nothing loads from another site, and the AI can be fully local (Ollama).
- **One language, Python, from PDF to page,** so one developer can hold all of it.
- **DuckDB answers a dashboard's questions in milliseconds:** uncached queries measured under 52 ms during the speed pass.
- **Two kinds of database for two kinds of work.** DuckDB is built for analytical reading and stays read-only while the app runs. Accounts, drafts and logs need frequent small writes, which suits SQLite. Neither needs a server.

## The life of a request {#request-flow}

Every request from the browser, which is treated as untrusted, passes five checkpoints before it touches data:

| Step | Checkpoint | What happens |
|---|---|---|
| 1 | **Security gate** | Refuses cross-site requests and anything over the size limit (48 MB) |
| 2 | **Sign-in** | Loads the user from the server-side session; signed-out pages redirect to `/login`, Dash calls get a 401 that the browser turns into a redirect; idle sessions end after 60 minutes |
| 3 | **Data sync** | If a reviewer has published a new data version, the server follows the `CURRENT` pointer to it (checked at most every 2 seconds) |
| 4 | **Permission gate** | The page's `PERMISSION` is checked for the page and for every callback, on the server, and written to the activity log |
| 5 | **Page or callback** | Only now does the page's own code run. It never touches the database directly: it calls the **repository**, the one module holding all SQL, which always binds values with `?` |
| 6 | **Headers on the way out** | Security headers, including a Content Security Policy built from hashes of the page's own inline scripts, so injected code can't run; framing refused |

Beside the request path sit the supporting stores: users and sessions (SQLite, scrypt hashes), the activity log (SQLite, HMAC-chained), the workspace (requests, layouts, My files), the job pool (2 workers for AI and scans), the AI provider, and the original report PDFs (found by the file name recorded at extraction).

## The codebase and its rules {#codebase}

About **39,800 lines of Python**, plus about 6,100 lines of documentation and 3,400 lines of browser JavaScript and CSS. The tests are about 6,900 lines, almost as much as the models.

| Layer | Where | Rule |
|---|---|---|
| Pages | `dashboard/pages/*.py` | One file per page; declares `PATH`, `NAME`, `PERMISSION`, `SECTION`; only lays out the screen and reacts to clicks |
| Shared views | `indicator_view`, `charts`, `theme`, `components`, `report_pdf` | Charts, the Plotly theme, PDF reports |
| Models | `models/*.py` | The logic; `repository.py` holds every SQL query; `forecast.py` is pure NumPy |
| Database | `utils/db.py` | One DuckDB connection, a cursor per thread, a query cache |

### The rules, written down

The project's `CLAUDE.md` file writes the rules down, so they hold whether a person or the AI pair programmer writes the code:

- **Pages never touch DuckDB;** values are always bound, never pasted into SQL.
- **Every page, callback and module is documented;** a script lists any public code without a docstring.
- **A new page is one file plus one line** in `PAGES`: plug and play.
- **Ask for permissions, never compare role names:** code calls `can("review")`.
- **Everything from the browser is untrusted:** callback inputs, stored state, slider values, uploads and file names are validated again on the server.
- **Never write to the database being served.** Data changes are change requests.
- **A change to how security works updates `docs/SECURITY_MODEL.md` in the same commit;** AI changes update `docs/AI_ASSISTANT.md`.

### Where things live

| To find | Look in |
|---|---|
| App start-up, in its deliberate order | `dashboard/factory.py` |
| Every setting | `dashboard/config.py`, documented in `.env.example` |
| Security headers, CSP, cross-site refusal | `dashboard/security.py` |
| Sign-in, the permission gate, `audit()` | `dashboard/auth.py` |
| Roles and permissions | `auth/users.py` (`PERMISSIONS`) |
| Activity log | `auth/audit.py` |
| All SQL | `models/repository.py` |
| Topics definitions and stitching | `models/indicators.py` |
| Forecast formulas | `models/forecast.py` |
| Insights scan, Outlook, What if | `models/insights.py`, `models/outlook.py`, `models/scenarios.py` |
| Linked tables (the FY2024 redesign) | `models/table_links.py` |
| Change operations and checks | `models/changes.py`, `models/requests.py` |
| Publishing and rollback | `models/publishing.py`, `utils/versions.py` |
| Report Library and import | `models/documents.py`, `models/report_import.py` |
| Sources and PDF links | `models/sources.py`, `dashboard/sources_view.py` |
| AI providers, agent loop, number check | `ai/providers.py`, `ai/agent.py`, `ai/verify.py` |
| Assistant tools and rulebook | `dashboard/assistant.py` |
| Injection defences | `ai/guard.py` |
| The retired extractor | `etl/` |

## Where the data lives {#files}

```text
pdf/                          the 25 report PDFs (23 extracted)
data/analytics.duckdb         version 0: the PDF extraction, never modified again
data/versions/v0001.duckdb    version 1: history tables and built-in Topics graphs (first start)
data/versions/v0002.duckdb    version 2: 585 split tables merged (24 Nov 2026)
data/versions/CURRENT         which version is live
data/versions/log.jsonl       every publish and rollback
data/users.db                 accounts and server-side sessions (SQLite)
data/audit.db                 the activity log (SQLite, HMAC-chained)
data/workspace.db             change requests, My files index, Dashboard layouts, Report Library
data/uploads/                 upload copies, My files bytes (random names), published PDFs, AI attachments
logs/audit.log                the activity log's text copy (appended, rotated daily)
```

<p>Each data version is a complete copy of the database, about 17.5 MB, so 100 versions is under 2 GB. All are kept unless <code>DATA_VERSIONS_KEEP</code> says otherwise.</p>

## The PDF pipeline: seven steps {#pipeline}

From a PDF page to 332,000 checked cells:

| Step | Name | What it does |
|---|---|---|
| 1 | **Pre-scan** | pypdfium2 reads every page's text layer to find table captions (`Table <id>`), and reads each page's `/Rotate` flag, because landscape tables are often printed on sideways pages |
| 2 | **Find the grids** | pdfplumber traces the ruled lines that draw each table. Rules a hair apart (0.00001 pt) are snapped together, or the cells never close |
| 3 | **Match captions** | Each grid takes the caption above it, but only a caption within the grid's own horizontal span, which handles two-column pages |
| 4 | **Clean the grid** | Zero-width "sliver" columns left by shading are folded back; merged cells traced to their origin; indents kept; tables continued across pages joined |
| 5 | **Normalize** | Multi-level headers flattened; any column that's a year becomes the data year; section rows become a row group |
| 6 | **Parse values** | `1,277` → 1277; `11%` → 11 with unit %; `N/A` or `--` → empty. The raw text is always kept beside the number |
| 7 | **Load** | An atomic replace into DuckDB, CSV copies for spot checks, and every problem logged as an issue rather than guessed |

The result: **3,963 tables and 332,000 cells** in the tables `hds_tables`, `hds_values` and `hds_issues`.

### The hard cases

| Case | The problem | The fix |
|---|---|---|
| **Sideways pages** | Landscape tables on rotated pages: the text comes out sideways | Read the page's `/Rotate` and turn the grid back |
| **Lines that don't meet** | Some editions draw table rules 0.00001 pt apart: invisible, but the cells never close | Snap nearby rules together |
| **Two tables on a page** | 2000s editions print tables side by side under two captions | A caption only claims the grid beneath it, within its own column |
| **Shading slivers** | Shaded rows leave zero-width "columns" behind | Merge them back into their neighbours |
| **Tables that continue** | One table split across pages | Join to the captioned part; 700 continuations logged |
| **Years in the title** | "Total Mail Volume: FY 2021, 2022, and 2023" changes every edition | A normalised title (`title_key`) follows one table for 20+ years |

### The pipeline today

The one-time extraction script (`etl/`) is retired: it refuses to run once version history exists, because a reload would bypass review. But the same pipeline still runs inside the dashboard for new reports:

1. **Publish:** anyone can add a PDF to the Report Library (marked ★ Unreviewed).
2. **Extract:** "Extract its tables into the data" runs the same pipeline on it.
3. **Fingerprint:** the extraction is stored with a SHA-256 hash.
4. **Draft request:** it becomes an `import_report` change request.
5. **Review:** a reviewer, not the author, approves it.
6. **New version:** published; every page switches over.

The **report template** (ten rules, Word and Excel templates, a worked example) and **Check a PDF** (a dry run of the extraction that explains any problem in plain language) help future reports read cleanly. The templates are generated by `scripts/build_report_template.py` and checked in LibreOffice.

## The data model: one row per printed cell {#data-model}

Tables come in thousands of shapes. Storing each printed cell as one row lets a single schema hold them all and lets any table be compared across years.

| Table | One row per | Holds |
|---|---|---|
| `hds_reports` | Report edition (23) | Fiscal year, file, page count, SHA-256 |
| `hds_tables` | Table (3,963) | Number, title, units, `title_key`, pages, notes |
| `hds_values` | Printed cell (332,000) | Row and column labels, row group, the year it describes, raw text, value, unit |
| `hds_issues` | Extraction note (1,045) | Report, page, kind, detail |
| `hds_changes` | Published request | Who wrote it, who approved it, the version |
| `hds_value_history` | Corrected cell | Old and new values |
| `hds_indicators` | Topics graph | Its JSON definition |
| `v_hds_values` (view) | Cell | Adds `data_year` and table details |

**Example.** The FY2023 report's Table A8-6 (bills paid by method, page 82) becomes rows like these:

| Report | Table | Row | Year | Raw text | Value | Unit |
|---|---|---|---|---|---:|---|
| FY2023 | A8-6 | Mail | 2010 | 47% | 47 | % |
| FY2023 | A8-6 | Mail | 2023 | 15% | 15 | % |
| FY2023 | A8-6 | Mobile Phone | 2010 | 0% | 0 | % |
| FY2023 | A8-6 | Mobile Phone | 2023 | 19% | 19 | % |

### Five ideas that explain the data

1. **Data year is not report year.** The FY2023 report prints 2010–2023: each value carries the year it describes (the column's year if it has one, otherwise the report's year).
2. **Every edition is kept.** A restated year has one row per edition; pages show the newest and flag the change. Values are never de-duplicated across reports.
3. **`title_key` links a table across editions.** Titles are lower-cased with years and punctuation removed, so "Total Mail Volume: FY 2014, 2019, and 2024" matches its other editions. Tables are matched by this, not by table number, which changes.
4. **A series is one title, one measure and one row:** the measure is the column group (or "Value" when the header was only a year), the row is `row_group › row_label`.
5. **Raw text beside every number, and nothing overwritten.** "47%" is stored as printed next to 47 and its unit, so anyone can check the parsing; corrections are change requests, never edits in place.

### Query speed

- Each thread gets its own DuckDB cursor (connections aren't thread-safe); results come back as Polars frames through Arrow.
- A cache holds 256 results for up to 24 hours. That's safe because a version's file never changes; the cache clears on any version switch.
- Pages can warm the cache at start-up.

## Proving the numbers right {#accuracy}

There's no answer key for 332,000 cells, so the data checks itself. Many cells are printed in more than one edition: the 2010 value appears in the 2011, 2012 and 2013 reports. If extraction were sloppy, those copies would disagree.

<div class="stats"><div><b>94.3%</b><span>of cells printed twice agree exactly</span></div><div><b>194,441</b><span>of 206,297 pairs</span></div><div><b>1,045</b><span>issues logged in the open</span></div><div><b>29</b><span>cells that couldn't be read</span></div></div>

- **The other 5.7%** were spot-checked and found to be genuine USPS restatements, such as FY2018 revising a 2001 share from 32% to 34%. That's also why values are never de-duplicated across reports.
- **Every caption** in each loaded report's text layer was extracted.
- **1,045 issues** are visible on the Data Quality page. Most are informational, such as the 700 continued tables that were joined. Only 29 are cells that genuinely couldn't be read.
- **Held back on purpose:** FY2000 and FY2001 (scanned images, need OCR); FY2004 and FY2011 (not in the set); charts printed as pictures (most of FY2021) are left out rather than estimated.

> **The rule throughout:** a value that can't be read is logged as an issue, never filled in.

## Merging split tables (data version 2) {#merge}

A table printed in two halves side by side, or stacked across a page break, was extracted as separate tables. Version 2 of the data, published on 24 November 2026 through the same review process as any other change, merged them:

- **585** split tables merged: 494 printed side by side, 91 stacked.
- **687** duplicate pieces removed.
- Table count from **4,650 to 3,963**.
- All **332,000** cells came through unchanged, which was checked.

## Linked tables: across the FY2024 redesign {#linked}

The FY2024 report switched from **pieces per household per week** to **billions of pieces**, renamed things and merged categories; FY2025 retitled tables. That would break every long-term trend, so 167 explicit links carry the older series into the new layout:

| Kind of link | How | Uses |
|---|---|---|
| Units changed | Pieces per household per week **× 52 × households ÷ 10⁹** (FY2002–FY2023 series into billions) | 40 |
| Renamed rows and titles | Same values, new name (e.g. Standard Mail → Marketing Mail) | 163 |
| Categories later merged | Two old rows summed into one new row | 6 |

- **Household counts** come from the reports, or the U.S. Census Bureau (table HH-1) where a report doesn't print one.
- **Worked out in memory** for each data version (`repository.LINKED`), never written to the database, so the printed tables stay exactly as printed.
- **Newest wins, and it's flagged.** Where a carried-over value and a printed one overlap, the newest printing is used, and any view showing a carried value says so with a warning.
- **Every carried value points at the page it was printed on.** The Topics graph's **Printed & converted** tab shows each value beside the number as printed and the conversion used.

## Topics graphs and stitching {#topics-internals}

A Topics graph is a **definition, not a picture**: it records where its numbers come from, so a published graph picks up new data automatically.

```python
Line("First-Class Mail", rows=("First-Class Mail", "First-Class:"), measures=("Received",))
```

- **Stitching** gathers every value matching any of the line's listed titles, measures and row names (its aliases). Each year keeps the **newest report's** value; within a report, the earlier alias wins. That's how "Standard Mail" and "Marketing Mail" become one line.
- **Lines can be derived** as `100 − value` (the complement of a printed share), use their own tables, combine other lines (sum, difference, ratio, share, for years every input has), or be hidden and act only as inputs.
- **Caveats** appear wherever a definition changes, so nobody mistakes a renaming for a real jump.
- **23 graphs in 7 topics:** Bills & payments has 5; Mail volume, Correspondence, Advertising, Periodicals, Packages and Households & technology have 3 each.
- **Built-in graphs** nobody has edited follow the code, so wording fixes reach existing installs; a removed built-in graph leaves a "tombstone" so it doesn't come back.
- **Every graph was checked by hand year by year,** and problems were handled rather than hidden: for example, lines that can't be joined honestly across a redesign stop where the definition changes, with a note.

## Forecasting {#forecasting}

`models/forecast.py` is pure NumPy, with no dashboard code. The series are short (often 4 to 24 yearly points, with gaps), which is too little to train a machine-learning model without overfitting, so each simple formula has to prove itself on the series' own history.

### The five formulas

| Formula | Assumes | How it's fitted |
|---|---|---|
| **Linear trend** | The same amount each year | A least-squares line |
| **Compound growth** | The same percentage each year | A line through the logarithm; needs every value above 0 |
| **Damped trend** | The trend continues but levels off | Holt's method with damping; about 3,600 parameter combinations tried |
| **Recent average** | The average of the last 3 years | The mean |
| **Last value** | Nothing changes | The baseline the others must beat |

### How Auto picks: the back-test

1. **Hide** the last quarter of the series' years (at least 1, at most 6, always leaving 3 to fit).
2. **Fit** all five formulas on the earlier years and predict the hidden ones.
3. **Score** each by its mean absolute error on the hidden years. The lowest wins; near-ties go to the simpler formula.
4. **Refit** the winner on every year.
5. **Range:** the 80% likely range is the forecast **± 1.28 × the typical one-year miss × √(years ahead)**, where the typical miss is the root-mean-square of the formula's one-year-ahead misses across the history.

### A worked example: bills paid by mail

Share of bill payments made by mail, back-tested on its last 6 years:

| Formula | Average miss on the hidden years |
|---|---:|
| **Compound growth ✓** | **≈ 2.9 points** |
| Damped trend | ≈ 3.3 points |
| Linear trend | ≈ 8.2 points (a straight line would run below zero) |

The chosen equation: **value = 14.3 × (1 − 0.0728)^(year − 2025)**. That gives **13.2% in 2026** (likely 10.1–16.3%) falling to **6.7% by 2035**. Check by hand: 14.3 × 0.9272 = 13.26; 14.3 × 0.9272¹⁰ = 6.72.

### Guard rails

- **Fewer than 4 known years:** no forecast, and the page says why.
- **Shares stay between 0 and 100,** and never-negative series stay at 0 or above.
- **Forecasts start after the latest year in the whole database,** so no reported year is replaced by a guess; a line that stops earlier is carried across the gap with a wider band.
- **The horizon comes from the browser, so it's capped** (at 20 years); pages offer 1 to 10.
- **Everything refits on each run,** so new data needs no retraining step.
- **Forecasts are drawn dashed, labelled, and off by default** on topic pages, so they can't be mistaken for printed figures.

## Insights: ranking 46,612 series {#insights}

`models/insights.py` scores every series of every table, plus every Topics line, in a background scan once per data version: 46,612 series in about 25 seconds. A scan carries a format number and is redone if the format changes.

| Measure | Meaning |
|---|---|
| **Move** | The change since the previous figure |
| **Surprise** | How far the latest value landed from the forecast fitted to the earlier years |
| **Outlook** | Where the forecast says it's heading next year |
| **Revision** | How much that outlook changed since the last data version |

**Flags:** *check the printing* (a tenfold jump, a count that turned negative, a previous figure near zero), *small base*, *stale*, and *carried over* from an older table.

## Outlook: every series' ten-year call {#outlook-internals}

`models/outlook.py` takes every series' ten-year projection from the insights scan and classifies it with `insights.classify`:

| Class | Series (version 2) |
|---|---:|
| Holding steady | 1,655 |
| In decline | 305 |
| Coming up | 80 |
| Too uncertain to call | 459 |
| **Called in all** | **2,499** |

The AI writes a two-to-four-sentence summary **once per scan**, from a facts sheet. Each series is named with its row, column and table, and the model is told never to guess what a label means. Every number in the summary must be in the facts; if any isn't, the code-written plain summary (`outlook.plain`) is shown instead.

## What if: scenarios from drivers {#whatif-internals}

`models/scenarios.py` and `dashboard/whatif_view.py`:

1. **The question** goes to the AI, which returns assumptions about the six `DRIVERS` as JSON: home internet, online shopping, e-bills, packages by USPS, First-Class Mail, advertising mail.
2. **Code rebuilds them** (`clean`): unknown drivers dropped, sizes clamped to limits. The browser's slider values are untrusted too and are cleaned the same way.
3. **Every series' path** is worked out by code (`apply`): each series moves according to how it has moved with each driver in the past (884 series in the example scenario).
4. **The story** is written by the AI and number-checked.
5. **Limits:** `ai` permission, checked in every callback; jobs are owner-only; 10 AI scenarios per person per hour (`AI_WHATIF_PER_HOUR`).

## Sources and the PDF viewer {#sources}

- **Every view of table data shows where its numbers were printed** (`models/sources.py`, `sources_view.sources_list` / `source_line`): report, table, PDF page.
- **Page numbers are positions in the PDF file** (1-based, what `#page=N` opens), not the printed page numbers.
- **Links open the dashboard's own viewer** in the same tab, with Back and Full screen; only `/pdfjs/` may be framed.
- **PDFs are found by the file name recorded at extraction,** never from browser input, so no one can ask for an arbitrary file.
- **PDF.js is self-hosted** in `dashboard/static/pdfjs/` (not `assets/`, which Dash loads into every page), with PDF scripting off; its viewing history goes to an in-memory stand-in rather than local storage.
- **A carried-over value** always points at the table it was printed in.
