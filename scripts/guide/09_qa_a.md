# Questions and answers {#part-qa}

<p class="intro">Hundreds of questions people ask about ChallengeX Analytics, from first-time users, analysts, administrators, judges and developers, with straight answers. They're grouped by subject; the contents and the PDF's bookmarks jump to each group.</p>

## About the project {#qa-project}

?? What is ChallengeX Analytics, in one sentence?
A web dashboard that pulls every table out of forty years of the USPS Household Diary Study reports, checks it, joins the years together, and lets anyone explore, forecast and question it, with every number traceable to the page it was printed on.

?? What problem does it solve?
The Household Diary Study's results only existed as thick PDF reports. Answering "how has bill paying changed since 2000?" meant opening a dozen PDFs and hoping the tables lined up, through restated years, renamed categories and a redesign. The dashboard does that joining once, correctly, and shows its sources.

?? Who is it for?
People who plan postal operations or study mail use: analysts who work with the numbers, managers who want the headline trends, reviewers who check changes, and administrators who run it. Viewers can read everything without being able to change anything.

?? Who built it?
Seth Weese of team Code Indigo, for George Mason University's Challenge X program, with Jay Lee as mentor, using Claude Code as an AI pair programmer.

?? How long did it take?
About six weeks, from the first extraction on 17 October 2026 to the governed, AI-assisted dashboard of late November, with a final audit in early December.

?? What are the three big ideas?
Extract every table with its raw text; explain it through Topics, trends, forecasts and AI, always with sources; and govern every change through review, versions and a tamper-evident log.

?? Is this an official USPS product?
No. The source figures are the Postal Service's own published numbers, but the dashboard, its curated graphs, its forecasts and its seal are not official. The seal is an original design, not the USPS logo.

?? Why the 1930s post-office lobby look?
Because the subject is the mail, and a conventional dark dashboard "could be any dashboard". Marble, brass and navy give it a sense of place, while charts sit on frosted glass cards so they stay readable.

?? What's the single most important feature?
Traceability: every number from the tables links to the report page it was printed on, and every number the AI writes is checked against the data before it's shown. That's what makes the rest trustworthy.

?? What does "ChallengeX" refer to?
The George Mason University Challenge X program the project was built for. "Code Indigo" is the team's name.

?? Is the code available?
Yes, at `github.com/sweese04/USPS_Dashboard`, with its README and the development, AI and security guides.

?? What's the most impressive number?
Perhaps 94.3%: of 206,297 pairs of the same cell printed in two different editions, 194,441 match exactly, which is how the extraction proves itself with no answer key.

## The Household Diary Study data {#qa-data}

?? What is the Household Diary Study?
A survey the Postal Service has run every year since 1987. A national sample of households is interviewed and keeps a diary of every piece of mail sent and received; USPS weights the sample to represent all American households and publishes the results as an annual report.

?? Where does the data come from?
The HDS annual reports themselves: 23 reports from FY2002 to FY2025, plus U.S. Census household counts (table HH-1) where a report doesn't print one.

?? Does it contain personal data about households?
No. The reports publish aggregate, weighted results only. There are no household records in the data, so the privacy questions are about the staff who use the dashboard, not the survey.

?? Why do the years run from 1987 when the first report is FY2002?
Each report reprints earlier years for comparison. The FY2002 and later reports carry values back to 1987, so the data describes 1987 to 2025.

?? Why 23 reports and not 25?
FY2000 and FY2001 are held back on purpose: those PDFs are scanned images with no text layer, so reading them needs OCR, which is on the roadmap. FY2004 and FY2011 aren't in the set of reports the project has.

?? Why are there two reports for FY2012?
USPS published two separate reports for that fiscal year, and both were extracted.

?? How big is the data?
6,126 PDF pages, 3,963 tables, 332,000 printed cells, 325,596 of them numbers, describing 1987 to 2025. The database file is about 17.5 MB.

?? What's in a typical table?
Mail volumes by class or purpose, shares of households doing something (paying bills online, shopping online), payment methods, advertising responses, periodicals, packages, and household characteristics such as income and internet access, usually broken down by year and by groups of households.

?? Why do some years look thin?
Reports skip some tables in some years, FY2021's PDF is mostly charts printed as pictures, and FY2004 and FY2011 aren't in the set. Later reports reprint some of the missing years.

?? What units are the numbers in?
Whatever the report printed: millions or billions of pieces, pieces per household per week, percentages, dollars. The unit is stored with each value, and FY2024's switch to billions of pieces is handled by linked tables.

