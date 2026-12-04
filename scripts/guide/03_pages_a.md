# Every page, tab by tab {#part-pages}

<p class="intro">What each page shows, what every tab is for, and exactly what to click. Pages are in sidebar order. Each page's own About tab carries the same steps, kept in step with its controls.</p>

## Dashboard: the home page {#page-dashboard}

**Address:** `/dashboard` (the home page after sign-in) · **Who:** everyone; What if needs an Analyst account or above · **Tabs:** Outlook · Topics · My dashboard · What if · About

The Dashboard answers "where is mail heading?" at a glance, and is the one page every role starts on.

### Outlook (the default tab)

Where every series in every report is heading over the next ten years, if its past pattern continues.

- **What we expect:** a two-to-four-sentence summary at the top, written by the AI model from the projections. Every number in it was checked against the facts before it was shown; if any number didn't match, the page shows a plain summary written by code instead.
- **Coming up** (green) and **In decline** (red): small cards, ranked. Each card shows the history running into the forecast with its shaded likely range, the change by the last year, and how sure the forecast is.
- **Holding steady** and **Too uncertain to call** are folded away. Of 2,499 series called, 1,655 are steady, 305 in decline, 80 coming up and 459 too uncertain, because a projection that could go either way shouldn't be shown as a trend.
- **Click a card** to see it year by year below, with links on to Trends or its Topics graph.
- **"Every table"** looks at every series in every report; pick **"Topics graphs only"** to keep to the curated graphs.

![Dashboard → Outlook: the AI summary (every number checked), then the series coming up and in decline.](screenshots/deck/outlook.png 0,0,1440,1080)


### Topics

Every published Topics graph as a small card, grouped by subject: **23 graphs in 7 topics** (Mail volume, Correspondence, Bills & payments, Advertising, Periodicals, Packages, Households & technology). Each card says what the graph measures, its latest value and how much it has changed since its first year. The links at the top jump to a subject; click a card to open the graph's own page.

![Dashboard → Topics: one card per curated graph, grouped by subject.](screenshots/deck/topics.png 0,0,1440,980)

### My dashboard

The board each person builds for themselves, saved to their own account.

![My dashboard: headline tiles, charts, What changed and Top insights.](screenshots/deck/mine.png 0,0,1440,1100)

- **As of year** (top right): every card redraws as of that year. Each tile says which year its number is from, because reports skip some years.
- **Tiles:** one headline number each: its value, the change since the previous printed year (▲ up, ▼ down; percentage points for shares), the change since the first year, and a small line of its history. A ring shows a share out of 100. Click a tile to open its Topics graph.
- **Charts:** any Topics graph's lines, in the style chosen. Click a class in a mix to pick it out in the other charts.
- **What changed:** three sentences about your headline numbers, worked out in code from the numbers themselves (not by AI).
- **Top insights:** the biggest moves Trends found across every table when the newest data arrived.

**Make it yours:** select **✎ Customise**. **Add a card** opens the picker with every headline number, every Topics graph as a chart, and the lists. On each card, **◀ ▶** move it, the size button cycles its width, **Edit** opens its lines, style and size, and **✕** removes it. **Reset to the default** puts back the starting layout. Select **Done** when finished.

![Customise: the command-hub picker for adding a card, and the move, size, edit and remove controls.](screenshots/deck/customise.png 0,0,1440,1000)

### What if (Analyst accounts and above)

Describe a future in plain words and see every series' path under it.

