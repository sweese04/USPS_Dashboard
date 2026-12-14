# Understanding the Tables

This guide explains the data behind the ChallengeX dashboard:

- where every number comes from and how it gets out of the PDFs,
- what each database table holds and what each report table shows,
- which categories are tracked and why they matter,
- how the dashboard pages query the tables,
- how values are joined across reports (newest wins, linked tables, revisions),
- how forecasts are made (Trends, Topics, the Outlook, the Category tracker).

For setup and run instructions see `README.md`; for changing the code, `docs/DEVELOPMENT.md`.

Numbers about the extraction (sections 2 to 4) come from version 0 (`data/analytics.duckdb`, extracted 2026-10-19). The live data
is a later version (section 3.6); as of 2026-12-14 that's version 2, which has 3,963 tables because split tables were joined back
together. Everything else was checked against the code on 2026-12-14.

---

## 1. The big picture

The dashboard has one data source: the **USPS Household Diary Study (HDS)** annual reports, stored as PDFs in `pdf/`.

The HDS is a yearly study that USPS runs on how American households use the mail. Each year:

1. A sample of households is **recruited** and answers an interview about who lives there: income, age, education, internet access, how they pay bills, and so on. This produces the **"Recruitment Data"** tables.
2. The same households then keep a **diary** for a set period, logging every piece of mail they receive and send: what class it was, who sent it, what it contained, and what they did with it. This produces the **"Diary Data"** tables.
3. USPS weights the sample to represent all U.S. households, then publishes the results as hundreds of tables. Totals are estimated for the whole country (billions of pieces) and per household (pieces per household per week or year).

USPS uses the study to understand which kinds of mail are growing or shrinking, who sends and receives them, and why. Two examples are mail lost to email and online bill pay, and the rise of packages from online shopping. That is why the reports measure the same categories year after year, and why comparing and forecasting them is useful.

The flow of data through the project:

```
pdf/*.pdf                      23 report PDFs (FY2002–FY2025)
   │
   │  python -m etl.load_hds --all      (run by hand, outside the app)
   ▼
etl/pdf_tables.py   finds every "Table X" caption and the ruled grid under it
etl/normalize.py    turns each grid into one row per cell (long format)
etl/load_hds.py     writes the rows to DuckDB, plus a CSV copy per table
   │
   ├──► data/staging/<report>/<table>.csv     spot-check copies of every table
   ▼
data/analytics.duckdb      version 0: hds_reports, hds_tables, hds_values, hds_issues, view v_hds_values
   │
   │  every approved change request: copy → apply → new version (utils/versions.py)
   ▼
data/versions/vNNNN.duckdb  the live version (named in data/versions/CURRENT), opened read-only
   │
   │  models/repository.py   (all SQL lives here), plus models/table_links.py (linked tables, in memory)
   ▼
dashboard pages: Dashboard (Outlook, Topics, My dashboard, What if), Topic pages, Trends, Data Quality, Reports, ...
   │
   │  models/forecast.py    (trend formulas, pure numpy)      models/insights.py (every series scored once per version)
   ▼
charts and tables in the browser, PDF reports, the AI assistant's answers
```

The dashboard reads its numbers only from DuckDB, opened read-only. It opens the PDFs only to show them (the viewer and source
links) and to read their text for the AI assistant. Data never changes in place: every change is a reviewed request that becomes a
new version (section 3.6).

---

## 2. Where the values come from

### 2.1 The source reports

| Report ID | Fiscal year | Pages | Tables extracted | Notes |
|---|---|---|---|---|
| FY2002 | 2002 | 384 | 321 | Older two-column layout |
| FY2003 | 2003 | 383 | 353 | |
| FY2005 | 2005 | 75 | 99 | Short edition |
| FY2006 | 2006 | 370 | 332 | |
| FY2007 | 2007 | 419 | 334 | |
| FY2008 | 2008 | 272 | 311 | |
| FY2009 | 2009 | 410 | 313 | Appendix pages printed sideways |
| FY2010 | 2010 | 399 | 306 | |
| FY2012 | 2012 | 346 | 300 | Main report |
| FY2012-A | 2012 | 170 | 207 | Separate Appendix A file (sideways pages) |
| FY2013 | 2013 | 396 | 302 | |
| FY2014 | 2014 | 389 | 305 | |
| FY2015 | 2015 | 399 | 288 | |
| FY2016 | 2016 | 218 | 104 | Shorter format starts |
| FY2017 | 2017 | 216 | 103 | |
| FY2018 | 2018 | 220 | 103 | |
| FY2019 | 2019 | 231 | 88 | A8 trend tables are images (not extracted) |
| FY2020 | 2020 | 231 | 104 | |
| FY2021 | 2021 | 235 | 16 | Mostly image pages; only the 16 A8 trend tables are text |
| FY2022 | 2022 | 89 | 107 | Newer compact format |
| FY2023 | 2023 | 103 | 107 | |
| FY2024 | 2024 | 91 | 79 | |
| FY2025 | 2025 | 80 | 68 | "Household Mail Survey" |

The totals are **4,650 tables**, **332,000 cells** and **325,596 numeric values**, describing the years **1987–2025**. (Version 2
joined 585 sets of split tables back into one table each, so the live data has 3,963 tables holding the same cells.)

These reports are not loaded:

- **FY2000 and FY2001** use a different caption style (`Table A 3`) that the extractor doesn't handle yet.
- **FY2004 and FY2011** have no PDF in `pdf/`. Values *about* 2004 and 2011 still appear, because later reports reprint earlier years.

The report ID comes from the file name (`etl/load_hds.py: identify`). For example, `2024+HOUSEHOLD+DIARY+STUDY...pdf` becomes `FY2024` and `USPS_HDS_FY07_FINAL.pdf` becomes `FY2007`. One special case is hard-coded: `USPS_HDS_FY12_Appendix_A.pdf` becomes `FY2012-A`.

### 2.2 How a table is pulled out of a PDF (`etl/pdf_tables.py`)