?? What's "a series"?
One measure of one row of one table, followed over time: for example, the "Mail" row of the bills-by-method table, as a percentage, year by year. The dashboard has 46,612 of them.

?? What does "data year" mean, versus "report year"?
The data year is the year a value describes; the report year is the edition that printed it. The FY2023 report prints values for 2010 to 2023, and each carries its own data year.

?? Are charts in the reports extracted?
No, only ruled tables. Charts printed as pictures would need their values estimated from the image, which the project deliberately doesn't do.

## Extracting the PDFs {#qa-extraction}

?? How were the tables extracted?
In seven steps: a pre-scan finds every caption and sideways page (pypdfium2); pdfplumber traces each table's ruled lines; each grid takes the caption above it in its own column; the grid is cleaned (slivers, merged cells, indents, continuations); headers are normalised (year columns become data years); values are parsed with the raw text kept; and everything is loaded into DuckDB atomically, with every problem logged.

?? Why not just use a PDF-to-Excel converter?
Generic converters don't know a caption belongs to a grid, that two tables can share a page, that a landscape page is rotated, or that a column heading is a year. They also don't keep the raw text or log what they couldn't read. The project needed all of that to prove the numbers right.

?? What was the hardest part?
The pages that break the rules: sideways pages, table rules that miss each other by 0.00001 pt, two tables side by side, shading that leaves zero-width columns, tables continued across pages, and titles that contain changing years.

?? What does "rules 0.00001 pt apart" mean?
Some editions draw table lines that don't quite meet: invisible to the eye, but the cells never close, so the table falls apart in software. Nearby lines are snapped together.

?? How are two tables on one page told apart?
A caption may only claim a grid beneath it, within its own horizontal span. A naive approach gives both grids the nearest caption.

?? What happens to a table continued across pages?
It's joined to the part with the caption, and logged as a "continuation" issue so it's visible: 700 of them.

?? How are numbers parsed?
"1,277" becomes 1277; "11%" becomes 11 with unit %; "N/A" or "--" become empty. The text exactly as printed is always kept beside the parsed number.

?? Why keep the raw text?
So every parsing bug is findable and every number is checkable. If "47%" is stored next to 47, anyone can see the parse was right.

?? Can the dashboard still read new PDF reports?
Yes. Publish the PDF to the Report Library, then "Extract its tables into the data": the same pipeline reads it, stores the extraction with a SHA-256 fingerprint, and makes a draft change request a reviewer must approve.

?? Then why is the extraction script "retired"?
The original command-line loader refuses to run once version history exists, because reloading the base file would bypass review. The pipeline lives on inside the dashboard, where its output is a reviewed request.

?? How should a future report be written so it extracts cleanly?
Use the Report Library's Template tab: ten rules (a caption above each table, units under it, borders on every cell, one header row of years…), Word and Excel templates, a worked example, and Check a PDF, which does a dry run and explains any problem in plain language.

?? What's an "uncaptioned grid"?
A ruled grid with no "Table …" caption above it: 308 of them. They're logged rather than guessed at, since without a caption the table can't be named or followed across editions.

?? Were the split tables a problem?
Yes: a table printed in two halves side by side, or stacked across a page break, came out as separate tables. Data version 2 merged 585 of them (494 side by side, 91 stacked), removing 687 duplicate pieces and taking the count from 4,650 to 3,963 tables, with all 332,000 cells unchanged.

## Accuracy and trust {#qa-accuracy}

?? How do you know the numbers are right?
The data checks itself. Many cells are printed in more than one edition; of 206,297 such pairs, 194,441 (94.3%) match exactly. Spot checks of the rest found genuine USPS restatements, not extraction errors.

?? What about the other 5.7%?
Those are mostly real revisions by USPS, such as FY2018 revising a 2001 share from 32% to 34%. They're listed on Data Quality → Revisions, with both numbers and their pages.

?? How many errors are there?
1,045 issues are logged in the open. Most are informational (700 joined continuations, 308 uncaptioned grids); only 29 are cells that genuinely couldn't be read.

?? Can I check a number myself?
Yes, always. Every chart, table, card and AI answer shows where its numbers were printed; one click opens the report at that page in the dashboard's viewer.

?? What if I find a mistake?
Open the source page and compare. If the dashboard differs from the print, propose a fix with Add data → Correct cells; a reviewer approves it, and the old value is kept in the history.