![What if: a described future, the AI's assumptions as sliders, the series it lifts and lowers most, and the story.](screenshots/deck/whatif.png 0,0,1440,1150)

1. **Describe a future**, for example "What if USPS becomes the main carrier again and people use the internet less?", and select **Build my scenario**.
2. **The AI picks assumptions** about six drivers: home internet, online shopping, e-bills (paying bills electronically), packages by USPS, First-Class Mail and advertising mail. Each is shown as a slider: how far that driver ends above or below its own forecast.
3. **Code cleans them:** only known drivers, sizes within limits.
4. **Move any slider** to change an assumption; nothing else is needed.
5. **Every series moves** by how it has moved with each driver in the past, and the page shows those it lifts and lowers most.
6. **The AI tells the story**, with every number in it checked.
7. **Download** the result as a CSV, or **Keep in My files**.

> What if shows a pattern from the past, not proven cause and effect, and the page says so. The AI never computes the numbers: it only chooses the assumptions and writes the story. One person can ask the AI for 10 scenarios an hour (`AI_WHATIF_PER_HOUR`); the sliders are never limited.

### About

How each tab works, step by step, in numbered, folded sections, plus where the numbers come from. Every page has an About tab like this.

## A Topics graph's page {#page-topic}

**Address:** `/topics/<id>`, for example `/topics/bills-paid-by-method` · **Who:** everyone · **Tabs:** Trend · Numbers & sources · Printed & converted · Forecast working · Write-up & PDF · About this graph

Each curated graph has its own page. The example used throughout this guide is **How bills get paid**: in 2000, 81% of bill payments went by mail; by 2025 it was 14%.

### Trend

- **Lines shown:** starts with every line ticked. Untick lines to compare fewer; the chart, numbers and sources all follow your choice. **Ctrl+K** searches the lines.
- **Show the next 5 years:** extends each line with a forecast: a dashed line, with a shaded band for the range the value is likely to fall in.
- **Chart type:** line, bar, dots, area or step. **Hover** for exact figures.
- **Save to My files** keeps the chart, live and zoomable.
- **The source line** under the chart names the newest report table it uses; **Open at page N** opens it in the viewer.
- **Notes** under the chart point out anything to keep in mind, such as a change in how a question was asked, or a renamed line.

### Numbers & sources

Every value on the chart, one row per year, newest first, with a column per line (printed values only), and **Where this comes from**: every report table that supplied a value, with its pages and links to open or download the report.

![A Topics graph's Numbers & sources tab: the values, then every printed table they came from.](screenshots/deck/tour/topic_numbers.png 0,0,1440,1000)

### Printed & converted

For graphs that reach into the redesigned FY2024 and FY2025 reports: every value drawn beside the number as printed, the table it came from, and how it was carried over (renamed, added up, or divided by the number of households), with the household counts used.

![Printed & converted: each value used, beside the number as printed and how it was carried over.](screenshots/deck/topic_printed.png 0,0,1440,950)

### Forecast working

With the forecast on, one section per line: the formula used, the numbers it was fitted with, the forecast year by year with its likely range, and why that formula was picked over the others (its back-test score against the alternatives). "What the five formulas do" explains each in plain words. With the forecast off, the tab says how to turn it on.

### Write-up & PDF

- **Draft with AI** (Analyst accounts and above) writes a short summary from this page's numbers only. The status next to the button says whether the AI is ready.
- **Edit the summary** or write your own: every number in it is checked against the data as you type, and any that don't match are flagged underneath.
- **Export this page as PDF:** a report of the graph as you've set it up: lines, chart type, forecast and its working, the numbers, the sources and your summary. Leave "Keep a copy in My files" ticked to download it again later.

### About this graph

What this graph measures, why it was chosen, how to read it, its caveats, and where older years were converted, how that was done.

## Trends: the analyst's page {#page-trends}

**Address:** `/trends` · **Who:** Analyst, Reviewer, Administrator, Root · **Tabs:** Insights · All series · Over time · Values · Category tracker · As printed · About

### Insights

Every series of every table, **46,612** of them (every row of every table plus every Topics line), scored each time new data is published, and ranked the way a market reports its biggest movers. The scan runs in the background in about 25 seconds; while a new one is worked out, the previous one stays on screen.

![Trends → Insights: the ticker, the biggest movers as cards, and five summary graphs.](screenshots/deck/insights.png 0,0,1440,1100)

- **Rank by:** the biggest **move** since the previous figure; the biggest **surprise** (how far the newest figure is from what the forecast, fitted to the earlier years, expected); or the biggest change in the **outlook** (how far next year's forecast moved since the last update).
- **Show:** rises, falls or both; every table or only the Topics graphs.
- **Include:** only the newest year's figures (on at first); **flagged changes**, which usually need checking first (a tenfold jump, a count that turned negative, a previous figure close to zero); series that stopped years ago.
- **Look for:** words that must appear in the table, row or column.
- **Below the controls:** the colour key, the ticker and cards for the biggest movers (each card's small graph is its history, the newest point and next year's forecast with its range), then five graphs: biggest rises and falls, how everything moved, which sections of the reports moved, whether the forecast saw each move coming, and the biggest Topics movers.
- **Click** a card or ticker item to open that series on **Over time** (a Topics line opens its graph).
- **Flags** warn: *check the printing*, *small base* (too few respondents to trust a percentage), *stale* (stopped being reported), or *carried over* from an older table.

### All series

Every series the Insights tab found, ranked in one sortable table with the same choices: its table and section, the change, the newest and previous figures, what the forecast expected, next year's forecast and any notes. Select a series to open it.

### Over time

Follow any table's rows across every report that printed it.

![Trends → Over time with the forecast on: printed values solid, forecasts dashed with their 80% range.](screenshots/deck/tour/trends_over_time.png 0,0,1440,1100)

1. **Pick a table** (Ctrl+K to search). The list holds every table with a history: printed in two or more reports, or covering enough years in one. Each says how many reports printed it and whether it can be forecast.
2. **Pick the column** to follow and the **rows**; each row is its own line.
3. **Every report's value:** tick it to add every printing of each year, so you can see where an earlier figure was later changed.
4. **Forecast:** continue each row past the latest year. Choose **Learn from years starting** (to learn only from recent history), the **Formula** (Auto tests every formula on each row's own recent years and uses whichever predicted them best), and **Years ahead** (1 to 10).
5. **Read the big graph:** solid lines are printed values; dashed lines are forecasts, with the 80% likely range shaded; a gap means no report printed that year.
6. **More graphs of the same table** sit underneath as cards: bars for every row and year, every column side by side, shares of a whole, change since the first year, a heat map, one graph per row group, and forecasts of every row. Click a card to bring its graph up into the big view.

### Values

Everything on the chart, as numbers: one line per value with its year, the report it came from and a **Printed on** link to that page; every printed table behind the chart; how many values were used and how many older printings were passed over; and, with the forecast on, each row's forecast with its range, how each formula did when tested, and how each forecast was calculated.

### Category tracker

Rank a whole group of rows by where they're heading. It uses the table and column picked on Over time. Choose a **Category** (one of the table's row groups; every row in it is forecast), a formula and years ahead. **Projected change by row** draws a bar per row: green rises, red falls, grey has too little history. Click a row to open it on Over time with the forecast on.

### As printed

Any table exactly as it was printed, with nothing rounded or corrected: the report, table number, title, units, pages and notes, then the grid. A graphs gallery draws the whole table every way that suits it, and the source line opens the PDF at the page so you can compare cell by cell.

![Trends → As printed: a table exactly as the report printed it, with its source.](screenshots/deck/printed.png 0,0,1440,1000)

## Report Library and the PDF viewer {#page-library}

**Address:** `/library` and `/viewer` · **Who:** everyone (some tabs by role) · **Tabs:** Annual reports · User reports · Awaiting review · Removed · Template · Publish · About

The Report Library holds every annual Household Diary Study report, plus reports people publish themselves. Every source link in the dashboard opens a report here, in the built-in viewer, at the right page.

![The Report Library: the annual reports, each with Open (the viewer) and Download.](screenshots/deck/library.png 0,0,1440,950)

### Annual reports and User reports

- **Annual reports:** the study's PDFs. Each line has **Open** (the dashboard's viewer) and **Download**.
- **User reports:** reports people have published, marked **★ Unreviewed** until a reviewer reads one. Click a report to see its title, summary, who published it and when, whether it's been reviewed, topic, data year, pages and file. The buttons depend on your account: **Mark as reviewed** (reviewers), **Remove from the library** (its author, administrators and root: type why; it's hidden, not deleted), **Extract its tables into the data** (accounts that can propose changes), and **Delete permanently** (administrators and root).

### Awaiting review (reviewers) and Removed (administrators)

- **Awaiting review:** every report still marked ★, with a count on the tab. Read it, then mark it reviewed.
- **Removed:** reports taken out of the library, with the reason. Put one back, or delete it permanently.
- **For root:** the Annual reports tab also offers **Add an annual report** (drop the PDF, give its edition id, fiscal year and title) and **Extract tables from an annual report**.

### Template

Help for writing future reports so their tables read cleanly:

- **Download** the Word report template or the Excel tables template, and a worked example.
- **The ten rules** every table should follow (a caption above each table, units under it, borders on every cell, one header row of years, and so on), in the same terms the extraction uses.
- **Check a PDF:** pick one of your PDFs in My files, or upload one, and press **Check it**. A minute or so later you get a verdict, every table found (number, title, page, rows, values, units) and a plain-language list of what to fix. Nothing is saved or published.

![Template: the ten rules, the templates, and Check a PDF.](screenshots/deck/tour/library_template.png 0,0,1440,1000)

### Publish

Choose **A PDF from My files** or **Upload a PDF**, fill in the title (and optionally topic, summary and data year), and press **Publish to the Report Library**. It appears in User reports straight away, marked ★ Unreviewed, and reviewers get an alert in their top bar. Publishing changes no data, so it isn't reviewed; bringing its tables into the data always is.

### Bringing a report's tables into the data

**Extract its tables into the data** runs the same extraction pipeline used on the annual reports: it reads every captioned table in the PDF with the page it's on, stores the extraction with a SHA-256 fingerprint, and turns it into a **draft** change request. Nothing changes until that request is submitted and a reviewer who isn't the author approves it.

### The PDF viewer

Every source link opens the report in the dashboard's own viewer, in the same tab, at the page: **Back** returns you to where you were, and **Full screen** fills the screen. The viewer is PDF.js, hosted inside the dashboard with PDF scripting switched off; spreadsheets get a preview. The server finds each report PDF by the file name recorded at extraction, so a browser can never ask for an arbitrary file.

![The viewer open at the FY2023 report, page 82: Table A8-6, bills paid by method.](screenshots/deck/viewer.png 0,0,1440,900)

## The AI assistant and the Ask AI pop-up {#page-ai}

**Address:** `/assistant`, and the **Ask AI** button on every page · **Who:** the full assistant: Analyst, Reviewer, Administrator, Root; **Explain** (no tools): everyone

### The Ask AI pop-up

Press **Ask AI** at the bottom right of any page. The pop-up knows which page, tab and table you have open, so you can ask "what does this show?" or "how has this changed since 2010?" without explaining where you are.

![The pop-up answering a question about the page; Printed in links under the answer open each number's page.](screenshots/deck/aio_answer.png 0,0,1440,1212)

- **Answers stream in** as they're written. Each step the assistant takes (a tool call) shows as a line you can read.
- **Printed in** links under an answer open the exact page each number came from.
- **Stop** ends a run; **👍 / 👎** rate an answer (the rating is logged, never the answer's text).
- **Prepared changes** appear as cards with **Save** (draft) and **Submit** buttons. Nothing is created until you press one.

### The AI assistant page

The same conversation, full size, with room for attachments: attach CSV, text or Excel files (.csv, .txt, .tsv, .xlsx, .xlsm) and ask about them. It can do what an analyst can, with **33 tools**: find and read tables, chart, forecast, calculate, read the reports, build PDF reports, save to My files, and prepare data changes.

![The AI assistant page: the same chat as the pop-up, full size.](screenshots/deck/assistant.png 0,0,1440,900)

### Explain (viewers)

Viewers get **Explain**: the pop-up on a Topics graph's page, the Dashboard's Outlook, Topics and My dashboard tabs, or a report page in the viewer answers questions about what's on screen, from what the server reads for it. It has **no tools at all**, and an explain-only account may ask 20 questions an hour.

![Explain, as a viewer sees it: answers about the graph on screen, with no tools.](screenshots/deck/explain.png 0,0,1440,1009)

### The two rules you can rely on

1. **Every number it gives must match what its tools returned**, checked in code before you see it. If a number can't be checked after one retry, the answer is shown with a warning listing it.
2. **It never changes anything by itself.** It prepares a card; you press Save or Submit. It has no tool to approve, reject, publish or roll back, so no wording can make it do those, whatever your role.

### Tips for good answers

- **Name the table or graph** if you know it ("Table E.1", "How bills get paid"), or open it first and ask from its page.
- **Ask for the source** ("which page is that on?"): tools that read published values return the year, row and printed page.
- **Ask it to calculate** percent changes and differences: it uses a calculator tool rather than doing arithmetic in its head.
- **Be explicit about changes:** "draft a correction to Table 1.1, 2024, First-Class Mail, to 44.4; don't submit it". Changes need words in your own message, and negations are understood.
- **One task at a time:** you can have 2 assistant tasks running at once (`AI_MAX_RUNS_PER_USER`).
- **The conversation lives in your browser tab** and is cleared at sign-out, for privacy.
