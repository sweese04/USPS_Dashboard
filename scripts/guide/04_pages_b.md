## My files {#page-files}

**Address:** `/files` · **Who:** everyone · **Tabs:** Files · Google Drive (when set up) · About

Each person's private, Drive-style storage. Nobody else can open your files, and that's checked on the server on every call, not just hidden in the interface.

![My files: folders and files, with the kinds along the top.](screenshots/deck/files.png 0,0,1440,900)

| Kind | Where it comes from | What opening it does |
|---|---|---|
| **Folder** | New folder (nest up to 8 deep) | Shows what's inside |
| **Report (PDF)** | Reports, a topic page's Export, uploads | Open in the viewer, or **Publish to the Report Library** |
| **Chart** | Save to My files beside any chart | The chart itself, live and zoomable, as saved |
| **Graph draft** | The old Graph builder | Kept to rename, move or delete |
| **Spreadsheet** | Uploads, and What if's Keep in My files (a CSV of the scenario) | Preview in the viewer, or **Open in Add data** (Analyst+) |

- **Find files:** *Folders* shows one folder at a time (the path above the list goes back up); *Reports*, *Charts*, *Graph drafts* and *Spreadsheets* list every file of that kind, wherever it's filed.
- **Add files:** **New folder**, or **⤒ Upload** CSV, Excel and PDF files (several at once).
- **Download, rename, move or delete:** open a file and use the buttons underneath. Deleting a folder deletes everything inside it.
- **Space:** 500 MB per person by default (`LIBRARY_QUOTA_MB`), 25 MB per file.
- **Google Drive** (when set up): connect once on the Google Drive tab, and **Save to Google Drive** appears beside Download. The dashboard can see only the files it saves there (`drive.file` scope).
- **When an account is deleted**, its files move to the locked **GraveYard** for an administrator to review, rather than being destroyed.

## Reports: printable PDF reports {#page-reports}

**Address:** `/reports` · **Who:** everyone (AI write-ups need an Analyst account or above) · **Tabs:** Build a report · About

![Reports: pick the graphs, title the report, choose the extras, build the PDF.](screenshots/deck/reports.png 0,0,1440,900)

1. **Pick the graphs:** every published Topics graph is listed by topic, all ticked. Untick the ones you don't want; each graph left ticked becomes one section, in Topics order.
2. **Title:** printed on the cover.
3. **Also include:** five-year forecasts on every chart; an appendix showing how each forecast was calculated; a table of the numbers behind each chart; AI write-ups for each graph plus an executive summary (Analyst+).
4. **Chart type:** line, bar, dots, area or step for every chart.
5. **Keep a copy in My files** (ticked by default).
6. **Press ⤓ Build PDF.** It downloads when ready: a few seconds without AI (21 graphs in about 2.6 s); with write-ups, each graph is written in turn, which can take several minutes on a local model.

**What's in the PDF:** a cover and contents page; one section per graph with its chart, what it measures, notes to keep in mind, and the report tables and pages its numbers came from; with AI, a summary per section and an executive summary at the front, where any number that couldn't be matched to the data is highlighted; and the extras you ticked.

## Data Quality {#page-quality}

**Address:** `/quality` · **Who:** Analyst, Reviewer, Administrator, Root · **Tabs:** Issues · Revisions · Issue types · About

Data Quality shows, in the open, everything the extraction couldn't do cleanly. Nothing is guessed silently.

![Data Quality → Issues: each issue with its report, table, page and kind.](screenshots/deck/tour/quality_issues.png 0,95,1440,900)

### Issues

One line per issue: the report and table, the page, the kind of issue and a short description, with a link to open the report at that page. The box above the list holds the kinds being shown; it starts with the kinds most likely to affect a number. Click it to add a kind, click a kind's × to remove it, or empty it to list everything.

| Kind | Count | What it means |
|---|---:|---|
| Continuation | 700 | A table continued across pages, joined to its captioned part (informational) |
| Uncaptioned grid | 308 | A ruled grid with no table caption above it |
| Cell | 29 | A cell whose value couldn't be read |
| Caption without table | 4 | A caption with no grid under it (often a chart printed as a picture) |
| No values | 4 | A table with no numbers in it |
| **Total** | **1,045** | |

### Revisions

