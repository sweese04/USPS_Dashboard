# Glossary {#glossary}

<p class="intro">The terms used across the dashboard, its documents and this guide.</p>

## Terms {#terms}

| Term | Meaning |
|---|---|
| **About tab** | The last tab of every page: numbered, folded steps on how to use it |
| **Activity log** | The append-only, HMAC-chained record of everything people do and are refused |
| **Alias** | Another name a Topics line has gone by in some editions (e.g. Standard Mail / Marketing Mail) |
| **Annual report** | One fiscal year's HDS report, such as FY2024; also called an edition |
| **Back-test** | Hiding a series' recent years to see how well each formula would have predicted them |
| **Callback** | A piece of server code a page runs when you click or type; each is permission-gated |
| **Carried over / linked** | An older value converted into the FY2024/FY2025 layout by a linked table |
| **Change request** | A proposed change to the data, waiting for review |
| **Cite** | A value's year, row and printed page, returned by tools so the number check can verify it |
| **Command hub** | The search overlay on pickers (Ctrl+K) |
| **Contribute** | The permission to make graphs and propose data changes |
| **CSP** | Content Security Policy: the browser rule that only this server's scripts may run |
| **CURRENT** | The pointer file naming the live data version |
| **Data version** | A complete, published copy of the database (v0001, v0002, …) |
| **Data year** | The year a value describes, as opposed to the report that printed it |
| **DK/RF** | Don't know / Refused, survey answer categories |
| **Driver** | One of What if's six assumptions (internet, online shopping, e-bills, USPS packages, First-Class Mail, advertising mail) |
| **DuckDB** | The in-process analytics database that holds the HDS data |
| **Edition** | One year's report |
| **Explain** | The no-tools AI pop-up every account can use |
| **Fence** | Markers with a random id that label text as data for the AI model |
| **GraveYard** | The locked system account that holds deleted accounts' files for review |
| **HDS** | The USPS Household Diary Study |
| **HMAC chain** | Each log entry's seal covers the previous one's, so any edit breaks the chain |
| **Indicator** | The code's name for a curated Topics graph |
| **Insights** | Trends' tab ranking all 46,612 series by move, surprise, outlook and revision |
| **Intent gate** | The code check that a change was asked for in the user's own words |
| **Issue** | Something the extraction couldn't do cleanly, logged on Data Quality |
| **Likely range** | The shaded 80% band around a forecast |
| **Lock pattern** | Text so clearly an injection attack that reading it stops the run and locks the account |
| **Measure** | A table's column (or "Value" for year-only columns) |
| **Number check** | The code that verifies every number in an AI answer against the data |
| **Ollama** | The program that runs AI models locally |
| **Outlook** | The Dashboard's ten-year projection of every series |
| **Permission** | One of 13 named rights (explore, ai, contribute, review…) that roles bundle |
| **Printed in** | Links under an AI answer to the pages its numbers came from |
| **Prompt injection** | Text in data written to give the AI orders |
| **Repository** | `models/repository.py`, the one module holding all SQL |
| **Restatement** | USPS revising an earlier year's number in a later report |
| **Reviewer** | The role that approves or rejects other people's requests |
| **Root** | The role that can do everything, including rollback |
| **RPW** | Revenue, Pieces and Weight, USPS's own volume report |
| **Safe demo server** | `scripts/serve_check.py --live`: real data, read-only, everything else temporary |
| **Series** | One title, measure and row, followed over time |
| **Session storage** | Browser storage cleared at sign-out and when the tab closes |
| **Small base** | A flag for a percentage based on too few respondents to trust |
| **Stitching** | Joining a series printed under different names across editions |
| **`title_key`** | A normalised title that follows a table across editions |
| **Topics graph** | One of 23 curated graphs, each one measure across every edition |
| **Unreviewed (★)** | A user-published report no reviewer has read yet |
| **Viewer** | The read-only role; also the in-dashboard PDF viewer |
| **What if** | The Dashboard tab that projects every series under a described future |

## The documents behind this guide {#documents}

| Document | What it holds |
|---|---|
| `README.md` | The operator's guide: install, run, configure |
| `CLAUDE.md` | The map of the code and its rules, for AI agents and developers |
| `docs/DEVELOPMENT.md` | Architecture, extension points, impact map, recipes, checklists |
| `docs/AI_ASSISTANT.md` | The AI features, tools, safeguards, limits and roadmap |
| `docs/SECURITY_MODEL.md` | Every security step, open gaps and a change log (living) |
| `docs/SECURITY.md` | The dated 28 October 2026 audit (CWE/ATT&CK mapping) |
| `docs/DEMO_GUIDE.md` | The demo script and presenter's guide |
| `docs/GOOGLE_SETUP.md` | Turning on Google sign-in and Drive |
| `docs/table_inventory.md` | Every table title ranked by the years it covers |
| `ChallengeX - Technical Deep Dive.pptx` | The hour-long presentation (Part VII of this guide) |
| `ChallengeX - Dashboard Tour.pptx` | A 12-minute page-by-page tour |
| `ChallengeX - 15 Minute Presentation.pptx` | The short talk |

<p style="margin-top:24pt;color:#626A79;font-size:8.5pt">This guide is generated by <code>scripts/build_complete_guide.py</code> from the text in <code>scripts/guide/</code>, the Technical Deep Dive deck and its slide renders, and screenshots of the dashboard. Rebuild it after changing any of them.</p>
