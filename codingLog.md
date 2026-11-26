# Coding Log

The first part of this log describes the project as it stands now. The dated entries under **Change history** record how it got there, oldest first. Earlier entries mention things that have since been replaced, such as the `sales` demo table; the current state is described here.

## Overview

ChallengeX Analytics is a Dash dashboard over the USPS Household Diary Study (HDS) annual reports. The reports are PDFs in `pdf/`. An extraction pipeline (`etl/`) pulls every captioned table out of them into DuckDB, and the dashboard lets users browse any table, compare a table across report years, project trends forward, and review extraction problems.

The stack is Dash for the UI, DuckDB as an embedded analytical database, Polars for shaping query results, pdfplumber/pypdfium2 for PDF extraction, and numpy for forecasting. Everything runs locally with no separate database server.

## Architecture

```
pdf/*.pdf ──► etl/ (run by hand) ──► data/analytics.duckdb ──► models/repository.py ──► dashboard/pages/*
                 │                         hds_* tables              all SQL                 Dash UI
                 └─► data/staging/<report>/*.csv (spot-check copies)
```

- Extraction runs outside the app: `python -m etl.load_hds <pdf ...>` or `--all`. The dashboard never parses PDFs; it only reads DuckDB.
- The repository pattern holds: every query lives in `models/repository.py`, and pages ask it for shaped DataFrames.
- Forecasting formulas live in `models/forecast.py` as plain functions over lists of years and values, independent of Dash and DuckDB.

### Why these tools

- **Dash:** a Python-native interactive dashboard with no separate JavaScript frontend.
- **DuckDB:** fast SQL analytics in-process. The app opens the file read-only, so several workers can share it, and the loader writes it between runs.
- **Polars:** fast, expressive shaping of query results, such as pivoting a table back into its printed layout.
- **pdfplumber:** almost every HDS table is a ruled grid, and pdfplumber's line-based table finder reads those reliably. pypdfium2, which comes with it, does a fast text pre-pass to find pages with captions and sideways pages.
- **numpy only for forecasts:** the series are short and yearly, so simple trend formulas scored against the series' own history fit better than a statistics or machine-learning library.

## Project structure

| Path | Purpose |
|---|---|
| `app.py` | Entry point (`python app.py`, `gunicorn app:server`) |
| `dashboard/config.py` | Environment-driven settings (host, port, DB path, mock mode, cache, DuckDB tuning) |
| `dashboard/factory.py` | Builds the Dash app, the DuckDB manager and the repository; registers pages; `/healthz` |
| `dashboard/layout.py` | Shell: sidebar nav, global filters (report editions, data years), top bar |
| `dashboard/state.py` | Client state contract: `filter-state` and `refresh-token` stores |
| `dashboard/theme.py` | Plotly template, palette, `label_axes` / `value_axis_title` / `short_label` |
| `dashboard/components.py` | Layout primitives, DataTable defaults, `table_columns` (plain-English headers) |
| `dashboard/pages/` | Overview, Table Explorer (`tables.py`), Compare Across Years (`compare.py`), Future Insights (`insights.py`), Data Quality (`quality.py`) |
| `dashboard/assets/styles.css` | All styling |
| `etl/pdf_tables.py` | Finds captioned tables in a PDF and returns their cells |
| `etl/normalize.py` | Turns a table grid into long `hds_tables` / `hds_values` rows |
| `etl/load_hds.py` | CLI: extract, normalise, write staging CSVs, replace a report in DuckDB |
| `models/schema.py` | DuckDB schema (`hds_*` tables, `v_hds_values` view) |
| `models/repository.py` | All dashboard SQL (`HdsFilters`, `AnalyticsRepository`) |
| `models/forecast.py` | Trend formulas, back-testing, likely ranges, trend summaries |
| `utils/db.py` | `DuckDBManager` (per-thread cursors, read-only reopen, TTL+LRU query cache) |
| `utils/mock_data.py` | Deterministic synthetic HDS data for `USE_MOCK_DB=true` |
| `tests/` | `test_smoke.py` (app, DB, repository), `test_etl.py` (extraction), `test_forecast.py` (formulas) |
| `scripts/app-control.ps1`, `start.bat`, `stop.bat` | Run the app in the background |
| `pdf/` | Source reports |
| `data/` | `analytics.duckdb` and `staging/` CSVs (both generated, git-ignored) |

## Data model

One long-format schema holds every table, whatever its shape, so tables can be compared across reports:

- `hds_reports`: one row per PDF (`report_id` such as `FY2024`, fiscal year, source file, page count, hash).
- `hds_tables`: one row per extracted table or table part, with number, title, subtitle, units, normalised `title_key` for cross-report matching, pages, source note, and extraction method.
- `hds_values`: one row per data cell, with row group and label, indent level, column label and group, `period_year` when the header is a year, raw text, parsed value, and unit (`%`/`$`).
- `hds_issues`: extraction problems to review.
- `v_hds_values`: values joined to their table, with `data_year` = period year, else the report's year.

Key decisions:

- **Values are never de-duplicated across reports.** USPS restates earlier years in later editions, so `report_id` is part of a value's identity. The dashboard uses the newest edition per year by default and can show every edition.
- **No primary keys.** The loader replaces a report by delete-then-insert in one transaction, which DuckDB's indexes reject on keyed tables. The loader keeps ids unique.
- **Raw text is kept next to every parsed value**, so any number can be checked against the PDF.

## Runtime flow

1. `app.py` calls `create_app(settings)` in `dashboard/factory.py`.
2. The factory creates a `DuckDBManager`. A file database gets the empty `hds_*` schema if it's missing, then reopens read-only. Mock mode seeds synthetic data in memory instead.
3. An `AnalyticsRepository` is created and injected into each page's `register_callbacks`.
4. The shell's sidebar filters write `filter-state`. Every data callback reads it, plus `refresh-token`, which clears the query cache when "Refresh data" is clicked.
5. Pages call repository methods, which return memoised Polars DataFrames, and render Plotly charts and DataTables.

## Running

```bash
.\stop.bat                                   # the app holds the DB open; stop it before loading
python -m etl.load_hds --all --workers 6      # or list specific PDFs
.\start.bat                                  # .\start.bat mock for synthetic data
python -m unittest discover -s tests -t .     # 37 tests
```

## Current status

- **Loaded:** 23 of 25 report PDFs (FY2002–FY2025, plus the separate FY2012 Appendix A file). That is 4,650 tables and 325,596 numeric values describing 1987–2025.
- **Held back:** FY2000 and FY2001 (`HDS-FY-2000.pdf`, `HDS-2001.pdf`), by choice, because they use a different caption style (`Table A 3`) that hasn't been handled yet.
- **Removed from `pdf/` by the project owner:** the 2012 Report to Congress (not an HDS report) and one fully scanned report.
- **Coverage:** every table caption in each loaded report's text layer is extracted.
- **Cross-report agreement:** 94.9% of ~200k cell pairs with unambiguous keys agree. The rest are USPS restatements.
- **Dashboard pages:** Overview, Table Explorer, Compare Across Years, Future Insights, Data Quality.

## Open items

- **OCR:** FY2021 is mostly image pages (only its 16 A8 trend tables are text), and FY2019's A8 trend tables (pages 68–84) are images. Both need OCR, and Tesseract isn't installed.
- **FY2000 / FY2001:** support their caption style, then load them.
- **Metrics:** link tables whose titles changed between editions (e.g. "Shares of Bills Paid by Method" vs "Bills Paid by Method") so they compare and forecast as one series. This was deferred by the project owner as the next step.
- **Header gaps:** some sub-columns don't inherit their group header (Table 7.1's four "Percent Growth" columns), so their labels are ambiguous.
- **Stray measure:** a title line occasionally ends up as a column measure (e.g. "Years 2000 - 2016 (Recruitment Data)").
- **Charts:** figures in the PDFs are not extracted.
- **Nondeterministic picks:** `get_group_series` and `get_compare_series` choose one value per row and year with `row_number() ... ORDER BY fiscal_year DESC, table_id`. When a table prints the same row label twice under one measure, that isn't a full order, so a reload can pick a different cell (and a different forecast) for 12 tracker series checked. Adding `row_idx, col_idx` to the ORDER BY would settle it.

# Change history

## 2026-10-17 – Multi-page shell, DuckDB connection manager, mock mode

### Entry point and package rename

The app now starts from a root `app.py` (`python app.py`, `gunicorn app:server`). Because a top-level `app.py` and an `app/` package can't coexist (Python imports the package first), the UI package was renamed from `app/` to `dashboard/`. `python -m dashboard.main` still works as a shim.

### Multi-page navigation

`dashboard/factory.py` creates the Dash app with `use_pages=True` and registers four pages explicitly from `dashboard/pages/` (Overview, Product Trends, Demographics, AI Insights & Forecasting). Explicit registration was chosen over folder auto-discovery so import order and dependencies stay visible. Each page module exposes `PATH`, `NAME`, `layout()` and `register_callbacks(app, repo)`, so pages receive the repository by injection rather than through globals.

`dashboard/layout.py` builds the shell: a sidebar with navigation and global filters (date range, categories, regions), a top bar with the data-source badge, and the page container. The layout collapses to a single column with horizontal nav under 900px.

### Connection management and caching

`utils/db.py` now has `DuckDBManager`:

- one root connection per process, with a separate cursor per thread (DuckDB connections aren't thread-safe; cursors are)
- bootstrap runs once on a writable connection, then file databases reopen read-only so several worker processes can share the file
- `query()` returns Polars DataFrames and memoises them in a TTL + LRU `QueryCache`, keyed on whitespace-normalised SQL plus parameters
- `execute()` is for writes and clears the cache; "Refresh data" in the UI also clears it
- `health()` backs the `/healthz` endpoint

### Application state

Client state lives in two `dcc.Store`s in the shell (`dashboard/state.py`): `filter-state` (session-persisted filters) and `refresh-token`. Every data callback depends on both. The repository turns the filter store into a `SalesFilters` object that renders parameterised SQL, so filters never get string-formatted into queries.

### Mock database

`USE_MOCK_DB=true` seeds an in-memory DuckDB with deterministic synthetic sales (`utils/mock_data.py`) using the same `sales` schema, so every query runs unchanged. Values come from salted `hash()` of the row id, not `random()`, so the data is the same on every boot.

### Verification

`tests/test_smoke.py` (stdlib `unittest`) covers the cache, the connection manager (mock, file bootstrap, read-only enforcement, per-thread cursors), repository filters, and app boot. The boot test fires every server-side callback through Dash's HTTP endpoint.

### Known gaps

- The dataset has region only. The Demographics page says so and is ready for a customers table.
- The forecast is a linear baseline with a residual band, a placeholder for a real model. It needs 4+ months of history; the 12-row live CSV only has 3.
- `pyarrow` is optional. Installing it enables zero-copy DuckDB→Polars.

## 2026-10-17 – PDF extraction pipeline and HDS schema

### What the data is

`pdf/` holds the USPS Household Diary Study annual reports (FY2000–FY2025): mail volumes by mail class and content, broken down by household demographics. The dashboard's job is to compare every table across reports, so the pipeline extracts all captioned tables, not a chosen subset.

### Pipeline (`etl/`)

`python -m etl.load_hds <pdf ...>` or `--all` (optionally `--workers N`). Extraction runs outside the app; the dashboard only reads DuckDB.

- `etl/pdf_tables.py` finds tables. Almost every HDS table is a ruled grid, so pdfplumber's line-based finder is the primary path. Each grid is matched to the nearest `Table <id>` caption above it. Text lines are split at column-gutter-sized gaps first, so a caption on a two-column page (2000s reports) never merges with the neighbouring column. Shaded cells create sliver columns that push a year header one column away from its values; `_compact` merges neighbouring columns that never both hold text and whose text overlaps on the page. Merged cells are tracked back to their origin cell. An uncaptioned grid directly after a table (stacked halves of a wide table, or a table running onto the next page) becomes a continuation part. Charts are skipped.
- `etl/normalize.py` turns a grid into long rows: multi-level headers (`Letter Size Envelope | 2014`), year columns -> `period_year`, section rows and indentation -> `row_group`, repeated header blocks part-way down a table, and side-by-side panels sharing one grid.
- `etl/load_hds.py` replaces a report atomically and writes a wide CSV per table to `data/staging/<report>/` for spot checks against the PDF.

### Schema (`models/schema.py`)

`hds_reports`, `hds_tables`, `hds_values` (one row per cell, with raw text and parsed value), `hds_issues` (review log), and view `v_hds_values` (`data_year` = period year, else report year). No primary keys: DuckDB rejects delete-then-reinsert of the same key in one transaction, and the loader replaces reports that way. The old `sales` table is still in the file because the dashboard pages query it; it goes when the pages move to `hds_*`.

### Verification (FY2003, FY2015, FY2024)

- Coverage: every table caption in the 2003 report's text was extracted (271 + E.1–E.3); 2015 and 2024 likewise.
- Cross-report agreement: values printed in both the 2003 and 2015 editions (the 1987 baseline columns) match in 1,236 of 1,246 cells (99.2%). The rest are differences printed in the PDFs themselves (e.g. 'Received no advertising, 18–21, 1987': 1.0 in 2003, 5.8 in 2015).
- Unparsed cells: 14 of 53,159, two of them genuinely merged in the PDF (`'54 0.5'`), logged in `hds_issues`.
- `tests/test_etl.py` covers parsing, header/section/panel normalisation, reload idempotency, and two real pages of the 2024 report.

### Known gaps

- Figures (charts) are not extracted.
- Tables printed without ruling lines fall back to pdfplumber's whitespace strategy (`method = 'text'`); none occurred in the three test reports.
- The 2000/2001 reports use `Table A 3`-style ids that haven't been tested yet.

## 2026-10-17 – All reports loaded, dashboard rebuilt on the HDS tables

### Loading

23 of 25 PDFs are loaded (FY2000 and FY2001 are held back: different caption style). Extraction fixes found while loading them:

- Sideways pages (FY2012 appendix): pdfium reports each character's angle in unrotated page space, so the pre-pass computes the absolute `/Rotate` each page needs and extracts from an in-memory rotated copy. Pages that already carry the right `/Rotate` (FY2009 appendix) are left alone.
- pdfplumber treats a line as horizontal only if top == bottom exactly; FY2018's rules differ by 1e-5 pt and were dropped. They are passed back squared up as explicit lines.
- Caption pieces on one text line are joined left to right (baselines can differ by 2 pt), and the page pre-filter ignores line breaks inside a caption (`Tabl\r\ne A2-36`).

Every caption in each report's text layer is now extracted, except where the pages have no text layer: FY2021 (chapters and appendices A1–A7 are images; only the 16 A8 trend tables are text) and FY2019's appendix A8 trend tables (pages 68–84). Those need OCR.

Cross-report check: cells printed in two editions with a key that is unique in each report agree in 94.9% of ~200k pairs. Spot checks of the rest show restatements by USPS (e.g. FY2018 revised the 2001 'Personal' share of First-Class Mail sent from 32% to 34%), which is why values are never de-duplicated across reports. Some tables leave sub-columns without their group header (Table 7.1's four 'Percent Growth' columns), which makes those columns ambiguous when matched across reports.

### Dashboard

The `sales` table, `data/sales_demo.csv` and the CSV bootstrap are gone. File databases bootstrap the empty `hds_*` schema; mock mode seeds four synthetic editions with a trend table and a demographic table.

- `models/repository.py`: `HdsFilters` (report editions, data-year range) and queries for totals, report summary, a table rebuilt as printed (`get_table_grid`, side-by-side panels listed panel by panel), comparable tables (same normalised title in 2+ reports), and comparison series.
- Comparison picks a table title, a measure (`column_group`, or "Value" for year-only columns) and rows (`row_group › row_label`). Each year takes the newest edition that printed it; "Show every report's value" plots each edition separately to expose restatements.
- Pages: Overview, Table Explorer, Compare Across Years, Data Quality.

Not done yet: curated metrics that link tables whose titles changed between editions (e.g. 'Shares of Bills Paid by Method' vs 'Bills Paid by Method').

## 2026-10-17 – Chart/table labels and Future Insights

### Labels

`dashboard/theme.py` gained `label_axes` (axis titles, unit prefix/suffix, legend title), `value_axis_title` (y-axis title from the table's units line, e.g. "Pieces per Household per Year", falling back to Percent/Dollars/Value) and `short_label` (legend-sized names, full text kept in the hover). `table_columns` maps repository names to plain headers ("data_year" -> "Year", "report_id" -> "Report edition") and shows year and page columns without thousands separators (they were rendering as "2,019"). Compare uses the shared row group as the legend title and drops it from each entry.

### Forecasting (`models/forecast.py`)

Series are short (about 7,000 of ~47,000 row/column series have 8+ years) and gappy, so the formulas are simple and are scored before being trusted: linear trend, compound growth (log-linear), damped trend (Holt with damping, grid-searched, fitted on an interpolated yearly grid), recent average (last 3), last value, and Auto.

- `evaluate` hides the last up-to-3 known years, forecasts them from the years before, and reports MAE and MAE as % of level. Auto takes the lowest MAE; ties go to the simpler formula.
- The 80% likely range is ±1.28 × RMSE of the formula's one-step-ahead errors over the history (gaps scaled by √years), widened by √horizon.
- Percent series are clipped to 0–100 and never-negative series to ≥ 0. Compound growth falls back to linear if a value is ≤ 0.
- Fewer than 4 known years: no forecast, and the page says why.

### Future Insights page (`dashboard/pages/insights.py`)

- Section A: pick any table with a 4+ year row (including single-report trend tables), a column, rows, formula, years ahead (1–10) and a "history from" year. The chart draws history solid, the forecast dashed with the likely-range band, and a "Forecast →" divider. Tables list forecast values with ranges, and every formula's back-test score with the one used ticked.
- Section B: pick a table, column and category (row group, or "All rows"). One row per category: years of data, span, latest value, average yearly change (%/yr for levels, points/yr for percents), forecast and its year, change to forecast, direction (±1 counts as flat), formula, past error. Bars show projected change. Clicking a row loads it into Section A through the `fi-pick` store.
- Rows whose data ends early are forecast from their own last year; the "Forecast year" column shows which.

`tests/test_forecast.py` checks exact recovery of linear and compound series, damping, bounds, gaps, Auto's choice, the 4-year minimum, band shape and trend summaries.

## 2026-10-17 – Visual overhaul (midnight theme)

The dashboard moved from a plain light admin look to a dark, high-contrast design.

- **Theme** (`dashboard/assets/styles.css`, rewritten): deep navy page with soft radial colour glows, glass cards that lift and glow on hover, a gradient brand mark, a sidebar whose active link gets a glowing gradient bar, a frosted sticky top bar, gradient page titles under a small "Household Diary Study" label, and bigger, bolder type (15px base, 30–44px titles, 30–42px KPI values). Inter is loaded from Google Fonts (`FONT_CSS` in `factory.py`), falling back to the system sans.
- **Motion**: pages fade in on navigation; sections and KPI tiles rise in one after another; dropdown menus, chips, buttons and slider handles animate; charts animate between updates (`TRANSITION` in the Plotly template). All of it switches off under `prefers-reduced-motion`.
- **Controls**: dcc.Dropdown (react-select) restyled with 44px fields, a focus ring, animated menus with a highlighted active option, and gradient pill chips for multi-select; sliders get a gradient track and a glowing handle; the checkbox becomes a toggle-style chip.
- **Tables** (`components.data_table`): fill the card width and wrap long text instead of scrolling sideways (horizontal scroll only appears when the window is too narrow even with wrapping); zebra rows, row hover highlight, and sort arrows kept beside their header (dash-table's `.column-header-name { flex-grow }` pushed them apart on right-aligned number columns). Table Explorer hides the Group column when a table has no row groups.
- **Charts** (`dashboard/theme.py`): dark Plotly template on the validated categorical palette's dark steps, checked with the dataviz validator against the card surface `#121a2f` (all checks pass). 3px lines with ringed markers; end-of-line direct labels when four or fewer series are plotted; Overview bars coloured on a one-hue blue scale by how many report editions printed each year, with a labelled colour bar; the forecast chart shades the projected years; tracker bars use reserved status colours (up / down / no forecast), always with the signed value printed on the bar.
- **Units fix found while reviewing the screenshots**: a table mixing share rows (%) with volume rows showed "80k%" on the axis because the first row's unit was used. `common_unit` now applies a unit only when every plotted value shares it, and each forecast series uses its own unit for its bounds.
- KPI tiles take an icon and an accent colour (`kpi_card(..., icon=, accent=)`).

Checked by rendering every page in headless Chrome at 1600px and 1000px wide.

### Fix: unreadable table hover (2026-10-17)

dash-table's built-in stylesheet paints a hovered row near-white (`--hover: #fdfdfd` on the `<tr>`) and selected cells translucent red. The overhaul made cells transparent with only a 12% blue tint, so the white row showed through behind white text. `styles.css` now re-points dash-table's CSS variables at the dark theme, clears the row background, and gives hovered and selected cells an opaque dark-blue fill (`#1b2b4b` / `#1e3358`) with white text. The old translucent rules in `components.data_table` were removed. Verified by hovering a row in headless Chrome through the DevTools protocol: the hovered cell computes to `rgb(27, 43, 75)` background, white text, transparent row.

## 2026-10-19 – Forecasts start after the latest reported year

Each series used to be forecast from the year after its own last data point. A row last printed in the FY2023 report was therefore "forecast" for 2024 and 2025, years that other tables already report.

- `models/forecast.py`: `forecast()` takes `start_year`. Forecast years run from `max(last known year + 1, start_year)` for `horizon` years. The band still widens with the square root of the distance from the row's own last known year, so carrying a trend across a gap gives a wider range.
- `models/repository.py`: `get_latest_data_year()` returns `MAX(data_year)` over all loaded values, ignoring filters.
- `dashboard/pages/insights.py`: both sections pass `start_year = latest data year + 1` (2026 with the current data). The "Forecast →" divider and shading now begin where the forecasts begin, and the tracker's axis reads "Projected change from the latest value by <year>". The caveat explains the start year. "Years ahead" counts from 2026.
- `tests/test_forecast.py`: two new tests cover the gap (the trend is carried across it and the band is wider) and confirm that `start_year` never moves a forecast earlier. 39 tests pass.

## 2026-10-19 – Spatial glass redesign

The dashboard was restyled from a design brief that asked for a 3D "spatial interface": glass panels with chrome edges floating in a dark void, crystalline 3D bars, cursor-driven tilt, interaction hints and moving light.

- **`dashboard/assets/styles.css`** (rewritten):
  - The page is a near-black "obsidian" background with a reflective floor gradient.
  - Cards are glass slabs (`backdrop-filter`) with a chrome edge. The edge is a gradient ring masked to 1px, and it sweeps on hover through a registered `--chrome-angle`. Each card also has a thick lower edge and a floating shadow, and a sheen that follows the cursor (`--mx`/`--my`).
  - The sidebar and top bar float as glass slates. Nav icons sit in etched wells with a cyan glow.
  - The Data Years slider is a glowing, flowing path recessed into the glass.
  - UI accents are more saturated (blue `#3b82f6`, violet `#a855f7`, cyan `#22d3ee`). Chart series colours in `theme.py` are unchanged because they are the CVD-validated palette.
- **`dashboard/assets/fx.js`** (new; Dash loads it automatically):
  - A background canvas draws drifting caustic light, wavering "refraction" bands and particle streams with trails. It is capped at 30 fps and paused while the tab is hidden.
  - Pointer handling tilts KPI tiles and nav links toward the cursor and moves the sheen on every card.
  - Drag hints hide after the first drag.
  - Under `prefers-reduced-motion`, the canvas, tilt and animations are all off.
- **Overview chart** (`dashboard/pages/overview.py`) is now 3D crystal pillars:
  - One translucent `Mesh3d` holds every pillar. The pillars are mostly self-lit, with a specular glint and a fresnel rim, and are coloured by editions on a blue → ice-cyan scale whose lightness rises with the count.
  - Other layers: a glass floor, a faint mirrored reflection under it, bright facet edges, and hover markers on the pillar tops.
  - Drag orbits the chart (turntable). An animated hand hint says so.

Deliberate limits:
- The whole page is not tilted isometrically, because rotated text blurs and transforms trap dropdown menus.
- Panels that contain charts lift on hover but never rotate, because Plotly's hover positions ignore CSS rotation.
- The control panels holding dropdowns don't move at all.
- Real reflections and caustics aren't possible in a browser; the canvas and gradients approximate them.
- The Future Insights tracker bars stay 2D, since signed horizontal bars with labels read better flat.

Checked in headless Chrome (SwiftShader WebGL) at 1600px and 820px: Overview and Future Insights. 39 tests pass.

## 2026-10-19 – Overview matched to the concept image

The Overview page was restyled toward the concept image (`Gemini_Generated_Image_roxf71roxf71roxf.jpg`). Per the project owner, objects should hold still: the look matters, not motion. The moving background stays.

- **Chart locked in place:**
  - `scene.dragmode=False`, plus a per-graph Plotly config (`scrollZoom: False`, `displayModeBar: False`) passed through the new `config` argument of `components.graph`.
  - Hover still works.
  - The "drag to orbit" hint is replaced by a static "Hover a pillar for its numbers" pointer.
- **Pillars:**
  - Clear ice glass on a white-to-steel-blue editions scale, with white facet edges, a rimmed glass floor and a curved light line on the floor.
  - The busiest year after the first (2012 in the live data, after the 1987 baseline) is lit up with a white core and a bloom. It carries a floating callout and is fed by a deterministic stream of light sparks.
  - Plotly's 3D markers ignore alpha inside colours, so the bloom uses `marker.opacity` and the sparks use brightness instead.
- **Styling:**
  - Neutral obsidian black with silver chrome edges, plus a blurred spectral flare in the bottom-left corner.
  - The sidebar leans back as a frosted slate (static `rotateY(7deg)`), with the logo in its own glass tile.
  - KPI tiles are dark extruded blocks with light spilling out underneath. The cursor tilt was removed everywhere; only the sheen follows the cursor.
- **Reports panel:**
  - It shows 8 rows, on a glass plate that leans back in perspective.
  - Only the plate (`::before`/`::after`) is tilted. dash-table measures its columns on screen, and tilting the table itself shifted and clipped them.
- The decorative year "network" in the image's top-right corner was not copied, because it isn't backed by data.

Checked in headless Chrome at 1600px. 39 tests pass.

## 2026-10-19 – 1987 hidden from the Overview chart

The 1987 baseline pillar (about 40k values, reprinted by every early report) dwarfed every other year, so the Overview's 3D chart no longer draws it (`HIDDEN_YEARS = (1987,)` in `dashboard/pages/overview.py`). This is display only. The database, the KPI tiles ("1987–2025"), the Data Years filter, the Reports table and every other page still include 1987. The highlighted pillar is now simply the tallest one shown (2012), and the height axis has a little headroom so the callout clears the top edge.

## 2026-10-19 – Floating sidebar and top bar

Both were made to float in the void like the concept image (CSS only, `dashboard/assets/styles.css`).

- **Sidebar:**
  - It is sized to its contents (`align-self: start`, `max-height`) with open space all round, instead of filling the screen height.
  - It is mostly clear frosted glass (22% fill, `backdrop-filter: blur saturate brightness`), so the moving background shows through. It has a diagonal glare streak, a lit top-left rim and a darker lower-right rim, and a thin glass thickness on its right edge.
  - Its shadow is cast far below and behind it rather than directly underneath.
  - The DuckDB footer now sits just under the filters.
- **Top bar:**
  - The bar's background and border are gone.
  - The page name, the LIVE DATA badge and the value-count and updated chips are each a separate glass pill with its own offset shadow and glow.
  - The bar is no longer sticky, because with no backing the chips would overlap content scrolling under them.

## 2026-10-19 – Reports table on one page

The Overview's Reports table shows every report on a single page (`page_action="none"`), so sorting covers the whole list instead of one page of 8. `components.data_table` gained a `page_action` argument (default `"native"`, so other tables still paginate). The taller glass plate behind it now leans back more gently (`perspective(3200px) rotateX(6deg)`) so its bottom doesn't flare past the page edge, and `.main` clips horizontal overflow so a tilted plate can never cause a sideways scrollbar.

## 2026-10-19 – Every table on one page

Following the Overview's Reports table, every DataTable in the dashboard now shows all of its rows on one page, so sorting always covers the whole table.

- `components.data_table` always uses `page_action="none"`, and its `page_size`/`page_action` arguments were removed.
- Callers on the Table Explorer, Compare, Future Insights (forecast values, formula scores, category tracker) and Data Quality pages were updated.
- Clicking a tracker row still opens it in Section A. `derived_viewport_data` is now simply every row in its current sort order.
- Largest cases: Table Explorer's biggest printed table is 81 rows. Data Quality's issue list is 37 rows with the default issue types and 1,045 if every type is selected. Compare with "Show every report's value" can run to a few hundred rows.

## 2026-10-19 – Table background on the Table Explorer

Picking a table on the Table Explorer now also shows an "About this table" panel, built from `understanding_tables.md`.

- **`models/table_guide.py`** (new, pure functions like `forecast.py`): `describe(fiscal_year, table_number, title, units, subtitle, row_groups)` returns a `TableGuide` with these parts:
  - **Section.** The table is placed by its number and the report's era: FY2002 (chapters 1–10), FY2003 (chapters 1–9), the standard FY2005+ layout (E, 1–7, B), Appendix A1–A8 sections, and the FY2024+ `A-x` appendix, whose topic comes from the title. Unrecognised numbers fall back to the title's topic.
  - **What the section covers and why USPS tracks it.**
  - **What the numbers mean**, decoded from the units, plus the data source (diary, recruitment interview or both).
  - **Categories** the table breaks down by (income, age, education, home ownership, location, household size, employment, internet access, mail class, sender/industry, contents, payment method, reading/response, DK/RF), detected from the title and row groups, each with what it means and why it matters.
- **`AnalyticsRepository.get_table_context(table_id)`:** row groups in printed order, the years the values describe, the most years any row has (forecastable at 4+), and how many reports printed the same `title_key`.
- **`dashboard/pages/tables.py`:** the panel sits under the table details. Its history list links to Compare Across Years when the title appears in 2+ reports, and to Future Insights when a row can be forecast.
- **Checked:** all 4,650 loaded tables get a named section. 691 have no detectable breakdown category (mostly simple totals), so that list is omitted for them. `tests/test_table_guide.py` adds 6 tests, for 45 in total.
- **Doc fix:** `understanding_tables.md` §8.3 had FY2002 and FY2003 sharing one layout. They don't, and the section now has both.
- **Known limit:** "Printed in N reports" uses `title_key`, so a title carrying extra words (FY2025's E.1 "…by Households *in* FY2025") counts as its own table. This is the same title-linking gap already listed under Open items.

## 2026-10-19 – Chart axes fitted to their data

**Symptom:** on Future Insights, the projection chart sometimes opened with a far too large y-axis. For example, 0–250% for "Treatment of Advertising Material by Household Income", whose values never pass 50%. Clicking Autoscale fixed it.

**Cause:** the built figure never sets a range (checked: its drawn values span about 7–45). But every chart animates between updates (`TRANSITION` in the Plotly template), and Plotly doesn't reliably recompute autoranged axes during an animated update. The chart could therefore keep the previous figure's span.

**Fix:**
- New `theme.fit_axes(fig, axes, pad, include_zero)` computes each numeric axis's range from every value actually drawn (history, forecast and the likely-range band) and sets it explicitly with `autorange=False`. Never-negative data stops just below zero.
- It is applied to the Future Insights projection chart, the category-tracker bars (x includes zero with room for the printed values; the y range has one slot per row) and the Compare Across Years chart, which had the same animation.

**Checked:** every forecastable and comparable table was built with its default selections, and each axis covers all drawn values without being oversized. That was 317 projection charts, 346 tracker charts and 365 Compare charts, with 0 problems.

## 2026-10-21 – Speed pass

Measured first (every query against the real file, callbacks in-process, and each page in headless Chrome), then fixed what the numbers pointed at. Queries were never the problem: all ran in under 52 ms uncached.

- **Plotly template:** `theme.py` set the default to `"plotly_dark+challengex"`, which Plotly re-merges and re-validates on every `go.Figure()` (11.6 ms each). It is now merged once into `challengex_dark` (0.2 ms, identical output).
- **Overview figure cached:** `_cached_years_figure` memoises the 3D pillar figure on its data (`lru_cache`), so the callback dropped from 47 ms to 5.5 ms (366 ms to 6 ms on the first call).
- **Startup warm-up:** pages may expose `warm(repo, filters)`; `factory.warm_cache` runs them at boot with the sidebar's starting filters, so the first visit hits a warm cache (about 0.4 s at startup).
- **Cache lifetime:** `CACHE_TTL_SECONDS` defaults to 86400 instead of 300. The file is read-only while the app runs and "Refresh data" clears the cache.
- **Dependencies:** `pyarrow` (zero-copy DuckDB→Polars), `orjson` (Plotly's fast JSON) and `waitress` are now in `requirements.txt`. `python app.py` serves with waitress (8 threads) unless `DEBUG=true`; waitress doesn't write per-request access lines to the log. pyarrow also fixes a crash: without it, rows were turned into a DataFrame with types guessed from the first 100 rows, and 33 of 4,650 tables (a column null in its first rows) failed to open in Table Explorer. All other repository results were checked to be identical with and without it.
- **Large tables paginate:** `data_table(id, page_size=...)`. Data Quality's issue list and Compare's values use 100 rows per page; their default views fit on one page, so they look as before. Native sorting orders every row, not only the visible page (checked: sorting by page gives 278, 277, 276 first, the same as the database). With every issue type selected, the list no longer blocks the browser for 270 ms. Other tables still show all rows.
- **Insights:** clicking a tracker row no longer re-sends both 347-entry table lists; only Section A's table value changes.
- **Light layer (`fx.js`):** light pools are pre-rendered sprites instead of five full-screen gradients per frame; particle trails are stroked in 12 batches instead of about 1,400 single segments; the canvas is drawn at 1x device pixels at most and holds still while anything scrolls.
- **Glass (`styles.css`):** `backdrop-filter` is removed from cards, callouts, the pointer hint and dropdown menus, with slightly denser fills (cards 0.58 → 0.70). The blur re-ran under every glass element on every canvas frame, and the KPI tiles and menus are opaque, so it was invisible there. The sidebar, the Overview chart stage and the top-bar pills keep their frosting.
- **Looping effects** (brand-mark shimmer, slider track flow, slider handle glow, status-dot pulse) now animate `transform`/`opacity` on pseudo-elements instead of `background-position`/`box-shadow`, so they no longer repaint every frame.
- **Shorter motion:** chart transitions 450 → 180 ms; page fade 0.35 → 0.2 s; section rise 0.6 → 0.35 s with half the stagger; KPI rise 0.8 → 0.45 s.

Results in headless Chrome at 1600px: settled idle frames on every page went from 17–21 ms (Overview spiking to 158 ms) to 4.2 ms; the Overview loads in 231 ms instead of 623 ms; callbacks run in 5–20 ms in-process. Checked: all 45 tests pass, no console errors, tracker clicks still open the row in Section A, pagination and sorting work across pages, and the pages look as before.

Not done: rewriting charts as plain dicts to skip Plotly's validation. After the fixes above it would save about 10 ms a callback, and it would mean reworking the shared `fit_axes`/`label_axes` helpers.

## 2026-10-21 – Main content restyled as sci-fi glass

The page area beside the sidebar and under the top bar was restyled from a design brief (frosted panes, thick glass KPI blocks, a chart standing on two glass planes, and Reports rows that lift off a glass sheet). The sidebar and top bar are unchanged: every new rule is scoped to `.content`, in its own section of `styles.css` ("Main content: sci-fi glass"). The brief preferred Tailwind; it wasn't added, because its base reset restyles every element, including the sidebar and top bar.

- **Panes:** cards use the brief's values, a 16px `backdrop-filter` blur over `rgba(15, 23, 42, 0.6)`, with a prismatic 1px chrome edge (faint pink, cyan and violet where light catches it) and a light line along each panel's top edge. Faint static light streaks and glows sit behind the content.
- **KPI tiles:** thick tinted glass blocks. Stacked box-shadows tinted with each tile's accent form the side faces, with a lit lower edge, a deep drop shadow and the accent light spilling underneath. The category icon is a glowing glass gem.
- **Overview chart** (`dashboard/pages/overview.py`): a glass back wall (`WALL_HEIGHT`) stands on the floor's far edge, and `_plane_grid` draws one grid across both planes, replacing Plotly's own gridlines. Each pillar has a lit cap (`_boxes(..., height=)`) and a glowing peak. The hover label is a translucent card with a cyan edge that fades in (CSS, opacity only, because Plotly positions it with an SVG transform). The peak glow carries the same hover text as the small hover targets, so whichever the 3D picker hits, the numbers show.
- **Reports:** the tilted plate is a layered glass sheet. Rows rest flat without zebra striping. The row under the pointer lifts 3px with its own blur, a glowing edge, a wider shadow and brighter text. It only moves vertically, so the table never gains a sideways scrollbar.

Checked in headless Chrome at 1600px: idle frames stay at 4.2–4.3 ms on every page even with the blur back on the cards (the cheaper light layer from the speed pass absorbs it), the sidebar and top bar compute to the same styles, no console errors, and 45 tests pass. Hovering 3D pillars can't be driven from headless Chrome (synthetic mouse events don't reach Plotly's 3D picking even on a bare test plot), so the pillar hover card was not checked automatically.

## 2026-10-21 – Overview chart is a static image

Per the project owner, the 3D Plotly chart looked dated and sat too far from the viewer, and it didn't need to be interactive. It is now a picture drawn from the data: `_years_svg` in `dashboard/pages/overview.py` writes SVG markup, which is served as an `html.Img` data URI (`src` and `alt` outputs), memoised per data with `lru_cache`, and still follows the sidebar filters.

- **What it shows:** glass pillars, one slot per year in range. Each pillar has a lit top and a side face receding by `DEPTH`, a light streak inside, and a soft reflection under the floor slab. They stand against a back wall with value gridlines. Brightness is still report editions (same scale, with a legend), and 1987 is still left out (`HIDDEN_YEARS`, now stated in the alt text).
- **Labels:** with no hover, the tallest year gets a callout. The next five tallest and the latest year print their value; every year is labelled on the axis, and decades are brighter.
- **Width:** the picture fills the panel's width. Below 860px it scrolls sideways inside the panel rather than shrinking its text.
- **Removed:** the WebGL scene (`Mesh3d`/`Scatter3d` layers, sparks, floor arc, back wall, plane grid), the "Hover a pillar" hint, and the hover-label CSS.

The text in the image uses the system font (Segoe UI on Windows), because an SVG loaded through `<img>` can't load the page's Inter webfont.

## 2026-10-21 – Crystal columns in true perspective

The project owner asked for the static chart to feel like real glass, closer to the concept image, with the axes lying flat on the glass and the columns rising out of it. Drawing moved to a new module, `dashboard/crystal_chart.py`; `overview._years_svg` now only prepares the data, tints and legend.

- **Scene:** a small pinhole camera (`_Camera`: yaw 23°, pitch 29°) projects a glass floor (x = year, y = depth) and a glass back wall, scaled to fill the picture. The year axis is printed flat on the floor in front of the columns. The value gridlines and their labels lie on the wall. Text is laid on its plane with the plane's local transform at each label.
- **Glass:** faces are drawn back to front, and each column's hidden faces are drawn faintly first, so the columns are see-through. Faces use a fresnel gradient (bright edges, clear middle) with a sheen down the front. The near vertical edge is a bright specular line. Each column has a refraction streak and a lit top, light pools in its tint on the floor below it, and a short reflection sits inside the floor (clipped to it). The floor slab has thickness, a bright bevel and a faint prismatic fringe. The busiest year has an inner core, a bloom, a glint and a callout card.
- **Labels:** value labels go on the latest year and the next tallest columns, skipping any within `LABEL_GAP` years of one already labelled, so they never collide.
- **Brightness scale:** now ice blue (`#2d58a6` → `#6fb4ff` → `#dff4ff`). It is still one hue with lightness rising for more report editions, and the legend reads "Brighter glass: printed in more report editions".

The value scale stays on the wall rather than on the floor's depth, as in the concept image, because only the wall measures column height.

## 2026-10-21 – Chart floats with no value axis

Per the project owner, the upright value axis broke the flat-glass look, its gridlines spoiled the effect, and the panel's outline boxed the chart in.

- **Back wall removed** (`crystal_chart.py`), with its value gridlines and labels. A scale can't lie flat on the floor and still measure height, so there is no value axis. The values are printed on the columns instead: the busiest gets a callout, and up to 8 others print their value (`LABELLED = 7` plus the latest year), at least `LABEL_GAP` years apart. The faint year lines on the floor stay, since they lie flat with the year axis.
- **No light beams inside the image:** their blur was cut off at the image's edges, which outlined a box.
- **No pane:** `.content .card.chart-stage` drops its background, blur, shadow, lift and chrome edge (`::before`/`::after`). Only the panel's title and subtitle stay above the floating floor.

Frame timings taken during this change were unreliable. The machine was busy (about 31% CPU, mostly Firefox), and Table Explorer, which this change doesn't touch, measured 11 ms per idle frame against 4.2 ms earlier. Re-measure on a quiet machine before judging this change's cost.

## 2026-10-22 – Command hub replaces the table dropdowns

The long table pickers were replaced by a HUD-style picker overlay (a command palette), opened from a trigger button or with Ctrl/Cmd+K.

- **Where:** Table Explorer (Report + Table merged into one hub: reports on the left, that report's tables as cards on the right), Compare Across Years (Table), and Future Insights (both Table pickers). Short parameter dropdowns (Column, Rows, Formula, Category, the sidebar's Report editions filter) are unchanged: they hold a handful of options, and Rows is multi-select.
- **Reusable component:** `dashboard/command_hub.py` gives `command_hub(hub_id, label, ...)` (the trigger plus three stores: `<hub_id>` committed value kept for the browser session, `<hub_id>-catalog` contents, `<hub_id>-browse` category being browsed), `catalog()/category()/item()` to build contents, and `register(app, hub_id)` (a clientside callback that keeps the trigger label in step). Page callbacks read `Input(hub_id, "data")` where they read a dropdown's `value`.
- **Overlay:** `assets/command_hub.js` builds one overlay on `<body>`, outside Dash's React tree, shared by every hub. Confirming writes the store with `dash_clientside.set_props`. While it's open, the app behind it is blurred, dimmed and `inert`, and `fx.js` holds the light layer still, because the full-screen blur would otherwise re-run on every frame. Styling is in `assets/command_hub.css`.
- **Lazy vs. full catalogs:** Table Explorer loads one report's tables at a time (all 4,650 tables would be about 480 KB of JSON). Picking another report writes `tables-table-browse` and the server answers with that report's cards. Compare and Insights send every table (under 400) grouped by topic (`table_guide.topic`, from the newest edition's table number), so search covers all of them, and starting a search jumps to "All".
- **Keys:** arrows move between search, categories and cards (Left off the first column goes to the categories; Up off the top row goes to search); Enter confirms; Space selects; Esc closes; Tab stays inside the dialog; typing anywhere goes to search. Ctrl+K reopens the hub used last on the page. Sound effects (tiny Web Audio blips) are off by default; the SFX toggle is remembered in localStorage.
- **Data:** `get_comparable_tables` and `get_forecastable_tables` also return the newest edition's `table_number` (and `last_year` for forecastable); `get_report_tables` returns `units` and `method` for card badges; new `get_report_table_counts`.
- **Checked:** in headless Chrome at 1600px and 420px: Ctrl+K, search with highlighting, arrow navigation, lazy report switching, confirm by Enter, double-click and the button, Esc, the value persisting across a reload, and Section B's hub on Insights. No console errors. Tests: `tests/test_command_hub.py` adds 4, for 49 in total.

## 2026-10-22 – Column, Rows and Formula pickers moved to the command hub

The rest of the table-setup dropdowns now use the same hub overlay: Column and Rows on Compare Across Years, Column, Rows and Formula in Future Insights' Section A, and Column and Formula in Section B.

- **Multi-select hubs** (`catalog(..., multi=True)`), used for Rows: clicking a card, Space or Enter toggles it, arrows only move the focus, and Ctrl/Cmd+Enter or "Confirm selection" commits the list. The footer shows "N selected" with "Select shown" (adds every card the current search/group shows) and "Clear" (removes the shown cards, or everything when nothing is filtered). Picked rows keep the order they were picked in, as the dropdown did. Cards already on the chart carry a "Shown" tag; every card has a check ring.
- **Rows** are grouped by row group in the side rail (`command_hub.grouped`; rows with no group fall under "Other rows", which the trigger's "N selected · group" summary leaves out), and each card shows how many years of data the row has.
- **Column** and **Formula** hubs have fewer than two categories, so the side rail is hidden and the cards fill the panel. Column cards show how many values each column holds. Formula cards show each formula's description, and Auto is tagged "Default". The formula catalog is fixed, so it is passed into the layout (`command_hub(..., value=fc.AUTO, contents=FORMULAS)`).
- **Persistence:** Column, Rows and Formula use `persist=False` (memory stores). Their dropdowns weren't persisted either, and Column and Rows are reset whenever the table changes.
- `item()` gained `description` (shown under the title, searchable, and used as the trigger's second line when an item has no category or table number). `get_compare_options` also returns `row_years` and `measure_counts`.
- **Unchanged:** "History from" and Section B's "Category" (still dropdowns), the Years-ahead sliders, the Editions checkbox and the sidebar filters.
- **Checked:** in headless Chrome at 1600px and 420px: rows toggled by keyboard and committed with Ctrl+Enter redraw the chart, the formula hubs change the forecast and tracker formulas, the flat Column and Formula hubs hide the rail, and there are no console errors. Two catalog tests were added, for 51 in total.

## 2026-10-22 – Welcome page: cinematic glass map

A new landing page at `/` shows a full-screen 3D glass map of the United States. Clicking, scrolling, swiping up or pressing Enter/Space/↓ plays an entrance into the dashboard. The Overview moved to `/overview`, otherwise unchanged. Per the project owner, the map is decorative: nothing on it comes from the survey data.

- **Map art** (`scripts/build_welcome_map.py`, run once; outputs committed in `dashboard/assets/welcome/`): US state shapes from us-atlas 3.0.1 (Census 1:10m), elevation from NOAA ETOPO1 through CoastWatch ERDDAP, and lakes and rivers from Natural Earth 1:50m, all public domain. It writes `relief.png` (2200×1364, about 2 MB): hill-shaded terrain at 14× vertical exaggeration, coloured from deep-blue lowland glass to frosted high ground, with specular highlights on lit slopes, darker water panes for lakes, and rivers as thin light lines, transparent outside the land. It also writes `slab.svg` (the land shape), `rim.svg` (the glowing coastline and outer border) and `borders.svg` (state lines). Downloads are cached in `data/welcome_cache/` (gitignored).
- **Projection** (`dashboard/welcome_map.py`): an Albers equal-area conic (USGS parameters) fitted to a 1000×620 canvas, with Alaska (about a third scale) and Hawaii as lower-left insets. The same module places the 48 city lights and the decorative arcs, so they line up with the terrain.
- **3D** (`assets/welcome.css`, CSS 3D only, no WebGL): camera → rig (arrival and dive) → float (slow idle sway) → plane (54° tilt, plus a few degrees of pointer parallax). Fourteen copies of the land shape 1.25px apart make the glass edge, with the relief, etched state lines, a sweeping sheen masked to the land, animated light arcs and the rim on top. City lights have beams that stand straight up off the glass, and the 12 biggest carry labels turned to face the viewer. No preserve-3d element animates `opacity`, because Chrome flattens 3D children while it does; fades run on the camera instead.
- **Entrance** (`assets/welcome.js`): the hero text lifts away, the camera dives into the map (blurring and brightening), and two frosted glass doors close with a glowing seam and an "Opening dashboard" readout. The hidden Overview link is then clicked, and the doors open once the Overview's header has drawn (or after 2.5 s at most). The doors are built on `<body>`, outside Dash's React tree, so they survive the page change. With reduced motion, the camera moves are skipped and the doors are quick.
- **While the Welcome page is open:** the body doesn't scroll, the sidebar and top bar are hidden and `inert`, and `fx.js` pauses the light layer.
- **Shell:** "Welcome" is the first nav item. `tests/test_smoke.py` gained `test_page_layouts_build`, which builds every page's layout; it would have caught a bad `dcc.Link` argument found during this change. 52 tests in total.
- **Checked:** in headless Chrome at 1600×1000, 1280×720 and 420×860: framing, upright beams and labels, the entrance landing on `/overview` with the doors removed and the shell restored, and no console errors. On short screens (720px tall), Alaska and Hawaii are partly cropped at the bottom.

## 2026-10-22 – Tidy-up after the audit

- **Pinned versions:** `plotly`, `duckdb`, `numpy` and `pandas` are pinned to the installed versions (7.1.0, 1.1.3, 2.5.4, 3.0.6). `pillow` (13.0.0, used by the Welcome map build) was added.
- **Dead code:** the `_unit()` wrappers in `compare.py` and `insights.py` were removed in favour of `common_unit()`. Compare's `_figure` now works out the unit once instead of three times. The unused `hand-nudge` keyframes were removed from `styles.css`.
- **Output tests:** `tests/test_smoke.py` gained `CallbackOutputTest`, which fires callbacks through Dash's HTTP endpoint and checks what they return against the mock data:
  - Overview KPIs and the Reports table follow the filters.
  - Compare plots the newest edition per year.
  - Forecasts start after the latest year, use the chosen formula, and keep each value inside its likely range.
  - Table Explorer shows the picked table as printed.
  - Browsing another report in the table hub refills the catalog without changing the selected table.

  57 tests in total.

## 2026-10-22 – Topics: a streamlined view over curated indicators

Per the project owner, every table stays as it is for analysts, and a simpler view sits beside it. The sidebar now has two groups: **Explore** (Welcome, Topics) and **Analyst workspace** (Overview, Table Explorer, Compare, Future Insights, Data Quality, all unchanged). No data was added, changed or deleted.

- **Curated indicators** (`models/indicators.py`): 15 plain-English measures in 7 topics (Mail volume, Correspondence, Bills & payments, Advertising, Periodicals, Packages, Households & technology).
  - Each `Line` lists every table title, column name and row name it was printed under. New `AnalyticsRepository.get_stitched_series` takes, for each year, the newest report's value across all of those aliases; within a report, the earlier alias wins.
  - Aliases cover renamings (Standard Mail → Marketing Mail in 2017, FY2025's retitled E.1, five labels for packages), prefixed and suffixed row variants ("Method › Mail", "None N/A N/A N/A N/A"), and renamed package-content categories.
  - One line is derived: online shopping is 100% minus the printed share of households that made no online purchases.
- **Checked against the data, and what was left out:** every line was printed year by year and checked by hand. Five problems were found and handled:
  - FY2024+ prints E.2 per household instead of in billions, so that title variant is excluded.
  - FY2023's advertising-treatment table doesn't match the rest of its series, so it is excluded.
  - Ground package products were redefined repeatedly, so "all packages" is shown instead.
  - Online shopping after FY2018 doesn't read back consistently, so the series stops at 2018.
  - Periodical Type (6.1) switches between per-week and per-year units, so it isn't used.

  Each caveat is shown on its indicator's page.
- **Topics page** (`/topics`): one scrolling page, a section per topic, and a glass card per indicator. Each card shows a server-drawn SVG sparkline (`dashboard/sparkline.py`, up to 3 lines), the latest value of the first line, its change since the first year shown (points for shares, percent otherwise), a colour key, and a link to the indicator's page. The page follows the sidebar filters and is warmed at startup.
- **Indicator page** (`/topics/<indicator_id>`, `dashboard/pages/topic_detail.py`, a Dash `path_template` page left out of the sidebar): a multi-select command hub for the lines shown, a "Show the next 5 years" forecast toggle (the Future Insights formulas, automatic choice, 80% likely range; `insights.forecast_figure` is now public and reused), the caveats, a year-by-line table, and a "Where this comes from" list of the source tables and reports with a link to Compare.
- **Shell:** pages may declare `SECTION`, `NAV = False`, `PATH_TEMPLATE` and `PARENT`. `pages.page_for()` resolves a URL to its page, for the top-bar title and so Topics stays highlighted on an indicator page. The factory passes `path_template` to Dash.
- **Tests:** new `tests/test_indicators.py`:
  - definitions: unique ids, every topic used, aliases, the derived complement line, and routing;
  - live-data guards, which run when `data/analytics.duckdb` exists: every indicator's first line has 12 or more years, one value per year, shares within 0–100, and no year-to-year jump of 10× or more.

  The smoke test now drives Dash's page router with a real indicator URL. 63 tests in total.
- **Checked:** in headless Chrome at 1600px: 15 cards in 7 sections with none empty, card → indicator page with Topics highlighted, the forecast toggle (7 → 21 traces), picking lines through the hub redraws the chart, an unknown id shows a message, and no console errors.

## 2026-10-22 – Chart-type switch

Every time-series chart can now be redrawn as a line, bar, dot, area or step chart: each indicator page under Topics, Compare Across Years, and the Future Insights projection.

- **`theme.restyle(fig, kind)`** converts a finished line chart and leaves the original untouched:
  - Bars group by year, and a line's forecast bars share its history bars' slot (`offsetgroup`); without that, every year reserved a second, empty slot per line. Forecasts are lighter and hatched, the joining point isn't repeated, and the likely-range bands are dropped.
  - Areas fill each line to zero. Dots are markers only. Step uses `shape="hv"`.
  - Bars and areas refit the value axis from zero. Annotations, the forecast shading and the axis titles stay.
  - `theme.CHART_TYPES` lists the choices.
- **`components.chart_type_picker(id)`**: a segmented glass control (`.chart-types`) remembered for the browser session. `components.panel` gained `actions`, which sit at the right of a panel's title.
- **Not switchable:** the Future Insights category tracker (already a ranked bar chart, where the other types don't apply) and the Overview's static glass chart.
- **Tests:** new `tests/test_chart_types.py` (5 tests: bars drop the band and don't repeat the joining year and start from zero, the other types keep every trace, the original figure isn't changed, every listed type renders). The smoke test feeds the three new inputs. 68 tests in total.
- **Checked:** in headless Chrome: the switch on all three charts, bars with forecasts, and no console errors.

## 2026-10-22 – Forecast working on every chart

Per the project owner, every chart and computed table now shows how its numbers were produced, including the equations and numbers behind each forecast.

- **The model shows its working** (`models/forecast.py`): each formula returns a `Fit`, still callable as a predictor, carrying `equation` (the formula with its fitted numbers, e.g. `value = 16.2 + 1.5 × (year − 2022)`) and `params` (name, value, meaning).
  - Linear and compound are written around the last reported year. Compound shows its yearly growth in percent. Damped shows level, trend, φ, α and β.
  - `ForecastResult` gained `equation`, `params`, `step_error`, `bounds` and `auto`. `num()` formats numbers for equations.
- **`dashboard/forecast_explain.py`**: one collapsible section per line showing:
  - the formula used, and whether Auto picked it;
  - the equation and what each number means;
  - every reported value it was fitted to;
  - a back-test table of all five formulas, sorted by average miss, with the chosen one ticked;
  - the likely-range formula `forecast ± 1.2816 × step error × √(years ahead)` with its actual step error and worked examples for the first and last forecast year;
  - the forecast values, and the 0–100% / never-negative rule.

  A short method note and a collapsible guide to the five formulas sit on top.
- **Where it shows:**
  - Topics indicator pages: a new full-width "How the forecast is calculated" box. With the forecast off, it explains that the values are as printed.
  - Future Insights Section A: a new box under the forecast tables.
  - Future Insights Section B: "How the projected change is calculated", which shows each row's change worked out with its numbers (e.g. `(40 − 50) ÷ 50 × 100 = -20.0%`, or points for shares) before its forecast's working, in the table's order. `_tracker_rows` can now collect each row's result, and rows carry a hidden `_points` flag.
- **Charts without forecasts:**
  - Compare: "How these numbers are put together" gives the number of plotted values, the reports used, how many older printings of the same years were passed over (by comparing against every edition), and that nothing is rescaled or forecast.
  - Overview: "How these numbers are counted" defines each KPI, the chart and the Reports table columns, and explains why the top bar's all-cells total is higher than Values.
  - Table Explorer is unchanged: its values are exactly as printed.
- **Tests:** new `tests/test_forecast_explain.py` (7 tests):
  - the printed linear and compound equations reproduce the forecast values;
  - every formula records an equation, float parameters and a step error;
  - the band width matches its stated formula;
  - the auto flag, `num()` formatting, the panel naming every line, and the change working.

  75 tests in total.
- **Checked:** in headless Chrome: 7 sections on "How bills get paid", 3 + 8 on Future Insights, Compare's and Overview's boxes, and no console errors. The likely-range examples were checked by hand against the forecast values.

## 2026-10-22 – PDF reports and interchangeable AI write-ups

- **PDFs** (option 2: a server-built report printed by headless Chrome):
  - `dashboard/report_pdf.py` lays out a print-styled HTML report: a branded cover with the filters used, contents, an optional executive summary, and one section per indicator (AI write-up, chart, caveats, data table with a header row repeated on each page, sources). Appendices cover the forecast working (the same `forecast_explain` components, rendered static by `render()`) and how the numbers are put together.
  - Charts are the on-screen figures, in the chosen chart type, restyled for white paper (`_print_figure`) and drawn by plotly's offline `plotly.min.js`. Page numbers come from CSS page-margin boxes.
  - `utils/chrome_pdf.py` prints with the browser's `--print-to-pdf` (Chrome, Edge or Chromium found automatically, or `CHROME_PATH`), so there are no new Python dependencies. A 3-indicator report prints in about 1 second.
- **Shared view:** `dashboard/indicator_view.py` holds the indicator calculation (`compute`, `figure`, `table`, `sources`) used by the topic page, the PDFs and the AI, so they always agree. `forecast_figure` moved to `dashboard/charts.py` to avoid a page-to-page import cycle (Future Insights re-exports it).
- **Topic pages:** "Export this page as PDF", and an "AI write-up" panel. The panel shows the provider's status, a "Draft with AI" button, an editable text box, and a live check listing any numbers that don't match the data. The text, edited or not, goes into the export.
- **Reports page** (`/reports`, Explore): a multi-select hub of indicators by topic, a title, include options (forecasts, working appendix, data tables, AI write-ups with an executive summary), a chart type, and Build PDF. It reports pages, build time and flagged numbers. Waitress `channel_timeout` was raised to 900 s for long AI builds.
- **AI providers** (`ai/providers.py`), chosen by `AI_PROVIDER` / `AI_MODEL` / `AI_BASE_URL` / `AI_API_KEY` / `AI_TIMEOUT`, read from the environment or a `.env` file (now loaded in `dashboard/config.py`; see `.env.example`):
  - `ollama` (default; JSON-schema `format`, `num_ctx` 8192; with no `AI_MODEL` it uses an installed model, Llama first);
  - `openai` (any OpenAI-compatible server, retrying without JSON mode if refused);
  - `anthropic` (Claude via `anthropic` 2.1.0, `output_config` JSON schema, server-side `fallbacks="default"`, refusal handling; default `claude-opus-5-5`);
  - `none`.

  Ollama and OpenAI-compatible servers use the standard library only.
- **Grounded drafting and checking** (`ai/writer.py`): the model gets a facts sheet (every value, the forecasts with equations and likely ranges, the caveats) and returns a headline, summary, key points and caveat, which become editable text. `check()` sorts every number in the text into verified or unverified:
  - years count only as years; counts count only when not written as a value;
  - fitted equation numbers are valid anywhere;
  - in a sentence naming years, a value must belong to those years (or be a difference, percent change or ratio between them on one line);
  - in a sentence naming no year, only headline numbers count;
  - both ends of a range ("2-4%") are checked.

  Earlier, looser versions passed a made-up 42%, a "2-4%" range and a real value quoted against the wrong year; each is now a test.
- **Real-model trials** with the local `llama3` 8B (Ollama in WSL, 100% GPU): about 10–13 s per section after a roughly 28 s first load. Three sections plus an executive summary had no false flags. A 13-indicator report with write-ups built in 3 minutes (67 pages). Known limit: the check verifies numbers, not interpretation (one draft called a doubling "steady at around 8-19%"), which is why write-ups are marked AI-drafted and editable.
- **Tests:**
  - `tests/test_ai.py`: fake Ollama and OpenAI-compatible HTTP servers, a stand-in Claude client, and the writer and checker cases.
  - `tests/test_reports.py`: report structure and highlighting, `render()`, print restyling, and a real Chrome print when a browser is present.

  94 tests in total.
- **Incident during testing:** a Windows process on port 11434 was terminated on the assumption it was a test server; it was WSL's localhost relay (`wslrelay.exe`). Ollama inside WSL kept running, but Windows can't reach WSL services on localhost until WSL restarts (`wsl --shutdown`). Testing continued through a temporary relay, since stopped.

## 2026-10-22 – start.bat starts the local AI model

- `scripts/app-control.ps1 start` now runs `Start-LocalLlm` first, unless `-NoLlm` (`start.bat nollm`) is given or `.env` / the environment sets `AI_PROVIDER` to something other than `ollama`. It makes sure Ollama answers at `AI_BASE_URL`:
  - if Ollama already answers, it lists the models;
  - otherwise it starts Ollama for Windows (`ollama serve`, hidden) if installed;
  - otherwise, if Ollama is in WSL, it boots WSL with a hidden idle `wsl.exe -e sh -c "exec sleep infinity"` so the Ollama systemd service starts, then waits up to 40 s.

  The keeper is launched through WMI like the dashboard: a `Start-Process` keeper died with the shell that launched it, which was caught in testing. Its PID and start time go in `ollama-wsl.pid` (gitignored). `stop` releases it via `Stop-LocalLlm`; Ollama's own service settings are untouched. The step never blocks the dashboard and prints why if Ollama can't be reached (including the WSL-relay hint). `app-control.ps1 llm` runs only this step.
- `start.bat` accepts `mock` and `nollm` in any order, and `restart.bat` passes all its arguments through.
- **Docs:** the README gained "Local AI model (Ollama)": install on Windows or WSL, model download, what `start.bat` does, how the WSL service behaves (starts with WSL; idle about 100 MB of RAM and no GPU; the model loads on first use and unloads after 5 idle minutes), the systemctl commands to change that, and the relay fix. `requirements.txt` lists the non-pip prerequisites (a Chrome-family browser, and optionally Ollama).
- **Checked:**
  - `AI_PROVIDER=none` skips the step.
  - With the WSL relay down, the step boots the keeper, waits, and prints the `wsl --shutdown` hint.
  - The keeper survives the script exiting.
  - `stop` (run from a copy in a scratch folder on an unused port, so the running dashboard couldn't be touched) releases it.

## 2026-10-27 – Accounts, sign-in and roles

- **Accounts** (`auth/users.py`): a SQLite store (`data/users.db`, `USERS_DB_PATH`), kept apart from DuckDB because the analytics file is read-only while the app runs. Each call opens its own connection, so it is safe across waitress threads. Passwords are Werkzeug (scrypt) hashes. Three roles, lowest to highest: `viewer`, `analyst`, `admin`; a role can do everything below it. Rules: usernames are 3–32 of letters, digits, `.`, `-`, `_` (case-insensitive and unique); passwords need at least 8 characters; the last active admin can't be demoted, disabled or deleted. Each account has a session key that changes on a password reset or disable, which ends all its sessions. `python -m auth.users` lists, creates, resets, re-roles, enables, disables and deletes accounts.
- **Sign-in** (`dashboard/auth.py`): Flask routes outside Dash. `/login` is a plain HTML form (CSRF token, `next` limited to same-site paths); `/setup` creates the first admin while there are no accounts, from this machine only; `/logout`. A `before_request` hook loads the user from the signed session cookie (HttpOnly, SameSite=Lax, `SESSION_HOURS` long, `Secure` with `SESSION_COOKIE_SECURE`). Signed-out page requests redirect to `/login`; Dash's own requests answer 401, and `assets/auth.js` turns that into a trip to the login page. `/healthz` and `/assets/` stay public. Five failed passwords for one username from one address lock it for five minutes. The cookie key is `SECRET_KEY`, or one generated into `data/.secret_key`.
- **Roles on the server:** each page module may set `ROLE` (default `analyst`). The factory wraps the page layout (anything less shows "No access") and passes `RoleGatedApp` to `register_callbacks`, so every server callback the page registers refuses with no update (204) for lower roles. The Explore pages are `viewer`. Within Reports, AI write-ups need `analyst` (the option is disabled for viewers and the build callback checks again). "Refresh data" is admin-only. Welcome sends viewers to Topics, since they can't open the Overview.
- **UI:** the sidebar lists only pages the account can open and hides empty sections. An account menu at the top right (initial, name, role) has My account and Sign out. New pages: **Users** (`/users`, admin, new "Administration" sidebar group) with role cards, the accounts table, Add an account, and Change an account (role and status, password reset, delete with confirmation; admins can't change or delete themselves there). **My account** (`/account`, every role, not in the sidebar) with profile and password change; the current browser stays signed in after its own change. Styles in `assets/auth.css`; the login page loads `styles.css` and `auth.css`, so it shares the theme.
- **Tests:** `tests/support.py` gives every test app a throwaway users database and signed-in clients. `tests/test_smoke.py` now signs in as an admin and covers `/users` and `/account`. `tests/test_auth.py` (17 tests) covers the store's rules, the login, logout, CSRF, `next`, lockout and setup flows, password resets ending sessions, and roles enforced on the sidebar, pages, callbacks and AI write-ups. 111 tests in total, all passing.
- **Checked by hand:** a mock-data server on a spare port with a throwaway users database. Screenshots of the login page, the Users page and account menu as an admin, and Topics and "No access" on `/overview` as a viewer, taken with headless Chrome after signing in through the real form. That caught an empty "Updated" chip for non-admins, now hidden.

## 2026-10-27 – Data changes: requests, review, versions, Add data and the Graph builder

- **Roles become permissions** (`auth/users.py`): five roles (viewer, analyst, reviewer, admin, root) grant permissions (`explore`, `workspace`, `ai`, `contribute`, `review`, `manage_users`, `manage_admins`, `rollback`). Admin is IT (accounts; views everything; can't propose or approve data). Root does everything and is the only role that can make, change or remove admin and root accounts (`assignable_roles`). The last active root is protected (it was the last admin). Pages declare `PERMISSION` (was `ROLE`); `PermissionGatedApp` gates their callbacks; `/setup` now creates root. The Users page offers only assignable roles and refuses admins touching admin/root accounts.
- **Version history** (`utils/versions.py`): the dashboard never writes the database it serves. Publishing copies the live file, applies the change to the copy (`migrate`, then the change, then `CHECKPOINT`), renames it to the next `vNNNN.duckdb` and points `CURRENT` at it; a failure throws the copy away. Rollback repoints `CURRENT` (nothing deleted). `log.jsonl` records each publish and rollback; a create-exclusive lock file stops two processes publishing the same number. `DATA_VERSIONS_KEEP` prunes old versions (default 0, keep all), after the app has switched (Windows won't delete an open file). Checked on Windows that DuckDB allows copying a file opened read-only and `ADD COLUMN IF NOT EXISTS`.
  - `DuckDBManager.switch()` moves to another file; thread cursors from the old root are replaced by a generation counter, and the old root is closed on the next switch so running queries finish.
  - Version 1 is made on first start from `data/analytics.duckdb` (0.2 s on the real 17 MB file): new columns `change_id` (tables, values) and `source` (tables), new tables `hds_changes`, `hds_value_history`, `hds_indicators` (`models/schema.py`), and the 15 built-in graphs as JSON.
  - Mock mode now seeds a throwaway file (not `:memory:`) with its own version history and request store, so it runs the same code path. The mock seed inserts before migrating (its inserts are positional).
- **Change requests** (`models/changes.py`, `models/requests.py`, `models/publishing.py`): a request is a list of operations (`add_table`, `set_cell`, `put_indicator`, `remove_indicator`) stored as JSON in `data/workspace.db`. Statuses: draft, submitted, published, rejected; authors submit, withdraw and delete; reviewers who aren't the author approve or reject (a reason is required); root may approve its own. `DataService.approve` publishes and switches; `sync()` (before each request, every 2 s) picks up versions published or rolled back by another process. A stale correction or a table added meanwhile is a conflict, and the request stays waiting.
  - Checks: non-numbers, percentages outside 0–100, years already published (the newer edition will replace them), values more than 3× off the last published value, titles that don't continue any published table, and blocking ones (missing title or edition, table id taken, no numbers, broken graph, no data in any line).
- **Topics graphs as data** (`models/indicators.py`): `Indicator.to_dict/from_dict`; `catalog(repo)` and `find(repo, id)` read the published `hds_indicators` (the code definitions are the seed). Lines can name their own tables (`title_keys`), combine other lines (`op`: sum, difference, ratio, share over `of`) and be `hidden` inputs. A graph can show as a `table` (the Topics card draws a mini table). Topics, topic pages and Reports read the catalog; empty topics are skipped.
- **Reading tables** (`models/tabular.py`): CSV (sniffed delimiter, UTF-8 or cp1252), Excel (`openpyxl`, percent formats as "45%"), pasted text (tabs, CSV, or 2+ spaces). `detect` finds the title and units lines, trailing notes, up to three header rows (years count as headers; blank upper header cells continue left), one or two label columns, and group rows. Column headers ending in a year set `period_year`. Matching (`models/matching.py`) ranks published titles by title likeness and shared row names, suggests row renames (case and close spellings) and similar titles for stitching.
- **AI scan** (`ai/sheet_scan.py`): the configured model returns each table on a sheet as a grid under a strict JSON schema; values not found on the sheet (compared by number, so "1,277" matches "1277") are listed as ungrounded. It runs as a background job (`utils/jobs.py`, a thread pool; swap for a queue when hosted) polled every 1.5 s.
- **Pages** (new sidebar group "Data changes"):
  - **Requests** (`/requests`): waiting for review / mine / all, a detail view with each operation's preview (table grid, graph chart, cell old → new) and its checks, and the actions the viewer may take. `?id=` opens one.
  - **Add data** (`/add-data`): upload, paste, add a year (newest printing's rows and measures, empty), build a new table, correct cells; editable grid (rename, add or delete columns and rows); details; matches with "use this title" and "rename rows"; checks; commit box. Uploaded files are copied to `data/uploads/`.
  - **Graph builder** (`/builder`): start fresh or from a published graph; add lines from a table (with its other titles) or combine lines; live preview and checks; submit, or request removal.
  - **Data versions** (`/versions`): every version, who wrote and approved it, and root's rollback.
  - Shell: a "Data vN" chip, a banner within 30 s of a new version with Refresh now, and Refresh data for every role (it syncs and recomputes; the cache is cleared on each switch).
- **Retired the extractor**: `etl.load_hds` refuses once `data/versions/CURRENT` exists, unless `--force` (which only rewrites the base file).
- **Phase 0 inventory**: `scripts/table_inventory.py` writes `docs/table_inventory.md`, ranking 585 titles by years covered (243 cover 10+ years; 18 are used by Topics). Topics stays as it is for now, as asked.
- **Accounts**: `scripts/seed_accounts.py` added root, reviewer and reviewer2 (two reviewers can approve each other) and keeps existing passwords in `accounts.txt`.
- **Tests**: `tests/test_changes.py` (22) covers versions (publish, failure, rollback, pruning, another process), review rules, cell corrections and conflicts, checks, combined lines, reading CSV, Excel and pastes, DataTable round trips, matching, the AI scan with a fake provider, and the pages end to end (paste → submit → approve → published; builder → approve → on Topics as a table). `tests/test_auth.py` covers the permission matrix and root-only admin management. The smoke test accepts 204 (ran, nothing to update) and covers the new pages. 134 tests, all passing.
- **Checked by hand**: `scripts/serve_check.py` serves mock data with test accounts and two sample requests in a temp folder; `scripts/screenshots.py` signs in as each role and writes `screenshots/`. That caught every Add data source section showing at once (layout classes overrode the `hidden` attribute; a global `[hidden]` rule fixes it everywhere) and right-aligned text in the editable grid.

## 2026-10-27 – AI assistant page

- **Agent loop** (`ai/agent.py`): provider-agnostic, built on `complete_json`, so it runs on Ollama, OpenAI-compatible servers and Claude alike. Each step the model returns `{thought, tool, args_json, reply}` under a JSON schema whose `tool` enum is the tool names plus `reply`; arguments travel as a JSON string so strict schema modes accept them. The prompt carries earlier turns (newest 9,000 characters), the current request, this request's steps and results (each cut to 3,500 characters), and the request again at the end. At most 8 tool steps, then the schema allows only `reply`. A repeated identical call returns the earlier result; two repeats force a reply. Tool errors go back to the model as text so it can correct itself. A `Run` executes on the job pool and records events for live display.
- **Tools** (`dashboard/assistant.py`), run as the signed-in user: `list_files`, `read_file`, `chart_file`, `suggest_matches` (attached files, via `models/tabular.py` and `models/matching.py`); `search_tables`, `table_details`, `get_values`, `chart_data`, `list_graphs` (published data); `draft_graph`, `draft_table` (save **draft** requests only, refused without `contribute`). Files live in `uploads/assistant/<user id>/<chat id>/`; chat ids must be 32 hex characters, and names are reduced to a safe basename resolved inside that folder. Charts use the dashboard palette; charts from published data take the table's own units as the axis title.
- **Page** (`/assistant`, new "AI" sidebar group, `ai` permission): chat log with user bubbles, the assistant's steps as terminal-style lines, inline charts and draft links, Markdown replies; a composer with attachments (📎), Enter to send (`assets/assistant.js`), suggestion buttons and New chat. The conversation lives in session storage; polling every second shows steps as they happen; runs are tied to their owner.
- **Real-model trial** (`scripts/assistant_trial.py`) with the local Llama 3 8B: the first version worked but the model passed table titles where keys were needed, miscased row names, invented a measure, filled optional arguments with placeholders, looped on a refused duplicate, and kept going after delivering. Fixes: tools resolve a title or key, match rows case-insensitively (and without their group), use the only measure when there's one, ignore unknown sheet names; duplicates return the earlier result; the prompt restates the request and says to do only what was asked; chart and draft results say the result is on screen and to reply if done. After that both trial tasks finished cleanly (2 and 4 steps, 22 s and 37 s).
- **Checked in the browser**: `scripts/serve_check.py --ai` keeps the configured model; `scripts/screenshots.py` now also sends a task on the assistant page and waits for it. That caught class names already used by the topic pages' AI panel (`ai-text`, `ai-dot`, `ai-note`; renamed `chat-*`) and the Send button stretching (a later stylesheet's `.btn-primary` won).
- **Tests**: `tests/test_assistant.py` (9): file → chart → match → draft with renamed rows; search → details → values → chart; forgiving lookups; draft permissions (IT refused); errors and path traversal fed back to the model; the step limit forcing a reply; chat id validation; the page end to end (attach, send, poll until done, render, another user can't read the run); viewers refused. 143 tests in total, all passing.

## 2026-10-27 – Post office lobby redesign

- **Direction** (from two reference images): a historic federal post office lobby turned archive. White Carrara marble walls and panel slabs; the sidebar as a cast-bronze plaque with brass screws and gold-engraved navigation (the open page is a polished brass plate); postal navy enamel for headings and primary buttons; letterbox red only for the live-data stamp and destructive actions; glass display cases (green-edged, a band of reflected light) for the KPI numbers and the Reports table. Type: Cinzel for titles, plaques and the big numbers; Libre Franklin for everything read. The sci-fi theme is gone: the particle canvas (`assets/fx.js`, deleted), chrome edges, glows, 3D tilts and staggered entrances. One page fade remains.
- **Materials** (`scripts/build_textures.py` → `assets/textures/`): tileable white marble, Nero Marquina, bronze and granite, made with frequency-domain (periodic) noise and whole-period sine veins. The first marble had crinkly veins; a smoother warp fixed it.
- **Charts**: a light Plotly template (`challengex_marble`) and a postal palette validated with the dataviz validator on the marble surface: all eight slots pass the adjacent-pair gates (CVD ΔE ≥ 9.9, normal-vision ≥ 16.1, every slot ≥ 3:1; brass darkened from #c98a00 to #b07800 to clear contrast), and the first three pass all-pairs. The Overview's 3D chart became stone columns on a polished marble floor (shade = editions, travertine to dark granite; bronze callout plaque); sparklines lost their glow; the PDF cover went navy and brass.
- **Pieces**: page titles in framed marble placards; tables as ledgers (sentence-case headers over a bronze double rule); the data badge as a perforated postage stamp; the search overlay as a card catalogue (bronze header, index cards with the red rule); the login as a bronze plaque; the assistant's steps as telegraph tape; the welcome page as the lobby, with the map in a glass display table (relief toned to bronze, brass state lines and city rivets) and bronze doors with push bars for the entrance.
- **Logo**: `assets/brand/emblem.svg`, an original seal (post horn under thirteen stars, gold on navy). `components.brand_logo()` shows the official USPS logo instead if `assets/brand/usps-logo.svg|png|webp` exists. The real logo isn't drawn from memory.
- **Copy**: dropped ALL-CAPS eyebrow pills and "→" suffixes; "Enter the archive"; the Overview explains the stone shade.
- **Checked**: `scripts/serve_check.py --live` (real data, throwaway history) and `scripts/screenshots.py` (now also login, welcome, Overview, Topics, a topic, Table Explorer, Compare and Reports). Fixes from the screenshots: a too-bright dark-marble floor, the palest columns vanishing into the floor, the duplicated page name in the top bar (removed; the chips then needed pinning right), and leftover "brightness" wording. 143 tests pass.

## 2026-11-06 – Topics units corrected

- **Units:** `mail-received`, `periodicals-received` and `packages-received` were labelled "pieces per household per year" and described a typical household, but they read E.1 / Table 1.5, which print national totals in billions of pieces. They are now "Mail households receive", "Periodicals households receive" and "Packages households receive", in billions, with reworded questions and About text. Ids are unchanged. Some E.1 tables are headed "Millions of Pieces" although their figures are billions, so each graph has a note saying so.
- **Notes:** three graphs said "the study skipped" certain years, which the evidence didn't support (FY2021 has a PDF, and other series have those years). They now say the loaded reports don't print the table for those years.
- **Reports page:** added a missing space in the intro.
- **Docs:** `docs/DEMO_GUIDE.md` added: a presenter's guide to the demo, how each part works, and likely questions.
- **Tests:** `tests/test_indicators.py` checks packages in billions against "All packages" in millions. 239 tests pass.

## 2026-11-23 – Living docs, and the privacy and browser review

- **Docs:** three living documents from a full code review. `docs/SECURITY_MODEL.md`: every security step from start-up to response, the permission tables, data integrity, input and output handling, AI safeguards, secrets, the activity log, privacy and data leaving the server, a deployment checklist, known gaps, tests, and a change log to update with every security change. `docs/AI_ASSISTANT.md`: the three AI features, providers, the agent loop, all 30 tools and their gates, the safeguards, how to extend them, limitations and a roadmap. `docs/DEVELOPMENT.md`: architecture, layer rules, plug-and-play extension points, recipes, an impact map, testing, gotchas and checklists. `CLAUDE.md` points to them and says when to update each; `docs/SECURITY.md` is marked as the 2026-10-28 snapshot.
- **Review of cookies, page inspection, browser tools, privacy and data collection** found nine things, all fixed:
  - **Audit text copy:** it went to the console log (`app.err.log`, not `app.out.log` as documented), which `start.bat` overwrites on every start. `auth/audit.py:attach_text_log` now gives the `cx.audit` logger its own file (`AUDIT_TEXT_LOG`, default `logs/audit.log`): appended, rotated at midnight, kept `AUDIT_RETENTION_DAYS`; the CLI appends to it too. Tests write to a temp folder.
  - **AI chat left in the browser after sign-out:** `/logout` sends `Clear-Site-Data: "cache", "storage"`; the sign-in page clears session storage itself (`assets/signin.js`, which acts only on `<body data-clear-storage>` because Dash loads every asset script on every page), since browsers ignore the header over plain HTTP; `assets/auth.js` clears it on a 401.
  - **Privacy notice:** public `/privacy` (`dashboard/privacy.py`) built from the settings (retention periods, cookie lifetime, Google, where AI requests go without naming internal servers), linked from the sign-in page and the account menu; a monitoring notice on the sign-in page. `PRIVACY_CONTACT` and `SIGNIN_NOTICE` customise them.
  - **Server header:** waitress added `Server: waitress` back; `serve(..., ident="")`.
  - **Account deletion:** `models/retention.py:purge_account` deletes the account's My files (`LibraryStore.delete_owner`), AI attachments and Drive connection (revoked at Google), from the Users page and `python -m auth.users delete`.
  - **Retention:** `UPLOADS_RETENTION_DAYS` (default 365) prunes upload copies and AI chat folders at start-up (never My files); ended sessions are pruned at start-up too, not only when the Activity log is opened.
  - **Cookie:** ends with the browser by default (`SESSION_REMEMBER=true` keeps it for `SESSION_HOURS`); named `__Host-cx_session` over HTTPS.
  - **Fonts self-hosted:** `scripts/fetch_fonts.py` saved Cinzel and Libre Franklin (SIL OFL) to `dashboard/assets/fonts/`; Google is gone from the pages and the CSP.
  - **Callback map:** `/_dash-dependencies` leaves out callbacks of pages the account can't open (`PermissionGatedApp` records each callback's permission; `auth.hide_unreachable_callbacks` filters). The role tests now craft direct calls from root's full map, so they still prove the server refuses them.
- **Tests:** `tests/test_privacy.py` (18) covers all of the above, including a live waitress server with no `Server` header. 257 tests pass.
- **Checked in Chrome:** `scripts/csp_check.py` now also opens `/privacy` and an analyst's pages, checks the fonts loaded and that no request leaves the site, and checks that signing out (and the sign-in page on its own) empties session storage; all clean. It also saves `screenshots/login.png` and `privacy.png`. `scripts/browser_exposure_check.py` prints what a browser receives (the decoded cookie, headers, the callback map).

## 2026-11-23 – Sub-page tabs on every page

- **Why:** pages had long introductions that are only needed once and stacked every section into one long scroll (Future Insights was the example).
- **Pattern** (`components.subpages`, `assets/subpages.js`, `assets/subpages.css`): a one-line page header, then a sticky tab bar. The first tab is the working view; the numbers and working go on their own tabs; the introduction and static explanation move to **About**, always last. Every tab's content is in the layout from the start and only hidden, so component ids, callbacks and people's choices are unchanged; one clientside callback in the shell switches every page's tabs by pattern-matching id, keeps `?tab=<key>` in the address (refresh, back button and links land on the same tab), resizes charts in a newly shown panel, and arrow keys move between tabs. Tabs a role can't use aren't drawn. Server callbacks can switch tabs (`subpage_tab_id` + `bump_clicks`). Dependent tabs open with a "Showing ..." line (`context_line`, `showing`).
- **Pages:** Topics (All topics, one tab per topic, About; "All" shows every topic's panel through CSS, so no card is drawn twice), Topic page (Trend, Numbers, Forecast working, Write-up & PDF, About this graph), Reports, My files (Files, Google Drive, About; connecting Drive now lands on its tab), Overview, Table Explorer (the table's guide moved to an "About this table" tab: `tables-meta` split into `tables-meta` + `tables-guide`), Compare, Future Insights (Forecast, Forecast details, Category tracker with its working in a collapsed box, About; a tracker row now opens the Forecast tab), Data Quality, Requests (To review with a count, My requests with a count, All requests, About; the tabs set `req-view`, so the list logic is unchanged), Graph builder and Add data as numbered steps with Back/Next (Add data moves to step 2 once data loads, and its status line sits above the steps), Data versions (Roll back for root only), Users (Accounts, Add, Change, Locked with a red count, About roles), Activity log (Events, Signed in now, Log integrity & export, About), My account (Profile, Password). Welcome and the AI assistant keep a single view.
- **Wording:** "above/below" references now name the tab or step; the Overview's counting notes no longer mention the removed sidebar filters.
- **Tests:** `tests/test_subpages.py` (9): the component (unknown `?tab=` opens the first tab, `None` tabs skipped, steps marked done, `bump_clicks`), every page's tabs and deep links, role-dependent tabs (an analyst's `?tab=rollback` gets History and no rollback controls), the tabs' callbacks refused below the page's permission, context lines (horizon clamped). Two tests now read the new outputs (`topics-periodicals`, the Drive redirect to `/files?tab=drive`). 266 tests pass.
- **Checked in Chrome:** `scripts/subpages_check.py` clicks every tab of every page (as root, analyst, viewer and administrator): exactly its panel shows, the address keeps `?tab=`, charts fit, deep links work, no errors. `--flows` checks the interactions: the Requests tabs change the list, selecting a request opens it, a tracker row opens the Forecast tab, a pasted table fills the grid and opens step 2, step Next/Back. `scripts/csp_check.py` still clean. Dash logs "Circular Dependencies" on every page; that predates this work (same on commit 180697d) and is ignored by the check.

## 2026-11-23 – Sources and report PDFs

- **Ask:** see, for any table or graph, the report PDF and pages its numbers came from, and download the report PDFs (old ones and any new ones built in the dashboard) at any time, including from the Overview.
- **Finding the sources** (`models/sources.py`): `Source` = one printed table (report, number, title, PDF pages, the years it supplied, or the change request that added it). `series_sources` (Compare / Future Insights: the same values the chart uses, via `AnalyticsRepository.get_series_tables`), `category_sources` (Category tracker), `stitched_sources` (Topics graphs; `iv.compute` fills `view.sources`), `table_source` (one table). Repository: `get_report_documents`, `get_table_sources`, `get_series_tables`, `get_category_tables`, `get_tables_by_number`.
- **The PDFs** (`SourceLibrary`): reports are matched to files in `SOURCE_PDF_DIR` (default `pdf/`) by the file name recorded at extraction, and each file's SHA-256 is compared with the recorded one (cached per file). On the real data all 23 extracted reports match; the two PDFs never extracted (FY2000, FY2001) are listed as "not extracted". Page numbers are PDF file positions (extraction used `i + 1`), checked on 8 random tables across 6 real reports: 8/8 on the recorded page.
- **Routes** (`dashboard/sources_view.py`): `/source-pdf/<key>` opens a report (add `#page=N`) or downloads it (`?download=1`); needs a session and `explore`; logged once per file; private 1-hour caching. `/files/item/<id>/download` downloads one of the user's own My files (inline only for real PDFs).
- **On every page:** Topic pages (Numbers & sources tab: every printed table, newest first, long lists folded; a source line under the chart), Compare (every value links to its page; Sources panel; source line), Future Insights (Sources on Forecast details; source line; the tracker's sources box and line), Table Explorer ("Printed in" with Open at page / Download), Data Quality (each issue links to its page), Graph builder preview (sources box), generated PDF reports (each source with its report pages and file), the AI assistant (`table_details`, `table_cells`, `graph_values` report pages and link to them; `build_report` links a download).
- **Overview:** the Reports tab links each edition's PDF; a new **PDF library** tab lists every report PDF (status, open, download) and the user's own built reports. Topic-page exports now keep a copy in My files by default, so every built PDF can be downloaded again.
- **Mock mode** writes small stand-in PDFs (`utils/mock_data.write_mock_pdfs`) so the links work without the real reports.
- **Tests:** `tests/test_sources.py` (11): library statuses and key handling (no file outside the folder, only PDFs), source lookups and pages, the PDF route (inline/download, caching, logged once, refusals, signed-out redirect, traversal attempts get Dash's page shell), owner-only My files downloads, the Overview library (only your own reports), page links on Compare / Table Explorer / Data Quality / Topic pages, escaped sources in generated PDFs, and the chat's link rules. 277 tests pass.
- **Checked in Chrome:** `scripts/subpages_check.py --flows` gained "a table's source link opens its PDF" (200, application/pdf at `#page=12`); every tab of every page still works; `scripts/csp_check.py` clean on mock and live data; live screenshots of a Topic page's sources with the real reports.

## 2026-11-24 – Report Library, report import pipeline, PDF.js viewer, GraveYard

- **Decisions (from the owner):** publishing a PDF isn't reviewed (it changes no data) but carries ★ Unreviewed and alerts reviewers; two library categories, annual (root only) and user; only PDFs are published; files are kept until an administrator or root deletes them; deleted accounts' files go to a GraveYard account; editing documents will use **TipTap** (open source, in house), discussed next, with Microsoft 365 / Google editing possible later; no cloud provider for now.
- **Report Library** (`models/documents.py`, `dashboard/pages/report_library.py`, `/library`): tabs Annual reports, User reports, Awaiting review (reviewers, with a count), Removed (administrators and root), Publish, About. PDFs are validated (header + opens with pypdfium2), stored once under their SHA-256, and can't be edited in place. New permissions: `publish` (every role), `publish_annual` (root), `manage_library` (administrators, root). Reviewers' top-bar alert "★ N reports to review". My files: "Open in the viewer" and "Publish to the Report Library" for PDFs.
- **Import pipeline** (`models/report_import.py`): *Extract its tables* runs the original extraction code (etl.pdf_tables + etl.normalize, same continuation and duplicate handling, no staging files) on a library PDF in the background, stores the result once by SHA-256, and saves a **draft** `import_report` change request (the request carries only the fingerprint, so the Requests page stays fast). The reviewer sees every table with a link to its PDF page. At approval the extraction is re-verified and written like any change; imported tables keep their pages and their sources open the PDF there. Annual editions use their id (FY2026); user reports become `UR-<id>`. Checked on a generated mock report (2 tables, pages 2 and 3, units and years found) and through the UI as root.
- **Viewer** (`dashboard/pages/viewer.py`, `/viewer`): PDF.js 4.10.38 (Mozilla, Apache-2.0), fetched and pinned by SHA-256 by `scripts/fetch_pdfjs.py` into `dashboard/static/pdfjs/` (served at `/pdfjs/`, outside `assets/` so Dash doesn't load it everywhere), configured with PDF scripting off, no browser storage (in-memory stand-in), no default document, links in PDFs to a new tab. Every "Open" link (sources, Overview, Report Library, My files, the assistant) now opens it at the right page; spreadsheets open as a read-only preview. Only `/pdfjs/` may be framed, and only by the dashboard.
- **GraveYard:** deleting an account moves its My files and AI attachments into the GraveYard system account (disabled, reserved, never counted or changed), in a folder named after it; administrators and root review, open and delete them on Users → GraveYard. Drive connections are still revoked.
- **Retention:** `UPLOADS_RETENTION_DAYS` now defaults to 0 (keep). `MAX_REQUEST_MB` defaults to 48 so whole report PDFs fit (the largest so far is 23.5 MB).
- **Privacy notice** updated: published reports (visible to every account, with the author's username), the GraveYard, files kept until deleted, the viewer keeps nothing in the browser.
- **Tests:** `tests/test_report_library.py` (10) plus updated privacy, permission, sources and tab tests. 287 tests pass. **In Chrome:** every tab of every page, the flows (now including: the viewer opens a source report at page 12 of 24 and a library report, scripting off, nothing stored; a table's source links open the viewer and download the PDF), and the CSP check including `/library` and `/viewer`, all clean.

## 2026-11-24 – Report template and PDF check

- **Why:** so reports people publish extract cleanly and consistently, every table found with its page, before TipTap.
- **The format** (`models/report_template.RULES`), matching what `etl/pdf_tables.py` and `etl/normalize.py` read: a caption "Table <number> <title>" on the line above each table, unique numbers, units in brackets on the next line, borders on every cell, column headings in the first row (years as plain "2024"), row names in the first column, group rows with only a name, one plain number per cell, "Source:"/"Note:" under the table, one table per page, exported (not scanned) to PDF.
- **Templates** (`dashboard/static/templates/`, built by `scripts/build_report_template.py`): `HDS-report-template.docx` (Word, written as raw Office XML: title page, the rules, Summary/Findings/Notes sections, two example tables with a group row and notes, one per page; opens in Word, Google Docs and LibreOffice), `HDS-tables-template.xlsx` (one bordered table per sheet, print-ready), `HDS-report-example.pdf`. The build exports both templates with LibreOffice and fails unless every example table extracts with its units, groups and values; the Word template was also exported through Microsoft Word itself, with identical results (both tables, pages 2 and 3, all 20 values, groups "Paper"/"Electronic").
- **Report Library → Template tab:** the three downloads (the example also opens in the viewer), the rules with why each matters, and **Check a PDF** (one of your PDFs in My files, or an upload): a dry run of the extraction in an owner-only background job, listing every table (number, title, page, rows, values, units, read from borders or text spacing) and plain-language fixes (`ISSUE_HELP`: no borders, missing caption, missing units, merged numbers, …), with a verdict. Nothing is saved. Publish links to it.
- **Tests:** templates installed and follow the rules, the example extracts, the check's advice (no borders → must fix; no tables; not a PDF), template downloads (fixed names only, signed in), checks run as their owner and refuse someone else's file. 291 tests pass. In Chrome: the Template tab, a check through the UI ("Ready: 1 table … page 2 … Billions of Pieces"), tabs and CSP clean.

## 2026-11-24 – Viewer: same tab, Back, Full screen

- **Bug:** every "Open at page N" / "Open in the viewer" link had `target="_blank"` (and the tables' markdown links `link_target: "_blank"`), so each PDF opened another dashboard tab.
- **Fix:** viewer links are `dcc.Link`s in the same tab (sources lines and lists, request previews, Report Library, the template example, My files), and the Overview, Compare, Data Quality, Report Library and GraveYard tables use `link_target: "_self"`. Downloads still just download. The assistant's chat links keep opening a new tab on purpose: its reply in progress is held only in page memory, so leaving the page would lose it.
- **Viewer:** "‹ Back" returns to the page you came from (browser history; the fixed page when the viewer was opened directly), "⛶ Full screen" puts the PDF on the whole screen (Fullscreen API; fills the window where that's missing; Esc or "✕ Exit full screen" leaves), and PDFs open fitted to the page width (`#zoom=page-width`). `dashboard/assets/viewer.js` only handles those buttons' clicks.
- **Tests:** a same-tab/Back/Full screen test (no `_blank` in PDF links or table links; the viewer has the buttons and page-width zoom). 292 tests pass. In Chrome: Overview → PDF library → Open stays in 1 tab, Full screen fills the screen (1000 px frame, no dashboard chrome over it), Exit leaves, Back returns to `/overview?tab=pdfs`; CSP and tabs clean.

## 2026-11-24 – "How this page works" on every About tab

- **What:** every page with an About tab (Topics, each topic page, Reports, Report Library, My files, Overview, Table Explorer, Compare Across Years, Future Insights, Data Quality, Requests, Graph builder, Add data, Data versions, Users, Activity log) now opens its About tab with **How <page> works**: numbered steps, all folded until clicked, about using the page (what you can click, choose or type, and what you get back), written from each page's actual controls and outputs. Tables are described generally, not by name. The pages' existing About text follows it unchanged. Welcome, AI assistant, My account and the Viewer have no About tab and were left alone, as agreed.
- **How:** `components.how_it_works(steps, page=...)` (`<details>` steps with a number badge; styles in `assets/subpages.css`) and shared sentences for the shared controls (`PICK_ONE`, `PICK_MANY`, `CTRL_K`, `CHART_TYPE`, `CHART_HOVER`, `SAVE_CHART`, `SORT_TABLE`, `OPEN_PAGE`), so the picker, chart switch, Save and table sorting are described the same way everywhere.
- **Also:** dropped the "↗" new-tab arrow from the Compare and Data Quality page links, which open in the same tab now.
- **Rule** (DEVELOPMENT §5.8, CLAUDE.md "Adding a page"): when a page's controls, labels or outputs change, update its steps in the same change.
- **Tests:** every About tab has the card, first, with at least 3 steps, all folded. 293 tests pass; in Chrome all tabs work and the CSP is clean (screenshots `screenshots/about_compare_folded.png`, `about_compare_open.png`).

## 2026-11-25 – Welcome page retired: sign-in opens Topics

- **What:** the Welcome lobby (the glass map of the United States and the bronze-door entrance) is no longer shown. Signing in, first-run setup and any refused or empty `next=` land on **Topics** (`dashboard.auth.HOME = "/topics"`), and a signed-in visit to `/` redirects there, so old bookmarks and the privacy page's "Back to the dashboard" still work.
- **Kept, not deleted:** `dashboard/pages/welcome.py`, `dashboard/welcome_map.py`, `assets/welcome/`, `assets/welcome.js`/`.css` and `scripts/build_welcome_map.py`. The page is left out of `PAGES`, and `create_app` passes `assets_ignore` so Dash no longer loads its script and stylesheet on every page. README "Welcome map art (retired page)" says how to bring it back.
- **Tests:** the Welcome link test became a redirect test for every role, plus "sign-in lands on Topics"; `/` left the smoke and CSP page lists and the screenshot list. 339 tests pass.

## 2026-11-25 – AI assistant, second round

- **Numbers linked to where they were printed:** tools that read published values (`get_values`, `chart_data`, `table_cells`, `graph_values`, `show_graph`, `forecast`) return `cites` (each value's year, row and report page). Under each reply, **Printed in:** links open the viewer at the page each checked number came from (`verify.cited`).
- **Wrong year or row caught:** `verify.misplaced` flags a real value quoted against the wrong year ("0.74 in 1987" when 0.74 is 2015's) or, in a sentence naming one row, the wrong row. Same one retry, then a warning, as for invented numbers.
- **Faster short answers:** with `AI_THINK=final`, an answer under `AI_THINK_SKIP_CHARS` (600) whose numbers all check out isn't written a second time (saves ~20-45 s on the laptop).
- **Streaming:** `chat(..., on_text=...)` for Ollama (NDJSON), OpenAI-compatible servers (SSE, tool calls assembled from fragments) and Claude (message stream); the chat shows the answer as it's written (`AI_STREAM`, on by default).
- **Stop:** a ■ Stop button under a running task; `Run.cancel()` is checked before every model and tool call; owner only; stopped runs don't count against the per-person limit.
- **Follow-ups:** up to three next questions under the last reply, picked in code from the tools that ran (`assistant.followups`); clicking sends one as the user's own message.
- **Ratings:** 👍 / 👎 under each answer, logged as `ai / rate an AI reply` without the answer's text (privacy notice updated); `scripts/ai_feedback.py` pairs thumbs-down with the requests they answered as eval candidates.
- **Changes saved only by the user's button:** change tools now *prepare* requests (`ProposalStore`, owner-only, 12 h, in memory); a card in the chat with **Save as draft** / **Submit for review** is the only way they're saved, with the checks run again and one request per proposal. Intent checks understand negation ("draft it but don't submit it").
- **Explain on more pages:** viewers' explain mode now also works on the Topics page (which graph answers a question) and on a report page open in the viewer (that page's text; the pop-up sends the page PDF.js is showing). Table Explorer, Compare and Future Insights need none: everyone who can open them has the full assistant.
- **Report Library tools:** `list_reports` and `read_report` (up to three pages, or the pages mentioning some words; `models/report_text.py`); `build_report` links to the Publish tab. A user report's text only ever warns (anyone can publish one), so a planted PDF can't lock anyone out; `scripts/scan_report_text.py` found no pattern match in 6,872 pages of the 25 real reports.
- **Also:** viewer links in the chat open in the same tab (the conversation and a running task survive moving between pages).
- **Tests:** `tests/test_ai_features.py` (29 tests); the assistant tests confirm prepared changes as the user would. 368 tests pass. In Chrome against qwen3.5:9b (`scripts/ai_features_check.py`): 13/13 checks (streaming, source links, follow-ups, 👍, follow-up then Stop, Save as draft, explain on a report page, no CSP violations); screenshots `screenshots/ai_*.png`.

## 2026-11-25 – Trends: Compare Across Years and Future Insights merged

- **Why:** both pages used the same Table → Column → Rows picker and drew the same "a row's values by year" chart; Future Insights was Compare plus a forecast (and the Category tracker), and imported its helpers from `compare.py`. 333 of their tables were on both lists; picks weren't shared between them.
- **What:** one page, **Trends** (`dashboard/pages/trends.py`, `/trends`, `workspace`). Tabs: **Over time** (the picker, plus two switches: *Every report's value* and *Forecast*, which reveals learn-from / formula / years ahead and draws dashed forecasts with their 80% band; both together show forecasts with earlier printings as hollow dots), **Graphs** (one gallery: over the years, or forecasts with Forecast ticked), **Values** (values with "Printed on" links, sources, method; with Forecast ticked, forecast values, formula scores and the working), **Category tracker** (uses the Over time table and column; a row click opens it on Over time with Forecast ticked), **About**.
- **One table list:** `AnalyticsRepository.get_trend_tables` (printed in 2+ reports, or with a row of 4+ years: 413 tables on the real data, the union of the old 399 and 347) replaces `get_comparable_tables` and `get_forecastable_tables`; each table's badges say its reports and whether it can be forecast.
- **Old addresses:** `/compare` and `/insights` redirect after sign-in (`MOVED_FROM` / `moved_to` on the page, installed by `factory.install_moved_pages`; tabs translated, `/insights` opens with Forecast ticked). New address parameter `?forecast=on`.
- **Also updated:** the assistant's `open_view` (`trends`, with a `forecast` option), the pop-up's page context (`trends-table`; the featured graph looked up in both gallery modes), Table Explorer links (open Trends with the same table), the sidebar, docs (README, DEVELOPMENT, SECURITY_MODEL, AI_ASSISTANT, DEMO_GUIDE, CLAUDE.md), and the screenshot, CSP and sub-page check scripts. `compare.py` and `insights.py` are deleted.
- **Tests:** `tests/test_trends.py` (redirects, the combined list, the Forecast switch, forecasts with earlier printings, the tracker click, viewers refused, the assistant's button); existing tests moved to the new ids. 376 tests pass; in Chrome every tab and flow works (including the tracker click) and the CSP check is clean (screenshots `screenshots/trends*.png`, `graphs_trends_*.png`, `graphs_forecast_volume.png`).

## 2026-11-25 – Trends: Over time and Graphs on one tab

- **What:** the Over time and Graphs tabs are one tab. Under the pickers, the big graph is the picked rows (with a forecast when Forecast is ticked); the table's other graphs are cards below, and clicking one brings it up top while the rows' chart drops into its place. Changing the table, column, rows or a switch brings the rows' chart back up top. Tabs are now Over time, Values, Category tracker, About.
- **How:** `table_graphs` gained a general **lead** chart (`Lead`, `Loaded.lead`, key `LEAD`): a page's own chart that leads the gallery and swaps like any card, with `gallery(..., lead_actions=...)` for controls that apply only to it (Trends' chart-type switch, shown only while it's the big graph). Trends works out the picked rows once (`_series`) for both the graphs and the Values tab; the gallery's Save and source line cover the rows' chart, so the separate chart panel, its Save button and the Graphs tab's own "earlier printings" switch are gone (one "Every report's value" switch drives both). Old `?tab=graphs` links (and `/compare?tab=graphs`) open Over time; the assistant's `?show=` buttons and the pop-up's "featured graph" context follow.
- **Tests:** the lead leads, a card click swaps it down and changing a choice brings it back; 377 tests pass.

## 2026-11-25 – Gallery cards get the Topics cards' key

- **What:** every card under a big graph (Table Explorer's Graphs tab, Trends' Over time tab, including the "Your rows" card) now has a key under its small graph, in the Topics cards' style: a coloured swatch and a name per line or bar series, three at most, then "+N more" (grey "other rows" count toward it). Forecast cards add "dashed = forecast"; heat maps, which have no series, say "Darker = larger within its column". The small graph itself stays bare, as on Topics. No headline number, as agreed.
- **How:** `table_graphs.key(fig)` reads the entries from the traces the preview draws (name, colour, legend group), so the key always matches the picture; swatches take the mark's shape (line, block for bars, dot, ring for an open marker). Styles reuse `topics.css` (`.topic-keys`, `.topic-key`) plus three swatch shapes in `table_graphs.css`. Checked against 100 real tables across every graph kind: every card gets a key and no named series falls back to grey.
- **Tests:** `CardKeyTest` (entries and "+N more", one entry per row's history/forecast/range, dashed note, ring and dot swatches, heat-map note, a key on every mock card) and the gallery test checks cards carry their key. 381 tests pass.

## 2026-11-25 – Dashboard: the new home page

- **Why:** after looking at Tableau Public's Viz of the Day (screenshots in `screenshots/reference/`, taken with `scripts/reference_shots.py`), the site read more like a website than a dashboard: no headline numbers, no story, one equal card after another. The best examples share a KPI-tile row, an "insights" strip, a hero chart beside a breakdown, ranked lists, and everything on one screen.
- **What:** `/dashboard` (Explore, `explore`, every account), now the page sign-in and `/` open (`auth.HOME`). On one screen, all following an "As of year" picker: six stat tiles (all mail received, First-Class Mail, Marketing Mail, packages, bills paid online, households online: value, change since the previous printed year, change since the first year, sparkline; each opens its Topics graph); "What changed" (three sentences picked in code from the numbers: a record, a run of years, the biggest move, the year online bill paying overtook mail; one of each kind before any repeats); how much mail households get (stacked bars by class) beside what it's made of (ranked bars; click a class to pick it out); how bills get paid (shares by year); letters or packages (indexed to the first shared year); biggest risers and fallers (a ranked list with bars from a centre line, every Topics line counted in pieces, over 5 years, stale lines left out); a source line.
- **How:** the arithmetic is pure Python in `models/dashboard_metrics.py` (latest printed value at or before a year, totals only in years every part was printed, deltas in percent or points, runs, records, crossovers, movers, indexes); the page renders it from the same plain data the AI summary reads (`_tile_specs`, `_insight_items`, `_movers`). Chart forms and colours follow the dataviz guidance: the series palette validated (all checks pass), stat tiles with neutral ▲▼ (direction, not good or bad), a stacked bar for the split over time, ranked bars instead of a donut, one axis per chart (indexing for letters vs packages), a blue/amber diverging pair for rises and falls instead of the status colours, legends plus direct labels. The AI pop-up's explain mode answers on the Dashboard from its own numbers (`summary`), so viewers landing there have a working Explain; the assistant's `open_view` can link to it.
- **Tests:** `tests/test_dashboard_page.py` (metrics, tiles, insights, charts, the summary the AI reads, viewers land here, explain works, picking a class); the home-page and smoke tests moved to `/dashboard`. Checked on the real data at 2023, 2015 and 2010 (screenshot `screenshots/dashboard.png`).