1. **Fast pre-scan (pypdfium2).** Every page's text is searched for a `Table <id>` caption. Only those pages, plus the page after each one (tables often run onto the next page), are opened with pdfplumber. The pre-scan also finds pages printed sideways and rotates an in-memory copy so their text reads left to right.
2. **Skip non-tables.** Pages with dot leaders (`.....`), meaning a table of contents or list of tables, are skipped. So are captions written in lower case after the word "Table", which are prose references such as "Table 4.4 below reports…". Charts ("Figure …") are never extracted.
3. **Find the ruled grid.** Almost every HDS table is drawn with ruling lines, so pdfplumber's line-based table finder is used for all of them. In the current data, every one of the 4,650 tables was read this way (`method = 'lines'`). A whitespace fallback exists for tables with no lines, but no current table needed it.
4. **Match the grid to its caption.** The extractor looks up to 160 pt above the grid, within the grid's own horizontal span, for the nearest `Table X` line. Everything between that caption and the grid is split into:
   - the **title**, e.g. "Household Income and Mail Volume";
   - the **subtitle** lines. The first line in parentheses becomes the table's **units**, e.g. "(Pieces per Household per Year)".
5. **Source/Note lines** within 70 pt under the grid are saved as the table's **notes**, e.g. "Source: HDS Diary Sample, FY 2024".
6. **Clean the grid.**
   - Shaded cells create thin empty "sliver" columns, which `_compact` merges away. This keeps a year header lined up with the values under it.
   - Merged cells (a header spanning several columns) are traced back to their origin cell.
   - The indentation of each row label is measured, because indentation shows which rows are sub-rows of which.
7. **Continuations.** A grid with no caption directly after a table is treated as part of that table if it has the same width, the same first header or mostly the same row labels. This covers a wide table split into stacked halves, or a table that runs onto the next page. Otherwise the grid is logged as `uncaptioned_grid`.

### 2.3 How a grid becomes database rows (`etl/normalize.py`)

Every table, whatever its shape, is flattened into **one row per data cell**. This "long format" is what lets tables with completely different layouts share one schema and be compared across years.

- **Header rows** are the leading rows that hold labels and no numbers other than years. Several header levels are joined with `|`, so "Letter Size Envelope" printed over "2014" becomes `Letter Size Envelope | 2014`.
- **Year columns.** When a column header is a year (`2014`, `FY 2014`, `PFY 2003`), that year becomes the cell's **`period_year`**. This is how a 2024 report's 2014–2024 trend table yields values for 2014, 2015, and so on.
- **Column group** is the header path with the year removed, e.g. `Letter Size Envelope`. This is the "measure" or "Column" you pick in the dashboard. If the header is only a year, the column group is empty and the dashboard calls it **"Value"**.
- **Row labels** come from the leading text columns.
- **Row group** is the section a row belongs to. It is taken from one of two places:
  - a row with a label and no values (a section heading such as "Financial" or "By Age Group");
  - the less-indented row above it, for indented sub-rows.

  Rows starting with "Total" never become parents.
- **Stacked tables.** A header row part-way down a table (e.g. "Age of Head of Household | 1987 | 2014") starts a new section, and its first cell names the dimension of the rows below it.
- **Side-by-side panels.** Some appendix pages print two tables next to each other in one grid, for example Income/Age/Education on the left and Employment/Dwelling/Adults on the right. Each panel is split out separately.
- **Years as rows.** If no column carries a year but at least two row labels are years (as in "Periodical Type by Year"), the row years become `period_year`.
- **Value parsing (`parse_value`):**
  - `1,277` → 1277.0
  - `11%` → 11.0 with unit `%`
  - `$1.2` → 1.2 with unit `$`
  - `.4` → 0.4
  - footnote marks (`12*`) are stripped
  - `N/A`, `--`, `-`, `*`, `NM`, `DK`, `NR` and similar → NULL
  - Parenthesised text such as `(0)` is treated as a label, not as an accounting negative.
- **Title key (`title_key`).** The title is lower-cased, and years, "FY"/"Postal Fiscal Year" and punctuation are removed. For example, "Total Mail Volume: FY 2014, 2019, and 2024" becomes `total mail volume`. This is how the same table is recognised in different reports even though its title mentions different years each time.

### 2.4 How the rows are loaded (`etl/load_hds.py`)

- Each report is **replaced atomically**: delete all of that report's rows, then insert the new ones, in one transaction. Re-running a report is always safe.
- Exact duplicate copies of a table in the same report are skipped and logged as `duplicate_table`.
- Table IDs are `report_id:table_number`, plus `#part` for second and later parts, e.g. `FY2024:A-15` or `FY2015:A3-6#2`.
- A wide CSV of every table is written to `data/staging/<report>/<table>.csv` so any number can be checked against the PDF by eye.
- The SHA-256 hash of the PDF and the extraction time are stored with the report.

---

## 3. The database tables

The schema is defined in `models/schema.py`. The extraction wrote four tables and one view (3.1 to 3.5); version history added
three more tables and two columns (3.6).

### 3.1 `hds_reports`: one row per PDF

| Column | Meaning |
|---|---|
| `report_id` | `FY2024`, `FY2012-A`, … |
| `fiscal_year` | The year the report covers |
| `title` | PDF metadata title, if any |
| `source_file` | File name in `pdf/` |
| `page_count` | Pages in the PDF |
| `sha256` | Hash of the file (detects a changed PDF) |
| `extracted_at` | When it was loaded |