?? Does the dashboard ever fill in a missing value?
No. A value that can't be read is logged as an issue, never filled in. Charts printed as pictures are left out rather than estimated.

?? Are values ever rounded or "cleaned"?
Never in storage: the printed text and the parsed number are both kept. Trends → As printed shows any table exactly as printed.

?? How do I know which edition a number came from?
Its source line names the report, table and page. Where editions disagree, the newest is used, and Data Quality → Revisions shows every change.

?? Could the extraction have silently dropped a table?
Every table caption in each loaded report's text layer was extracted, and a caption without a grid is logged as an issue (4 of them, often a chart printed as a picture).

?? Why trust the Topics graphs?
Each was checked by hand year by year against the printed tables, caveats are shown wherever a definition changes, and every value's page is on the graph's Numbers & sources tab.

## Restatements, renamings and linked tables {#qa-linked}

?? What's a restatement?
USPS revising an earlier year's number in a later report as its methods improve. The year 2000's First-Class bills received were printed as 12,618 million (FY2010), 13,287 million (FY2016) and 12,465 million (FY2018).

?? Which value does the dashboard show when editions disagree?
The newest edition's, everywhere, with the change flagged. Every edition's value is kept, and Trends → Over time's "Every report's value" shows them all.

?? Why not average the editions?
Because the newest printing reflects USPS's latest method; an average would be a number nobody printed. Keeping all of them and showing the newest is both honest and checkable.

?? How does a renamed category stay one line?
A Topics line lists every name it has gone by, and stitching joins them: "Standard Mail" (to FY2012) and "Marketing Mail" (from FY2013) become one line, with a caveat where the name changes.

?? What changed in the FY2024 report?
It counts mail in billions of pieces instead of pieces per household per week, renames things, and merges some categories; FY2025 retitled tables. Without help, every long-term trend would break at 2024.

?? How do linked tables fix that?
167 explicit links carry the older series into the new layout: weekly per-household figures × 52 × the number of households ÷ 10⁹, renamed rows carried over as they are, and merged categories summed.

?? Where do the household counts come from?
From the reports where they print one, otherwise from the U.S. Census Bureau's households table (HH-1).

?? Are converted values stored in the database?
No. Links are worked out in memory for each data version and never written to the database, so the printed tables stay exactly as printed.

?? How can I tell a value was converted?
Any view showing a carried-over value says so with a warning, and the Topics graph's Printed & converted tab shows each value beside the number as printed and the conversion used. A converted value always points at the page of the older table it came from.

?? What's a `title_key`?
A normalised table title (lower-cased, years and punctuation removed) that follows one table across editions even as its printed title and number change: "Total Mail Volume: FY 2021, 2022, and 2023" matches its other editions.

## Topics graphs {#qa-topics}

?? What are Topics graphs?
23 curated graphs in 7 topics (Mail volume, Correspondence, Bills & payments, Advertising, Periodicals, Packages, Households & technology), each following one measure through every edition of the report.

?? How were the 23 chosen?
For the questions people most often ask about household mail and for having long, joinable histories. `docs/table_inventory.md` ranks every table title by the years it covers, for choosing future graphs.

?? Is a Topics graph a picture?
No, a definition: it records which tables, measures and rows its lines come from. A published graph picks up new data automatically when a new version is published.

?? Can I add a Topics graph?
Analysts can: Make a graph → A published table → Propose as a Topics graph. A reviewer approves it before it appears for everyone. The assistant can prepare one too.

?? Can I edit a published graph?
Not in place. A wrong number is corrected in Add data; a graph that's no longer wanted is retired with "Propose retiring this graph" on its page; a new version is proposed as a new graph.

?? Why do some lines stop before 2025?
Where a table changed so much in the FY2024 or FY2025 redesign that it can't be joined honestly, the line stops where the definition changes, with a note, rather than joining unlike things. Linked tables carry many of them through.

?? What do the caveats under a chart mean?
Something to keep in mind when reading it: a renaming, a change in how a question was asked, a unit conversion, or a year the reports don't print.

?? What's on a Topics graph's page?
Six tabs: Trend, Numbers & sources, Printed & converted, Forecast working, Write-up & PDF, and About this graph.

## Forecasts {#qa-forecasts}

?? How are forecasts made?
Five simple formulas (linear trend, compound growth, damped trend, recent average, last value) compete on each series' own history. The one that best predicted the series' hidden recent years wins.