Every year where a newer report printed a different number from an older one. The newest number is the one the dashboard uses everywhere. It starts on the changes the two newest reports made; pick other reports under **Changed by**, or empty the box for every report. Rounding-sized changes (19 against 20) are hidden unless you tick the box. Each line gives the table, row, column and year, both numbers with their report, table and page link, and, for numbers carried over from an older table in the FY2024/FY2025 redesign, how that was done.

![Data Quality → Revisions: where a later report restated an earlier year.](screenshots/deck/revisions.png 0,0,1440,900)

### Issue types

How many issues of each kind were found across all the reports, and what each kind means.

### When you find a real error

Open the report at the page and compare. If the dashboard's number is wrong, propose a fix with **Add data → Correct cells**; a reviewer approves it before it's published.

## Requests: the review queue {#page-requests}

**Address:** `/requests` · **Who:** Analyst, Reviewer, Root · **Tabs:** To review · My requests · All requests · About

Every change to the data is a request, like a pull request in software. This page is where they're read, decided and tracked.

![A request opened for review: what would change, with a preview, and the automatic checks.](screenshots/deck/request_review.png 0,0,1440,1107)

- **To review** (reviewers): requests submitted by other people, waiting for a decision; the tab shows how many.
- **My requests:** everything you've written, drafts included.
- **All requests:** everyone's, past and present.
- **Open a request** to see its number, title, status, author, when it was submitted, the author's message, the reviewer and comment once decided, **What would change** (each change with a preview: a new table's cells, a graph drawn on current data, or a report's tables with links to their pages), and **Automatic checks** (problems that block approval are marked "must fix"; others are "worth checking").
- **On your own request:** **Submit for review** (a draft), **Withdraw to draft** (while it's waiting), **Delete** (a draft or a rejected request). To change what a request does, make the change again.
- **On someone else's** (reviewers): **Approve and publish** (published as a new data version straight away, for everyone; a comment is optional) or **Reject** (a review comment saying what to fix is required). You can't review your own request; only root may, for one-person installs, and that's logged.
- **Where requests come from:** Add data, Make a graph, the AI assistant's prepared changes, Report Library extractions, and "Propose retiring this graph" on a topic page.

### The life of a request

| Status | How it gets there |
|---|---|
| Draft | Saved by its author (or prepared by the assistant and saved with the author's button) |
| Submitted | The author pressed Submit; automatic checks run |
| Published | A reviewer who isn't the author approved it; a new data version went live |
| Rejected | A reviewer rejected it, with a reason; the author can fix and resubmit as a new request |

A draft can be submitted or deleted; a submitted request can be withdrawn to draft.

## Make a graph {#page-builder}

**Address:** `/builder` · **Who:** Analyst, Reviewer, Root · **Tabs:** Make a graph · About

The quickest way to a chart. You give it the data; it draws every graph that suits it.

![Make a graph: every suitable graph drawn at once, the most useful one big, with Let the AI pick.](screenshots/deck/make_graph.png 0,0,1440,1100)

1. **Give it the data:** choose **My own data** and paste a table (from a spreadsheet, a CSV or a printed page) or drop a spreadsheet; or choose **A published table** and pick one. It reads the rows, columns and years itself.
2. **See the graphs:** every graph that suits the data is drawn straight away, the most useful one big and the others as cards. Click a card to bring it up. You don't build anything line by line.
3. **Let the AI pick** (optional): say what you want to show; the AI chooses the graph that shows it best and writes a title and two sentences about it.
4. **Keep it or publish it:** **Save to My files** keeps the big graph for you alone. For a published table, **Propose as a Topics graph** drafts a change request (pick the column and rows that become its lines); a reviewer approves it before it appears on the Dashboard. To publish your own data, propose it in Add data first.

Published graphs aren't edited in place: a wrong number is corrected in Add data, and a graph that's no longer wanted is retired with **Propose retiring this graph** on its own page.

## Add data {#page-add-data}

**Address:** `/add-data` · **Who:** Analyst, Reviewer, Root · **Tabs:** 1 Source · 2 Data · 3 Details & matches · 4 Check & submit · About

Four numbered steps take a table from a file, a paste or a blank grid to a request for review. Use the tabs, or **‹ Back** and **Next**; your work stays as you move between them.

![Add data: a pasted table read into an editable grid.](screenshots/deck/tour/add_data.png 0,0,1440,900)

### Step 1, Source: choose how the data comes in

| Button | What it does |
|---|---|
| **Upload a file** | Drop a CSV or Excel file (up to 20 MB), pick the sheet, press **Read the sheet**. For a messy sheet, **Scan with AI** lays out the tables it finds; any value it returns that isn't on the sheet is flagged |
| **Paste a table** | Paste cells from a spreadsheet or document, press **Read the table** (or Scan with AI) |
| **Add a year to a table** | Pick a published table and the new year; **Set up the grid** gives its rows and columns, empty, to fill in |
| **Build a new table** | Type the column headings and how many rows |
| **Correct cells** | Pick a published table and type the right number into each cell to fix; only changed cells go into the request (the old values are kept) |

The reader finds the title and units lines, notes, up to three header rows, label columns and group rows by itself. A column heading ending in a year files its values under that year.

### Step 2, Data: check and edit the grid

Click any cell to type over it; click a column heading to rename it (end it with the year, e.g. "Received | 2025", to file its values under that year); add rows and columns; **×** deletes a row. Check every value against the original.

### Step 3, Details & matches

Give the **edition** and **edition year**, **table number**, **title**, **units** and **notes/source**. **Matches** lists published tables that look like your data (scored 60% on title similarity and 40% on shared row names). Pick one, then **Use this table's title and number** so your years join that table's lines, and **Rename rows to match** if your row names are spelled differently.

### Step 4, Check & submit

**Run the checks**, then give the request a title and a message for the reviewer (say which report and page the numbers came from), and press **Submit for review**, or **Save draft** to finish later.

| Check | Severity |
|---|---|
| Missing title, number or edition; table id already taken; no numbers | Must fix (blocks submission) |
| Text where a number belongs | Worth checking |
| A percentage outside 0 to 100 | Worth checking |
| A value more than 3× above or below the last published value | Worth checking |
| A year already published (the newer edition will replace it on charts) | Worth checking |
| A title that doesn't continue any published table | Worth checking |

Once approved, a new latest year moves forecasts forward by itself: nothing in the code needs updating.

## Data versions {#page-versions}

**Address:** `/versions` · **Who:** everyone; Roll back: root only · **Tabs:** History · Roll back · About

![Data versions → History: every published version, who wrote it and who approved it.](screenshots/deck/versions.png 0,0,1440,900)

- **History:** every published version, newest first: who wrote the change, who approved it, and a summary of what changed. The version marked **live** is the one everyone sees. The **Data v…** chip in the top bar always shows the live version.
- **Roll back** (root only): pick a version, press **Make this version live**, confirm. Everyone switches to it at their next refresh. Nothing is deleted, so you can switch forward again the same way.
- **Where versions come from:** a new version is published each time a reviewer approves a request. Version 0 is the original extraction; version 1 added the history tables and built-in Topics graphs on first start; **version 2** (24 November 2026) merged 585 split tables.

## Users {#page-users}

**Address:** `/users` · **Who:** Administrator, Root · **Tabs:** Accounts · Add account · Change account · Locked · GraveYard · About roles

![Users → Accounts: everyone who can sign in, with role, status and last sign-in.](screenshots/deck/users.png 0,0,1440,900)

- **Accounts:** username, display name, role, whether enabled, and last sign-in.
- **Add account:** username, optional display name, password (or their Google email when Google sign-in is on), and role. Tell the person their sign-in yourself; the dashboard doesn't send email. Pick the lowest role that covers their work.
- **Change account:** change the role or status (a disabled account can't sign in, and its sessions end), **Reset password**, or **Delete account** (their files move to the GraveYard; their published reports and history stay). You can't change your own account here, and only root can change administrator and root accounts. The last active root can't be demoted, disabled or deleted.
- **Locked:** each account the AI safeguard locked after finding text that tried to give the assistant instructions: the text found, where it came from, and what the person actually asked. If satisfied they didn't plant it, **Unlock account**.
- **GraveYard:** deleted accounts' files, a folder per account. Review them with Open and Download, then delete permanently when no longer needed.
- **About roles:** what each role can do.

## Activity log {#page-audit}

**Address:** `/audit` · **Who:** Administrator, Root · **Tabs:** Events · Signed in now · Log integrity & export · About

The activity log records every sign-in, page visit, control used, data change, account change, AI prompt and tool call, download, file action and refusal: **which** control or file, never what was typed, so passwords can't reach it.

![Activity log → Events: filter by period, person, kind and outcome; refused and failed entries are shaded.](screenshots/deck/activity.png 0,0,1440,1000)

- **Events:** filter by **Period** (last hour to everything), **Person**, **Kind** (sign-ins, data changes, security, AI…), **Outcome** (refused, failed…) and **Search**. Tiles count sign-ins, failed sign-ins, refused actions and active people. The table shows the latest 2,000 matching entries.
- **Signed in now:** everyone currently signed in, in every browser, with when they signed in and were last active. Pick a session and **End session** to sign someone out.
- **Log integrity & export:** **Check the log hasn't been edited** tests the HMAC seal on every entry from the very first and says whether the chain is unbroken. **Export CSV** downloads up to 50,000 entries matching the filters.

On the live install, the log held 2,062 events when measured: 2,052 succeeded, 9 failed (mostly mistyped passwords) and 1 refused.

## My account and the privacy notice {#page-account}

- **My account** (`/account`, from the account menu): **Profile** (your username, display name, role and what it allows, and your Google sign-in when that's on) and **Password** (change it; you need the current one, and too many wrong tries signs you out everywhere to protect the account).
- **The privacy notice** (`/privacy`, public, linked from the sign-in page and the account menu): what's collected about the people who use the dashboard, how long it's kept and where it goes. It's built from the running settings, so retention periods, the cookie's lifetime, whether Google is on and where AI requests go are always current.

![The privacy notice, generated from the running settings.](screenshots/deck/privacy.png 0,0,1440,900)

## Common tasks, step by step {#tasks}

### Find a number and check where it was printed

1. Open the **Dashboard → Topics** and click the graph (or ask **Ask AI** "which graph shows bills paid by mail?").
2. Hover the chart for the value, or open **Numbers & sources** for every value.
3. Press **Open at page N** under the chart: the report opens in the viewer at the page. **Back** returns you.

### Follow any printed table over time, with a forecast

1. **Trends → Over time**, pick the table (Ctrl+K), the column and the rows.
2. Tick **Forecast**; leave the formula on **Auto**; choose **Years ahead**.
3. Open **Values** for the numbers, their pages and how each forecast was worked out.

### Build a PDF report to share

1. **Reports**: untick the graphs you don't need, type a title.
2. Tick the extras (forecasts, numbers tables, AI write-ups).
3. **⤓ Build PDF.** A copy is kept in **My files**.

### Ask the AI a question with sources

1. Open the page the question is about, press **Ask AI**, and ask in plain words.
2. Read the answer and follow its **Printed in** links to check any number.
3. Save a chart it made with **Save to My files**, or ask it to build a report.

### Propose a correction to a published number

1. Confirm the error: open the report at the page from the number's source link.
2. **Add data → Correct cells**: pick the table, type the right value into each wrong cell.
3. **Check & submit**: title the request, say which report and page the right number is on, and **Submit for review**.
4. A reviewer approves it; a new data version goes live for everyone.

### Add next year's numbers to a table

1. **Add data → Add a year to a table**: pick the table and the year, **Set up the grid**.
2. Type the values, check them, then **Check & submit**. Approval publishes it, and forecasts move forward by themselves.

### Propose a new Topics graph

1. **Make a graph → A published table**, pick it; choose the graph you want.
2. **Propose as a Topics graph**: pick the column and rows that become its lines; save or submit the request.

### Review and approve a request (reviewers)

1. **Requests → To review**, click the request.
2. Read **What would change** and the **Automatic checks**; open the source pages if needed.
3. **Approve and publish**, or **Reject** with a comment saying what to fix.

### Undo a published change (root)

1. **Data versions → Roll back**, pick the earlier version, **Make this version live**, confirm.
2. Everyone switches at their next refresh. Nothing is deleted, so you can switch forward again.

### Publish a report and bring its tables in

1. Check it first: **Report Library → Template → Check a PDF**, and fix anything it lists.
2. **Publish**: choose the PDF, give it a title, **Publish to the Report Library**.
3. Open it in **User reports**, press **Extract its tables into the data**, then submit the draft request it makes on **Requests**.

### Unlock an account the AI safeguard locked (administrators)

1. **Users → Locked**: read the flagged text, where it came from, and what the person asked.
2. If they didn't plant it, **Unlock account** and confirm; tell them they can sign in again.

### Check that the activity log hasn't been tampered with (administrators)

**Activity log → Log integrity & export → Check the log hasn't been edited.** It re-computes the HMAC chain from the first entry and reports whether it's unbroken.
