# The project at a glance {#part-glance}

<p class="intro">ChallengeX Analytics turns forty years of the U.S. Postal Service's Household Diary Study, published only as thick PDF reports, into one web dashboard that anyone can explore, check and question.</p>

## What ChallengeX Analytics is {#what-it-is}

Since 1987, the Postal Service has asked American households how they use the mail. The answers were only ever published as annual PDF reports: chapters of tables, then appendices, thousands of pages in all. A question as simple as "how has bill paying changed since 2000?" meant opening a dozen PDFs and hoping the tables lined up.

ChallengeX Analytics does three things:

1. **Extract.** It pulls every table out of every report: 23 reports, 6,126 pages, 3,963 tables and 332,000 printed cells, with the raw text kept beside each number so anyone can check it.
2. **Explain.** It turns those tables into a dashboard: curated Topics graphs, trends across every edition, forecasts that show their working, a ten-year Outlook, What if scenarios, and an AI assistant. Every number links back to the page it was printed on.
3. **Govern.** Nobody edits the data directly. Every change is a request that a second person reviews, every published version is kept and can be rolled back, and every action is written to a tamper-evident activity log.

<div class="stats"><div><b>23</b><span>annual reports</span></div><div><b>6,126</b><span>PDF pages read</span></div><div><b>3,963</b><span>tables</span></div><div><b>332,000</b><span>printed cells</span></div><div><b>1987–2025</b><span>years covered</span></div></div>

### The team

| Role | Who |
|---|---|
| Team | Code Indigo |
| Team member | Seth Weese: design, architecture and development |
| Mentor | Jay Lee |
| Program | George Mason University, Challenge X |
| Built with | Claude Code as an AI pair programmer |
| Code | `github.com/sweese04/USPS_Dashboard` |

### What it is not

- **Not an official USPS product.** The source figures are the Postal Service's own published numbers; the dashboard, its curated graphs, forecasts and seal are not. The seal is an original design (a post horn under thirteen stars), not the USPS logo.
- **Not about individual households.** The Household Diary Study is published as aggregate, weighted results. There are no household records in it, so the personal data in the system is only about the staff who sign in.
- **Not a black box.** Every figure can be traced to its printed page, every forecast shows its formula and back-test, and every AI number is checked in code before it's shown.

## The Household Diary Study {#hds}

The Household Diary Study (HDS) is the Postal Service's long-running survey of how households send and receive mail. It works in four steps:

1. **Recruit.** A national sample of households is interviewed: who lives there, income, internet use, how they pay bills.
2. **Keep a diary.** For a set period, each household logs every piece of mail it sends and receives.
3. **Weight.** USPS weights the sample so the results represent all American households.
4. **Publish.** Each year's findings are printed as an annual report: chapters of tables, then appendices.

### Which reports are in the data

| Fiscal years | Status |
|---|---|
| FY2002–FY2003, FY2005–FY2010, FY2012 (two reports), FY2013–FY2025 | **Extracted:** 23 reports in all |
| FY2000, FY2001 | **Held back on purpose:** the PDFs are scanned images with no text layer, so reading them needs OCR (on the roadmap) |
| FY2004, FY2011 | **Not in the set** of reports the project has, though later reports reprint some of those years |

Each report also reprints earlier years, which is why the data covers 1987 to 2025 even though the first extracted report is FY2002.

## Why the data was hard to use {#why-hard}

The numbers were public, but locked in a form no one could query. Five problems had to be solved:

| Problem | What it means |
|---|---|
| **Only PDFs** | Tables are drawn as text and lines on a page. There is no spreadsheet or database to download. |
| **Restated years** | Later editions revise earlier years' numbers, sometimes by 5% or more, as methods improve. |
| **Renamed things** | Standard Mail became Marketing Mail; a table's title changes from one edition to the next. |
| **Redesigns** | FY2024 switched from pieces per household per week to billions of pieces; FY2025 retitled tables. |
| **Broken tables** | One table split across pages, or printed side by side with another. |

**A real example of restatement.** The number of First-Class bills households received in the year 2000 was printed as **12,618 million** pieces in the FY2010 report, **13,287 million** in FY2016, and **12,465 million** in FY2018. Same year, same measure, three numbers. The dashboard's rule: keep every edition's value, show the newest, and flag that it was revised.

## The study by the numbers {#by-numbers}

| Measure | Value |
|---|---|
| Annual reports extracted | 23 (FY2002–FY2025, two for FY2012) |
| PDF pages read | 6,126 |
| Tables after merging split pieces | 3,963 (4,650 before version 2's merge) |
| Distinct tables, followed across editions by a normalised title | 586 |
| Of those, printed in two or more reports (the long trends) | 399 |
| Printed cells | 332,000 |
| Cells that are numbers | 325,596 (the rest are labels, dashes and footnote marks) |
| Years the values describe | 1987–2025 |
| Pairs of the same cell printed in two editions that agree exactly | 194,441 of 206,297 (94.3%) |
| Extraction issues logged in the open | 1,045 |
| Series scored by Insights | 46,612 |
| Series given a ten-year outlook | 2,499 |
| Curated Topics graphs | 23, in 7 topics |

The early-2000s reports print around 250 tables each; from FY2016 the reports got much shorter, about 100 tables. FY2021's PDF is mostly charts printed as pictures, so only a handful of its tables are real ruled tables.

## What the data shows {#story}

The headline is simple: **mail didn't die, it changed.**

### How America pays its bills

| Measure | First year | Latest |
|---|---|---|
| Share of bill payments made by mail | 81% (2000) | 13% (2024) |
| Households online | 48% (2000) | 97% (2023) |
| Households shopping online | 14% (2000) | 88% (2024) |
| Bills paid electronically | | 77% (2025) |

Online payments by computer grew to about 28% of bill payments, mobile phones went from nothing to about 20%, and automatic bank deductions more than doubled. The **How bills get paid** Topics graph joins about 25 years of reports into one line per method, through renamings and restatements.

### Letters out, packages in

- **Personal letters** fell from 1,468 million pieces in 2003 to 323 million in 2023: down about 78%. Holiday cards halved, from 2,196 to 1,062 million.
- **Packages** went the other way: from 2,528 million in 2007 to 6,372 million in 2023. Clothing and shoes alone went from 129 million to 1,581 million packages.

Mail per household per year, by purpose (first year to latest):

| Purpose | First year | Latest |
|---|---:|---:|
| Advertising | 828 | 393 |
| Transactions (bills, statements) | 384 | 94 |
| Correspondence | 152 | 99 |
| Periodicals | 61 | 22 |
| Packages | 23 | 42 |

The mailbox went from letters and bills to boxes and ads. Total U.S. mail volume fell from about 202 billion pieces in 2002 to about 109 billion in 2025.

### Where it's heading

The Dashboard's **Outlook** gives every series with enough history a ten-year projection. Of 2,499 series called, **1,655** are holding steady, **305** are in decline, **80** are coming up, and **459** are too uncertain to call. Package volume, for example, is projected to rise from 6,372 million in 2023 to about 14,948 million by 2035 if its pattern continues. The share of bills paid by mail is projected to fall from about 13% next year to about 7% by 2035.

> Forecasts follow past patterns. They can't foresee new events (a pandemic, a price change, a new law), and the dashboard says so on every forecast.