?? What's a back-test?
Hiding the last quarter of a series' years (at least 1, at most 6), fitting each formula on the rest, and scoring how well it predicts the hidden years by mean absolute error. The winner is then refitted on every year.

?? Why not machine learning?
The series are short (often 4 to 24 yearly points, with gaps). That's far too little to train a complex model without overfitting. Simple formulas that prove themselves on each series' own past are more defensible and fully explainable.

?? What does the 80% likely range mean?
A band based on how far the formula's one-year-ahead forecasts have missed on that series: forecast ± 1.28 × the typical miss × √(years ahead). It assumes roughly normal errors, so treat it as a guide, not a guarantee.

?? How accurate are the forecasts?
Each one shows its own back-test score on the Forecast working tab. For bills paid by mail, compound growth missed by about 2.9 points on average over six hidden years, against 3.3 for the damped trend and 8.2 for a straight line.

?? Could it have predicted the pandemic?
No. These formulas continue past patterns; they can't foresee new events, and every forecast page says so.

?? Why does the forecast start at 2026 even for a line that ends in 2023?
Forecasts start after the latest year in the whole database, so no reported year is ever replaced by a guess. A line that stops earlier is carried across the gap with a wider range.

?? Can a forecast go below zero or above 100%?
No. Shares are clipped to 0–100 and never-negative series stay at 0 or above.

?? Do forecasts need retraining when new data arrives?
No. Every forecast is refitted each time it's drawn, so a newly published year moves forecasts forward with no extra step.

?? Can I choose the formula?
Yes, on Trends → Over time and the Category tracker: Auto (the default) or any one formula for every row, plus "Learn from years starting" to fit only recent history.

?? How far ahead can I forecast?
Pages offer 1 to 10 years; the server caps the horizon at 20 whatever the browser sends.

?? Could a forecast be mistaken for an official USPS figure?
That's a real risk, which is why forecasts are off by default on topic pages, drawn dashed with a shaded band, labelled, and shown with a caveat.

?? Why are there fewer than 4 years for some series, and no forecast?
Some rows were printed only once or twice. With fewer than 4 known years, there's no forecast, and the page says why.

## Insights, Outlook and What if {#qa-insights}

?? What is Insights?
Trends' first tab: every series in every table (46,612 of them) scored after each data version, and ranked like a stock market's biggest movers.

?? What are move, surprise, outlook and revision?
Move: the change since the previous figure. Surprise: how far the latest value landed from what the forecast expected. Outlook: where the forecast says it's heading. Revision: how much that outlook changed since the last data version.

?? How long does the scan take?
About 25 seconds, in the background, once per data version. While a new scan runs, the previous results stay on screen.

?? What do the flags mean?
"Check the printing": a tenfold jump, a count that turned negative, or a previous figure near zero, which usually means checking the page first. "Small base": too few respondents to trust a percentage. "Stale": the series stopped being reported. "Carried over": the value came from an older table via a link.

?? What is the Outlook?
The Dashboard's default tab: every series' ten-year projection, classed by code as coming up, in decline, holding steady or too uncertain to call, ranked, with a short AI summary.

?? Why is a series "too uncertain to call"?
Because its likely range is so wide the projection could go either way. Showing it as a trend would be misleading, so 459 series are set aside.

?? Who writes the Outlook summary, and can it be wrong?
The AI writes it once per scan from a facts sheet. Every number must be in the facts; if any isn't, the page shows a plain summary written by code instead. It checks numbers, not interpretation.

?? What is What if?
A Dashboard tab where you describe a future in plain words; the AI turns it into assumptions about six drivers; code recalculates every series' ten-year path from how it has moved with those drivers in the past; and the AI tells the story, with its numbers checked.

?? What are the six drivers?
Home internet, online shopping, paying bills electronically (e-bills), packages carried by USPS, First-Class Mail, and advertising mail.

?? Does What if prove cause and effect?
No. It applies past patterns: how each series has moved alongside each driver. The page says plainly that this is a pattern, not proven cause and effect.

?? Can the AI make What if produce whatever numbers it wants?
No. The AI only proposes assumptions, which code cleans (known drivers only, sizes within limits); code computes every number; you can move every slider; and the story's numbers are checked.

?? Is What if limited?
Each person can ask the AI for 10 scenarios an hour (`AI_WHATIF_PER_HOUR`); moving the sliders is never limited. It needs an Analyst account or above.

## Using the dashboard {#qa-using}