This table lists the reports everywhere they're named, and `source_file` is how the dashboard finds each report's PDF for the
viewer and the source links (so the PDFs mustn't be renamed). Reports added later through the Report Library get a row here too
(user reports' editions are `UR-<id>`).

### 3.2 `hds_tables`: one row per extracted table (or table part)

| Column | Meaning |
|---|---|
| `table_id` | `FY2024:2.3`, unique per table part |
| `report_id` | Which report it came from |
| `table_number` | As printed: `2.3`, `E.1`, `A-15`, `A3-6a`, `A8-13A2`, `B.4` |
| `part` | 1, or >1 when the table continues with different content |
| `title` | Caption text after the number |
| `subtitle` | Lines between the title and the grid (units, years, sample), joined with `\|` |
| `units` | First parenthesised subtitle line: what the numbers measure |
| `title_key` | Normalised title, used to match the same table across reports |
| `page_start`, `page_end` | Where it is in the PDF |
| `notes` | Source/Note/Base lines under the table |
| `method` | `lines` (ruled grid) or `text` (whitespace fallback) |
| `n_rows`, `n_cols`, `header_rows` | Grid shape |

The most common **units** (what the numbers mean):

| Units | Tables | What it means |
|---|---|---|
| *(none printed)* | 1,058 | Units are only in the column headers or the title |
| Percentage of Pieces | 890 | Share of mail pieces (columns or rows add to ~100) |
| Pieces per Household per Week | 726 | Diary average (two capitalisations exist in the PDFs) |
| Diary Data | 513 | Measured from the household mail diaries |
| Percentage of Households | 419 | Share of households (also printed "Percent of Households") |
| Recruitment and Diary Data | 161 | Combines interview and diary answers |
| Billions of Pieces | 77 | National volume |
| Millions of Households | 69 | Household counts |
| Pieces per Household per Year | 69 | Annual per-household average (newer reports) |
| Recruitment Data | 50 | From the recruitment interview |
| Millions of Pieces | 44 | National volume |

Note that "Diary Data" and "Recruitment Data" are really data *sources*, not units. The reports print them in the same parenthesised spot, so the extractor stores them as units.

### 3.3 `hds_values`: one row per cell (the heart of the data)

| Column | Meaning |
|---|---|
| `table_id`, `report_id` | Which table and report |
| `fiscal_year` | Year of the report it was printed in |
| `row_idx`, `col_idx` | Position in the grid (used to rebuild the printed layout) |
| `row_group` | Section or parent row: `Market Dominant Mail`, `By Age Group`, `Financial` |
| `row_label` | The row's own label: `First-Class Mail`, `Under 35` |
| `row_level` | Indent depth of the label |
| `column_label` | Full header path: `Letter Size Envelope \| 2014` |
| `column_group` | Header path without the year: `Letter Size Envelope` (NULL if the header was only a year) |
| `period_year` | The year the value describes, when a header says so |
| `raw_text` | The cell text exactly as printed |
| `value` | Parsed number (NULL for N/A, `--`, blanks, text) |
| `unit` | `%` or `$` when printed on the cell itself |

There are 332,000 rows, and 325,596 of them have a number. 43,536 cells carry `%` and 316 carry `$`. About half the cells (169,169) have a `period_year`; the rest describe the report's own year.

**Worked example.** Table 1.1 of the FY2024 report, "Total Mail Volume: FY 2014, 2019, and 2024", in Billions of Pieces, prints this row:

| | 2014 | 2019 | 2024 | % change 2014-2024 | % change 2019-2024 |
|---|---|---|---|---|---|
| First-Class Mail | 64.3 | 55.3 | 44.4 | -31% | -20% |

In the database it becomes five rows:

| row_group | row_label | column_label | column_group | period_year | raw_text | value | unit |
|---|---|---|---|---|---|---|---|
| Market Dominant Mail | First-Class Mail | 2014 | NULL | 2014 | 64.3 | 64.3 | |
| Market Dominant Mail | First-Class Mail | 2019 | NULL | 2019 | 55.3 | 55.3 | |
| Market Dominant Mail | First-Class Mail | 2024 | NULL | 2024 | 44.4 | 44.4 | |
| Market Dominant Mail | First-Class Mail | % change 2014-2024 | % change 2014-2024 | NULL | -31% | -31.0 | % |
| Market Dominant Mail | First-Class Mail | % change 2019-2024 | % change 2019-2024 | NULL | -20% | -20.0 | % |

In the dashboard, the first three rows form the measure **"Value"**, a time series of 64.3 → 55.3 → 44.4. The last two are separate measures, each describing only the report year.

### 3.4 `hds_issues`: things to check by hand

| Kind | Count | Meaning |
|---|---|---|
| `continuation` | 700 | An uncaptioned grid joined to the table before it. Informational: it worked. |
| `uncaptioned_grid` | 308 | A ruled box with no caption, usually chart data labels or callouts. Skipped. |
| `cell` | 29 | A cell that should hold one number but doesn't, e.g. `'54 0.5'` where two values were merged in the PDF |
| `no_values` | 4 | A table that produced no data cells |
| `caption_without_table` | 4 | A caption with no table found under it |
| `duplicate_table`, `text_fallback`, `page_error` | 0 | None in the current load |

These are shown on the **Data Quality** page.

### 3.5 `v_hds_values`: the view almost every query uses

```sql
SELECT v.*,
       COALESCE(v.period_year, v.fiscal_year) AS data_year,
       t.table_number, t.title, t.units, t.title_key
FROM hds_values v JOIN hds_tables t USING (table_id);
```

The key column is **`data_year`**: the year a value *describes*.

- If the header said a year, `data_year` is that year.
- Otherwise it is the year of the report that printed the value.

This is what every chart puts on its x-axis, and what the (currently unused) data-year filter in `HdsFilters` would filter on.
Cross-report queries read `repository.LINKED` instead, which is `v_hds_values` plus the linked-table rows (section 5.3).

### 3.6 Version history: `hds_changes`, `hds_value_history`, `hds_indicators`

Version 1 (made on first start) and every later version add:

| Table / column | What it holds |
|---|---|
| `hds_changes` | One row per published change (`r12` for request 12): its version, title, message, author, reviewer, when it was submitted and published |
| `hds_value_history` | Every value a correction replaced, with the change that replaced it (corrections keep the old number) |
| `hds_indicators` | The Topics graphs as JSON definitions (`models/indicators.py`), in order; built-in graphs not yet edited come from the code |
| `change_id` on `hds_tables` / `hds_values` | Which request added the row (NULL for the original extraction) |
| `source` on `hds_tables` | Where a table came from when it wasn't the original extraction |

Version 2 (2026-11-24, change `merge-split-tables`, `scripts/merge_split_tables.py`) joined tables the extraction had cut into
pieces (`FY2002:A3-71` + `FY2002:A3-71#2`) back into one table: side by side when the rows matched, stacked when the columns did.
About 70 irregular groups still have `#N` pieces, and new imports split the same way.

The live version is named in `data/versions/CURRENT`; `data/versions/log.jsonl` records every publish and rollback. Schema changes
are idempotent (`CREATE ... IF NOT EXISTS`) and run on the copy at the next publish, never on the live file.

---

## 4. Key ideas you need to read the data correctly

### 4.1 Data year vs. report year

A single report contains values about many years. For example, the FY2024 appendix A-1 table prints Total Correspondence for every year from 2014 to 2024. That is why the data has values for years with no report of their own (2004, 2011), and why 1987 has 39,887 values. Most 2000s-era reports compared the current year against a **1987 baseline**, the first year of the study, so 1987 was reprinted about 20 times.

Values per data year (and how many editions printed that year):

| Years | Values per year | Editions |
|---|---|---|
| 1987 | 39,887 | 20 |
| 1995–1999 | 6–60 | 2–5 |
| 2000–2003 | 1.4k–19.9k | 18–19 |
| 2004–2015 | 1.9k–32k | 10–17 |
| 2016–2021 | 2.4k–7k | 4–8 |
| 2022–2025 | 1.6k–5k | 1–3 |

### 4.2 Restatements: why values are never de-duplicated

USPS often **revises earlier years** in later reports. Example: First-Class "Bills" received in 2000, in millions of pieces:

| Printed in | Value for 2000 |
|---|---|
| FY2010 report | 12,618 |
| FY2016 report | 13,287 |
| FY2018 report | 12,465 |

So `report_id` is always part of a value's identity, and the database keeps every edition's number. The dashboard then chooses:

- **By default, the newest edition wins.** Each year takes the value from the most recent report that printed it. In SQL: `QUALIFY row_number() OVER (PARTITION BY series, data_year ORDER BY fiscal_year DESC, table_id) = 1`.
- **"Every report's value"** on Trends → Over time plots each edition's printing as well, so restatements become visible.
- **Data Quality → Revisions** lists every year where a newer report changed an older report's number (linked values included).

Cells printed in two editions with an unambiguous key agree **94.9%** of the time (about 200k pairs). The rest are restatements like the one above.

### 4.3 Matching a table across reports: `title_key`

Tables are matched across reports by their normalised title, not by table number. Table numbers change between editions: "Bills Paid by Method" is A8-6 in FY2015 and A-6 in FY2024. **399 titles** appear in two or more reports. **347 titles** have at least one row with 4+ years of data, which makes them forecastable.

If USPS rewords a title, the two versions don't match on their own. For example, "Shares of Bills Paid by Method" and "Bills Paid by Method" have different title keys. The redesigned FY2024 and FY2025 reports did this to many tables, so **linked tables** (section 5.3) join the older series to the newer titles by hand-checked rules, converting units where the new report measures differently. Reworded titles outside those links still don't join.

### 4.4 Measure (Column) and row (series)

When you pick a table on Trends, you choose two things:

- **Column (measure)** = `column_group`, or **"Value"** when the header was only a year. In a table with columns `Received | 2014`, `Received | 2024`, `Sent | 2014`, `Sent | 2024`, the measures are "Received" and "Sent", and each one has a time series.
- **Rows** = `row_group › row_label`, e.g. `By Age Group › Under 35`. Rows with no group are just the label.

A **series** is one table title, one measure and one row, followed over `data_year`.

There are 47,391 distinct series. 14,067 have 4+ years (forecastable), 6,136 have 8+ years, and the longest has 24 years.

### 4.5 Units on charts

- **Y-axis title** comes from the table's `units` line, e.g. "Pieces per Household per Year" (`theme.value_axis_title`). If there is none, it falls back to Percent, Dollars or Value based on the cell unit.
- **`%`/`$` tick marks** are only added when *every* plotted value shares that unit (`dashboard/pages/trends.py:common_unit`). Some tables mix percentage rows with volume rows, and this rule stops them showing "80k%".

---

## 5. How the dashboard uses the tables

### 5.1 Runtime plumbing

1. `app.py` calls `dashboard/factory.py: create_app`.
2. `DataVersions` (`utils/versions.py`) finds the live version (`data/versions/CURRENT`), making version 1 from
   `data/analytics.duckdb` on first start.
3. A **`DuckDBManager`** (`utils/db.py`) opens that file **read-only**:
   - Each thread gets its own cursor; results come back as **Polars DataFrames**.
   - Results are cached in a **TTL + LRU cache**: 24 hours and 256 entries by default (`CACHE_TTL_SECONDS`, `CACHE_MAX_ENTRIES`).
     The key is the SQL plus its parameters, and the cache is cleared whenever the live version changes.
   - When a reviewer approves a request, `DataService.sync` switches every process to the new version within about 2 seconds.
4. One **`AnalyticsRepository`** (`models/repository.py`) is built and passed to every page. **All SQL lives in the repository.**
   Pages never talk to DuckDB directly.
5. Data callbacks still take a filter state and turn it into an `HdsFilters` object, whose `where()` builds a **parameterised** SQL
   predicate (`list_contains(?, report_id) AND data_year >= ? AND data_year <= ?`). The sidebar filters that filled it were
   removed, so it's always empty now (every report and year); the plumbing stays in case filtering comes back.
6. **Refresh data** (top bar) clears the query cache and re-runs every callback.
7. **Mock mode** (`USE_MOCK_DB=true`) seeds a fresh temp folder on every start with the same schema (`utils/mock_data.py`):
   - four editions (FY2021–FY2024);
   - a "Total Mail Volume" trend table (3 mail classes × 3 years, with small restatements);
   - a "Household Income and Mail Volume" table (4 income groups × Received/Sent);
   - stand-in PDFs, so source links work.

   Every query runs unchanged in mock mode.

### 5.2 Page by page

| Page | What it shows | Main repository methods |
|---|---|---|
| **Dashboard → Outlook** | Every series' ten-year projection from the Insights scan (5.4), classed as coming up, in decline, steady or too uncertain | (the scan) |
| **Dashboard → Topics**, **Topic pages** | The curated graphs: each line is a series stitched across every report that printed it (`models/indicators.py`), newest edition per year | `get_indicator_definitions`, `get_stitched_series`, `get_latest_data_year` |
| **Dashboard → My dashboard** | Tiles, charts and lists built from the Topics graphs and the scan | (Topics and the scan) |
| **Dashboard → What if** | Every series' outlook under assumptions about six driver series | (the scan) |
| **Trends → Insights, All series** | Every series ranked by its move, its surprise against the forecast, and its outlook | (the scan) |
| **Trends → Over time, Values** | A table title's rows across every report, newest edition per year (or every printing), with forecasts | `get_trend_tables`, `get_compare_options`, `get_compare_series`, `get_points`, `get_chart_cells`, `get_title_info` |
| **Trends → Category tracker** | Every row of one row group forecast and ranked (section 7) | `get_category_groups`, `get_group_series` |
| **Trends → As printed** | One report's table **exactly as printed**, with its units, subtitle, pages, source note, background and graphs | `get_report_tables`, `get_table`, `get_table_grid`, `get_table_context`, `get_chart_cells` |
| **Data Quality** | Issues by type with plain-English meanings, every issue linked to its page, and every revised value | `get_issue_summary`, `get_issues`; `table_links.revisions` |
| **Report Library** | The report PDFs, which are extracted, and which aren't on the server | `get_report_documents` |

Notes:

- **As printed** reads `v_hds_values` directly (never the linked rows), so a printed table is always exactly as printed. It
  rebuilds the layout from `row_idx`/`col_idx`; side-by-side panels are listed one after the other, and duplicate header names are
  kept apart.
- **Trends** lists every title printed in two or more reports, plus any title with a row that has 4+ distinct data years (a trend
  table printed in just one report: an appendix table with 2014–2024 columns is forecastable on its own; `get_trend_tables`). Hovering a point shows which report the value came from.
- **Every view shows its sources**: the report, table, PDF pages and years each number came from (`models/sources.py`), with links
  that open the PDF at the page.

### 5.3 Linked tables (`models/table_links.py`)

The FY2024 report redesigned the study and FY2025 changed it again. Without help every series would stop at 2023 under its old
title, so the dashboard carries the older numbers into the newer tables, **in the newest reports' layout**:

| Conversion | When | How |
|---|---|---|
| `SAME` | The table or row was renamed | The value as printed |
| `HH_BILLIONS` / `HH_MILLIONS` | Older reports printed national totals; newer ones print pieces per household per year | ÷ the number of households that year |
| `WEEK` | Older reports printed pieces per household per week | × 52 |
| `Sum` | The new report merged several older categories | The older rows added up |

- Household counts come from the reports themselves where they print them (the internet-access table's "Total Households",
  FY2024 Table 1.4, FY2025 Table 1.3), else from the Census Bureau's series (HH-1), which the reports' own counts match.
- For each year the newest report's number wins; a printed value beats a linked one from the same report.
- FY2024+ cells whose year sits in the column heading ("2019 All Households") get a real year.
- The rows are built in memory once per data version and registered on every DuckDB cursor; nothing is written to the database.
  Every linked value still points at the table it was *printed* in, so sources and PDF links stay true, and views that show one say
  so. Topics graphs that use them get a **Printed & converted** tab: the printed number, the value used, and how it was worked out.
- `scripts/link_finder.py` suggests links (values that agree in the years both reports printed), and `scripts/check_links.py`
  checks every link against the newer table's own printing. `docs/DEVELOPMENT.md` §5.12 has the code-level detail.

### 5.4 The Insights scan and the Outlook (`models/insights.py`)

Once per data version, a background scan reads **every series** of every table (about 47,000, linked rows included, one value per
year, plus every Topics line) and scores each one: its latest move, the surprise against a forecast fitted to the earlier years,
next year's outlook and its ten-year path with a likely range, and how that outlook changed since the previous scan. It takes about
25 seconds on the real data and is saved as `data/insights/insights-vNNNN.json.gz`.

- **Trends → Insights** ranks the series like a market's movers (biggest rises and falls, biggest surprises, biggest revisions).
- **Dashboard → Outlook** sorts every series' ten-year path into classes: rising, declining, steady, or too uncertain (too few
  years, nothing recent, a survey-method row, a line run into zero or 100%, or a move the formula can't back up). The configured AI
  model writes a short summary from the facts once per scan; it's kept only if every number in it checks out.
- **What if** moves series that track one of six driver series (by the correlation of their year-to-year changes) when you change
  the driver's assumed path. It's arithmetic in code; the AI only turns your description into the assumptions and writes the story.

## 6. How the forecasting works

All formulas live in `models/forecast.py`. It uses only numpy and has no dashboard code. The pages (Trends, the Topic pages, the Insights scan, PDF reports, the AI
assistant's `forecast` tool) pick the series, call the same functions and draw the result, so they always agree.

### 6.1 Getting the series

For each chosen row, `get_compare_series` returns `(data_year, value)` pairs (linked rows included), taking the **newest edition per year**. With Forecast on, Trends' "first year to learn from" can drop early years. This is useful for leaving out the 1987 baseline point, which sits far from the rest of the series.

The series are then cleaned: sorted by year, one value per year, and non-numeric values dropped.

### 6.2 Why simple formulas

The series are **short** (typically 4–20 yearly points) and **gappy**. A common pattern is 1987, then nothing until 2002. Machine-learning or heavy statistical models would overfit data like this. Instead the module offers five simple formulas and **scores each one on the series' own recent history** before trusting it.

| Formula | Key | What it assumes | How it's fitted |
|---|---|---|---|
| **Linear trend** | `linear` | Changes by the same *amount* each year | Least-squares straight line (`np.polyfit(x, y, 1)`) |
| **Compound growth** | `compound` | Changes by the same *percentage* each year | Straight line through `log(value)`, then exponentiated. Needs every value > 0, otherwise falls back to linear. |
| **Damped trend** | `damped` | The recent trend continues but levels off | Holt's linear trend with damping. Gaps are filled by linear interpolation onto a yearly grid (for fitting only). The smoothing settings α and β (0.05 to 0.95 in steps of 0.05) and the damping φ (0.80 to 0.99 in steps of 0.02), about 3,600 combinations, are chosen by grid search on one-step-ahead squared error, all run through the history at once. |
| **Recent average** | `average` | Next years look like the average of the last 3 | Mean of the last 3 values |
| **Last value** | `last` | Nothing changes (baseline) | Repeats the latest value |
| **Auto** | `auto` | Whichever did best on recent years | See 6.3 |

### 6.3 Back-testing and how Auto picks (`evaluate`, `_pick`)

1. Hide the last **quarter** of the known years (at least 1, at most 6; `holdout_years`). At least 3 years are always left for fitting.
2. Fit each formula on the earlier years and forecast the hidden ones.
3. Score each formula by **MAE** (mean absolute error, in the series' own units) and **error vs. level** (MAE as a percentage of the average size of the hidden values).
4. **Auto** picks the lowest MAE. Near-ties go to the simpler formula, in this order: last value, recent average, linear, damped, compound.

The "How each formula did on recent years" table shows every formula's score, with a ✓ next to the one that was used.

### 6.4 The 80% likely range (`_step_error`)

The shaded band answers the question "how wrong has this formula usually been one year ahead, on this series?"

1. Starting from the 3rd point, the formula is fitted on the history up to each year and asked to predict the next known year.
2. If the next known year is several years away (a gap), the error is divided by √(gap) so it counts as one-year-sized error.
3. The RMSE of those one-step errors is taken. If there are fewer than 2 such errors, the spread of the values around a straight line is used instead.
4. Band = forecast ± **1.2816 × RMSE × √(years past the row's last known year)**. 1.2816 is the normal-distribution value for an 80% range, and the square root makes the band widen further out. A row whose data stops in 2022 therefore starts 2026 with a wider band than a row that runs to 2025.

### 6.5 Where the forecast starts

Forecasts never cover a year the reports already cover. Every forecast starts the year after the **latest data year in the whole database**. With data through 2025, that is **2026**.

- The start year comes from `AnalyticsRepository.get_latest_data_year()` (over all the data) and is passed to `forecast(..., start_year=...)`.
- A row whose own data stops earlier (e.g. a table last printed in the FY2023 report) is still fitted on its own history. Its formula is carried across the 2024–2025 gap without showing those years, and the forecast is displayed from 2026.
- **Years ahead** counts from 2026: 5 years ahead means 2026–2030.
- If a row somehow ran past the dataset's last year, it would be forecast from the year after its own last point instead. A forecast is never moved earlier.
- When new reports are loaded (e.g. FY2026), the start year moves forward automatically.

### 6.6 Keeping forecasts realistic (`classify_bounds`)

- **Percent series** (unit `%` and all values between 0 and 100) are clipped to **0–100**.
- **Series that were never negative**, which is almost all volumes, are clipped to **≥ 0**.
- Series that already contain negatives (e.g. "% change" columns) are left unbounded.

### 6.7 When there's no forecast

A series with **fewer than 4 known years** is drawn as history only, and a note explains why. For example: "Needs at least 4 years of data to forecast; this series has 3."

### 6.8 Worked example (real data)

Table A-1, "First-Class Mail Received by Type", row "Total Correspondence" from the FY2024 report, in pieces per household per year:

| 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|---|
| 124.7 | 118.2 | 120.6 | 119.4 | 117.5 | 109.9 | 109.2 | 110.6 | 105.4 | 97.5 | 93.2 |

Back-test (11 known years, so a quarter, 3, are hidden: forecast 2022–2024 from 2014–2021):

| Formula | Avg. error | Error vs. level |
|---|---|---|
| Linear trend ✓ | 5.93 | 6.0% |
| Compound growth | 6.38 | 6.5% |
| Damped trend | 10.04 | 10.2% |
| Recent average | 11.20 | 11.3% |
| Last value | 11.90 | 12.1% |

Auto picks **Linear trend**. This row's data ends in 2024, but the database already holds 2025 data from other tables, so the forecast starts at 2026. The 5-year forecast is:

| Year | Forecast | Likely low (80%) | Likely high (80%) |
|---|---|---|---|
| 2026 | 91.6 | 84.2 | 99.1 |
| 2027 | 88.8 | 79.7 | 97.9 |
| 2028 | 86.0 | 75.4 | 96.5 |
| 2029 | 83.1 | 71.3 | 94.9 |
| 2030 | 80.3 | 67.4 | 93.2 |

(Recomputed with the current code on 2026-12-14.) The linear trend is fitted to the whole 2014–2024 history rather than anchored to the last point. Because 2023–2024 fell faster than the long-run line, 2026's 91.6 is only a little below 2024's 93.2. The average yearly change shown in the tracker for this row is **−2.9%/yr**, the compound rate from 2014 to 2024.

### 6.9 What forecasts can't do

The page shows this caveat: forecasts start after the latest reported year, and projections only extend past trends. They can't anticipate shocks such as the 2020 pandemic or USPS restating earlier figures, and the band only reflects how noisy the series has been.

---

## 7. The category tracker (Trends → Category tracker)

The tracker answers the question "within one category, which rows are projected to grow and which to shrink?"

1. Pick a **table** and a **column** (on Trends → Over time; the tracker uses the same pick).
2. Pick a **category**, which is a `row_group` with 2+ rows, such as "By Income Group" or "By Age Group". Rows with no group are offered as **"All rows"** (`get_category_groups`).
3. Every row in that category is fetched, newest edition per year (`get_group_series`), and each one is forecast with the chosen formula and horizon.

Columns in the tracker:

| Column | How it's computed |
|---|---|
| Years of data | Number of known years for the row |
| Data span | First–last known year |
| Latest (units) | Last known value |
| Avg. yearly change | Compound **%/yr** for volumes; **points/yr** for percentage series, or when a start or end value is ≤ 0 |
| Forecast / Forecast year | Value at the end of the horizon. Every row's forecast starts in 2026, even if its data stops earlier, so with 5 years ahead the forecast year is 2030 for every row. |
| Change to forecast | From the latest value to the forecast: % for volumes, points for percentages |
| Direction | ↑ up / ↓ down; under ±1 counts as → flat |
| Formula used | Which formula ran (Auto shows what it chose) |
| Past error | Back-test error vs. level for that formula |

The bar chart ranks the rows by projected change. Green means up, red means down, grey means not enough history, and the signed value is printed on every bar. **Clicking a tracker row** opens it on Over time with Forecast on, for the full forecast chart.

---

## 8. What each report table is: the table families

There are thousands of tables, but they repeat a small number of **families**. Report structure changed over the years, so numbering depends on the era.

### 8.1 Current layout (FY2016 onward, e.g. FY2024)

| Number | Family | What it shows | Example tables |
|---|---|---|---|
| **E.x** | Executive summary | Headline numbers from the chapters | E.1 Mail Received and Sent by Households; E.6 Postal Service Periodical Type by Year |
| **1.x** | Overall mail volume | National volume by mail class, and how mail flows between households and businesses | 1.1 Total Mail Volume (billions of pieces); 1.2 Total Domestic Mail Flows; 1.4 Mail Received and Sent by Households 2014/2019/2024 |
| **2.x** | Demographics and mail volume | How volume per household varies with who lives there | 2.2 Age of Household Head and Mail Volume; 2.3 Household Income…; 2.4 Education…; 2.5 Homeownership…; 2.6 MSA Classification… |
| **3.x** | Correspondence | Personal and business letters, cards, notes | 3.1 Total Correspondence Volumes; 3.3/3.4 Correspondence Received/Sent by Contents; 3.5 by Age |
| **4.x** | Transactions | Bills, statements, payments, and how households pay | 4.2 Bills and Statements by Industry; 4.3 Mail Share of Total Bills; 4.5 Bill Payment Shares by Method; 4.6 Reasons for Paying Bills by Mail |
| **5.x** | Advertising | Marketing Mail and First-Class ads: volume, senders, response | 5.1 Advertising Mail by Mail Classification; 5.2 Ads by Industry; 5.4 Households Considering a Response; 5.5 Reading and Response Rates by Past Relationship |
| **6.x** | Periodicals | Magazines and newspapers by mail | 6.1 Periodical Type by Year; 6.2 Households that Receive Periodicals; 6.3 by Age |
| **7.x** | Packages | Package volume and why households use USPS to ship | 7.1 Total Package Volumes; 7.2 Reasons for Using USPS to Send Packages |
| **A-x** | Appendix A: trend tables | **The best tables for forecasting.** Each row has a column per year (e.g. 2014–2024). | A-1/A-2 First-Class Mail Received by Type (pieces / %); A-3/A-4 Sent by Type; A-5 Bills and Statements; A-6 Bills Paid by Method; A-7 Method of Paying Bills; A-8 Payments by Payee; A-9 Internet Purchases; A-10…A-14 Advertising by type, sender, treatment; A-15…A-21 each mail class by household demographics; A-22 by sampling stratum |
| **B.x** | Appendix B: methodology | Sample and weighting. Describes the *survey*, not mail. | B.1 Sample by Postal Quarter; B.3–B.8 demographics by Recruitment/Retrieval Status; B.11 Strata and Region; B.12–B.14 Construction of weights |

### 8.2 Long-format layout (about FY2006–FY2015, e.g. FY2015)

Chapters **E** and **1–7** cover the same topics as above. On top of that, a very large **Appendix A** is split into sections. These hold most of the 300+ tables per report:

| Section | Topic | Typical content |
|---|---|---|
| **A1** | Total domestic mail | Mail originating in households vs. nonhouseholds, often 1987 vs. recent years |
| **A2** | First-Class Mail | Contents of mail received and sent (bills, statements, personal, greeting cards…), by sender industry and demographics |
| **A3** | Standard Mail (now Marketing Mail) | Content of the mailpiece, sender industry, shape, whether opened or read, response |
| **A4** | Advertising | Pieces of advertising per week by income, age, education; reading behaviour |
| **A5** | Periodicals | Periodicals received by type and household |
| **A6** | Packages and Expedited | Received and sent, by delivery company and household |
| **A7** | Electronic capability | Household internet/email access by income, education, etc. |
| **A8** | Trend tables | Same role as today's A-x: multi-year series such as "First Class Mail Received by Type, Pieces in Millions", "Shares of Bills Paid by Method", "Share of Households by Internet Access type" |
| **B** | Methodology | Sample and recruitment tables |

### 8.3 Early 2000s layouts (FY2002 and FY2003)

These two reports each number their chapters differently from later reports, and from each other:

| Chapter | FY2002 | FY2003 |
|---|---|---|
| E | Executive summary | Executive summary |
| 1 | Total mail volume, revenue and weight | Mail flows |
| 2 | Mail flows (originating and destinating sectors) | Total mail volume (1987 vs. current) |
| 3 | Bill payment (top bills paid by mail, reasons) | Households (income, education) |
| 4 | Mail by class | First-Class by sector |
| 5 | First-Class Mail by sector and contents | Transactions |
| 6 | Advertising | Advertising spending |
| 7 | Periodicals | Periodicals (entry and exit of publications) |
| 8 | Packages | Packages |
| 9 | Technology and internet use | Sample |
| 10 | Sample | — |

Appendix A1–A7 follow the same pattern as 8.2. The FY2021 report contributes only its 16 **A8** trend tables, because its other pages are images.

### 8.4 The most repeated tables (good starting points on Trends)

| Title | Reports |
|---|---|
| Total Mail Volume | 20 |
| Sample by Postal Quarter, and other recruitment/weighting tables | 20 |
| Periodicals by Sender Type; Periodical Type by Year; Intended Response to Advertising Mail by Class | 19 |
| Households by Income and Age / Education / Size / Number of Adults | 18 |
| Correspondence and Transactions Mail Sent/Received by Income and Age / Education | 18 |
| Bill and Statement Volumes by Industry; Advertising Mail by Mail Classification | 18 |
| Contents of Postal Service Sent and Received Packages | 18 |
| Households by Type of Internet Access; Personal Correspondence Sent and Received | 17 |
| Shares of First Class Mail Received by Type; Shares of Bills Paid by Method; Share of Households by Internet Access type | 16 |

---

## 9. The categories being tracked, and why

The same dimensions show up across almost every table. They appear as `row_group` / `row_label` values, or as column headers.

### 9.1 Mail class: *what kind of postage*

- **First-Class Mail.** Letters, bills, statements, payments, cards. It is the most valuable mail to USPS and is shrinking fastest: −31% from 2014 to 2024 in Table 1.1.
- **Marketing Mail**, called **Standard Mail** until 2017, split into **Commercial** and **Nonprofit**. This is bulk advertising. Older tables say "Standard Ads", newer ones "Marketing Mail".
- **Periodicals.** Magazines, newspapers, newsletters. −55% from 2014 to 2024.
- **Packages** (and Expedited/Priority). The one area that grew with e-commerce.
- **USPS and Free Mail.** A small remainder.

*Why:* each class has its own prices, costs and trend. Volume by class is the most basic measure of the postal business.

### 9.2 Mail flow: *who sends to whom*

**Household ↔ Nonhousehold**: household-to-household, household-to-business, business-to-household, business-to-business. Also **Received vs. Sent**.

*Why:* the HDS is about households. These flows show how much of all mail touches a household, and in which direction.

### 9.3 Content / mail type: *what's inside*

- **Correspondence**:
  - **Personal**: greeting cards, letters, invitations;
  - **Business/Government** correspondence;
  - **Social** correspondence.
- **Transactions**: **Bills**, **Statements**, **Payments**, **Credit Card Statement/Bill**, **Invoices**, **Confirmations**. "Stuffers (Advertising Enclosed)" are ads included with a bill.
- **Advertising**:
  - **First-Class Ads** (ad-only or ad-enclosed);
  - **Standard/Marketing Ads**;
  - **Total Ads**.
- **Periodical type**: weekly, monthly, newspapers, etc.
- **Package contents**: merchandise, documents, etc.

*Why:* different content reacts to different forces. Bills and payments move online. Greeting cards decline slowly. Ads follow marketing budgets. Packages follow online shopping.

### 9.4 Sender / industry: *who mailed it*

Common row groups:

- **Financial** and **Other Financial**: banks, credit cards, insurance, investments, mortgage.
- **Services**: telephone, utilities, medical, cable, etc.
- **Merchants**: department stores, catalogs, mail order, etc.
- **Social/Charitable/Political/Nonprofit**: charities, political groups, AARP and similar.
- **Business or Nonfederal Government**, and **Government**.
- **Payee** (for payments), **Industry**.

*Why:* these show which industries still rely on mail. For example, which bill senders are moving customers to paperless, and which industries advertise most by mail.

### 9.5 Household demographics: *who received it*

| Category | Typical rows |
|---|---|
| **Income** ("By Income Group", "Annual Household Income") | Under $35,000 · $35,000–$64,999 · $65,000–$99,999 · $100,000 or More · DK/RF |
| **Age of head of household** ("By Age Group") | Under 35 · 35–54 · Over 55 (finer bands in older reports) |
| **Education of head of household** | Less than high school · High school graduate · Some college or technical school · College graduate |
| **Home ownership** | Own · Rent |
| **Location** | MSA classification / Urban–Rural; Geographic region |
| **Household size / Number of adults** | 1, 2, 3, 4+ |
| **Employment of head of household** | Employed, retired, etc. |
| **Internet access** ("Type of Access") | Broadband, dial-up, none, etc. |

**DK/RF** = Don't Know / Refused. **"All Households"** is the overall average.

*Why:* mail use depends heavily on life stage and income. Older and higher-income households receive much more mail, and younger households have moved online. These splits help explain *why* totals change, and the tracker can show which groups are shrinking fastest.

### 9.6 Behaviour and attitudes: *what households do*

- **Bill payment method**: by mail, online, automatic deduction, in person, phone. "Shares of Bills Paid by Method" and "Method of Paying Bills".
- **Treatment of advertising**: Usually Read · Read Some · Usually Scan · Usually Don't Read. Also intended response, and response by past relationship with the sender.
- **Internet purchases**: number of online purchases in the past month.
- **Reasons**: why households receive bills by mail, pay by mail, or ship with USPS.

*Why:* these are leading indicators. A shift in how people pay bills shows up later as fewer payment envelopes, and ad reading rates show whether advertisers will keep mailing.

### 9.7 Survey methodology (Appendix B)

Postal quarter, recruitment type, recruitment/retrieval status, strata, and weight construction.

*Why:* these describe how representative the sample is. They are useful for judging data quality, but they are **not** mail trends, so forecasting them has little meaning. They top the "most repeated" list simply because every report prints them.

### 9.8 A note on category names

Categories are matched by their **exact text**. Some editions add punctuation or change capitalisation, for example `Services:` vs. `Services`, `Don't know/No answer` vs. `Don't Know/No Answer`, and `First-Class Ads 1` (with a footnote number). These show up as separate categories in the tracker dropdown. Choose the one with the year range you need.

---

## 10. Known limits

- **Image-only pages aren't extracted:** most of FY2021, and FY2019's A8 trend tables (pages 68–84). This needs OCR, and Tesseract isn't installed.
- **FY2000/FY2001** aren't loaded yet (different caption style).
- **Reworded titles only link where a linked-table rule says so** (section 5.3; the FY2024/FY2025 redesign is covered). Other rewordings, and differently punctuated row groups, still appear as separate titles or categories.
- **Header gaps:** some sub-columns don't inherit their group header. For example, Table 7.1's four "Percent Growth" columns have ambiguous labels.
- **Stray measure:** a title line occasionally ends up in the column path. In FY2016's "First Class Mail Received by Type", the measure is "…| Years 2000 - 2016 (Diary Data)" instead of "Value", so that edition's values sit under a different Column choice than other editions'.
- **Charts/figures** in the PDFs are not extracted, only tables.
- **Forecasts are trend extrapolations**, not causal models. Trust them only as far as the "Past error" and likely range suggest.

---

## 11. Quick reference

| I want to… | Where | Under the hood |
|---|---|---|
| See what's loaded | Report Library → Annual reports; Data versions | `hds_reports`, `get_report_documents`; `data/versions/log.jsonl` |
| See a table exactly as printed | Trends → As printed | `hds_values.raw_text` pivoted by `row_idx` × `col_idx` |
| Follow a table over the years | Trends → Over time | `repository.LINKED` by `title_key` + measure + row, newest edition per `data_year` |
| Spot USPS restatements | Trends → Over time → "Every report's value"; Data Quality → Revisions | Same query without the newest-edition filter; `table_links.revisions` |
| See a curated trend | Dashboard → Topics, then a Topic page | `hds_indicators` → `get_stitched_series` |
| Project a row forward | Trends → Over time with Forecast on; a Topic page's forecast | `get_compare_series` → `forecast.forecast` |
| Rank a category's rows by projected change | Trends → Category tracker | `get_group_series` → `forecast.forecast` + `summarize_trend` per row |
| See what moved most after new data | Trends → Insights; Dashboard → Outlook | `models/insights.py` scan, `data/insights/insights-vNNNN.json.gz` |
| Check where a carried-over value came from | A Topic page's Printed & converted tab; the Values tab's sources | `models/table_links.py` |
| Check extraction problems | Data Quality → Issues | `hds_issues` |
| Check a number against the PDF | Any view's sources ("Open at page N"), or `data/staging/<report>/<table>.csv` | `hds_tables.page_start`; CSVs written by `etl/load_hds.py` |
| Query the data yourself | `duckdb data/versions/<CURRENT>.duckdb` (read-only; never write to the live file) | `SELECT * FROM v_hds_values WHERE title_key = '...'` |