?? Where do I start?
The Dashboard, which opens on Outlook. Then the Topics tab for the curated graphs; click any card for its own page.

?? I'm a viewer. What can I do?
Read the Dashboard's Outlook, Topics and My dashboard, every Topics graph's page, the Report Library and viewer, build PDF reports (without AI write-ups), keep My files, see Data versions, and ask the Explain pop-up about what's on screen.

?? How do I find a specific table?
Trends → Over time or As printed, then the table picker; press Ctrl+K to search by number or words. Or ask the assistant: "find Table A8-6 in FY2023".

?? What does Ctrl+K do?
Opens the search overlay (the command hub) on a picker, to find a table, graph or row among thousands by typing.

?? Can I see a table exactly as printed?
Yes: Trends → As printed, with the source line to open the PDF at the page.

?? How do I compare different editions of the same number?
Trends → Over time, tick "Every report's value". Data Quality → Revisions lists every restated year.

?? How do I build my own dashboard?
Dashboard → My dashboard → ✎ Customise. Add tiles, charts of any Topics graph, risers and fallers, What changed and Top insights; move, resize, edit or remove them. It's saved to your account only.

?? Can I see the board as of an earlier year?
Yes, with "As of year" at the top right of My dashboard. Every card redraws as of that year.

?? Does anyone else see my dashboard?
No. Layouts are stored per account, keyed by your signed-in identity, never by anything the browser says.

?? Why don't I see some pages?
Your role doesn't include them. The sidebar shows only pages your account can open, and the server refuses the rest anyway. Ask an administrator if you need more access.

?? What's the version chip in the top bar?
"Data v0002" (or later) is the published data version you're looking at. Click it for the history. When a new version is published, a banner offers Refresh now.

?? Can I download the numbers?
PDF reports include the numbers behind each chart; What if results download as CSV; the activity log exports as CSV; tables are visible on the page with their sources. A general CSV export of every chart isn't built yet.

?? Does it work on a phone or tablet?
Layouts adapt, but it was designed for a desktop screen.

?? Is it accessible?
Reduced-motion settings are respected and the chart colours were checked for colour-blind readers, but it hasn't been formally tested against WCAG or Section 508.

?? How do I open the PDF a number came from?
Press "Open at page N" (or a "Printed in" link) under the chart or answer. The report opens in the dashboard's viewer, in the same tab, at the page; Back returns you.

?? What's the About tab on every page?
Numbered, folded steps on how to use that page: what to click and what you get. It's kept in step with the page's controls.

## Reports, My files and the Report Library {#qa-keeping}

?? How do I make a PDF report?
Reports: untick the graphs you don't need, type a title, choose extras (forecasts, numbers tables, forecast appendix, AI write-ups), pick a chart type, and Build PDF. A copy is kept in My files.

?? How long does a report take?
A few seconds without AI (21 graphs in about 2.6 s). With AI write-ups on a local model, each graph is written in turn, which can take several minutes.

?? What if the AI write-up gets a number wrong?
Any number in a write-up that can't be matched to the data is highlighted in the PDF, and on a topic page it's flagged under the text box as you type.

?? What is My files?
Each person's private, Drive-style storage: folders, PDF reports, saved charts, graph drafts and spreadsheets. 500 MB per person, 25 MB per file.

?? Can an administrator read my files?
Not while your account exists: every My files call checks the owner on the server. If your account is deleted, your files move to the GraveYard, where administrators and root can review them (logged), so nothing is lost when someone leaves.

?? Can I save to Google Drive?
When Google is set up, yes: connect once on My files' Google Drive tab, then "Save to Google Drive" appears next to Download. The dashboard can see only the files it saves there.

?? What's the Report Library?
Every annual HDS report, plus reports people publish themselves, with an in-dashboard viewer. Every source link in the dashboard opens here.

?? Can anyone publish a report?
Yes, any account can publish a PDF to User reports. It's visible straight away, marked ★ Unreviewed until a reviewer reads it. Publishing changes no data, so it isn't held back; bringing its tables into the data is always a reviewed request.

?? Can a published report be removed?
Its author, administrators and root can remove it (hidden, with the reason kept); administrators and root can restore or delete it permanently.

?? Who can add an annual report?
Root only, on the Annual reports tab: drop the PDF, give its edition id, fiscal year and title.

?? What is the GraveYard?
A locked system account that holds a deleted account's files, a folder per account, until an administrator reviews and deletes them. Only administrators and root reach it, and every open and delete is logged.
