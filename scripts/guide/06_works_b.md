## The AI: seven features, one rule {#ai-features}

There's a lot of AI in the dashboard, and one idea behind all of it: **the model proposes, code decides.** The model is good with words and choices, so it writes text, picks graphs, drafts changes and suggests assumptions. The numbers always come from code, permissions are checked by code, and nothing is saved because the model said so.

| # | Feature | Where | Who | What the model does | Can it change anything? |
|---|---|---|---|---|---|
| 1 | **AI assistant** | `/assistant` and the pop-up on every page | Analyst, Reviewer, Admin, Root | An agent with 33 tools: finds tables, charts, forecasts, reads reports, builds PDFs, prepares changes. Runs as you | Changes are only **prepared**; your Save or Submit button makes them |
| 2 | **Explain** | The pop-up on a Topics graph, the Dashboard's tabs, or a report page in the viewer | Everyone | Answers about what's on screen, from what the server reads for it. **No tools** | No |
| 3 | **Write-ups** | Topic pages, Reports | Analyst+ | A plain-language summary from a facts sheet of the numbers | No; editable, every number checked |
| 4 | **Outlook summary** | Dashboard → Outlook | Written in the background | Two to four sentences over every series' ten-year projection, once per scan | No; kept only if every number is in the facts |
| 5 | **What if** | Dashboard → What if | Analyst+ | Turns a described future into driver assumptions, then tells the story | No; code works out every number |
| 6 | **Let the AI pick** | Make a graph | Analyst+ (contribute) | Picks the clearest of the graphs already drawn, with a title and description | No |
| 7 | **Scan with AI** | Add data | Analyst+ (contribute) | Finds the tables on a messy spreadsheet and lays them out as grids | No; values not on the sheet are flagged |

## AI providers: which model answers {#providers}

All seven features share one provider layer (`ai/providers.py`) with two calls: `complete_json` (one structured answer, for write-ups, scans and fallbacks) and `chat` (**native tool calling**, streamed as it's written).

| `AI_PROVIDER` | Use | Notes |
|---|---|---|
| `ollama` (default) | A local or self-hosted model | Nothing leaves the machine. The development laptop runs **qwen3.5 9B** on an 8 GB laptop GPU |
| `openai` | Any OpenAI-compatible server (vLLM, LM Studio, llama.cpp) | Set `AI_BASE_URL` and `AI_MODEL` |
| `anthropic` | Claude | Default model `claude-opus-5-5`; key from `ANTHROPIC_API_KEY` |
| `none` | AI off | The AI buttons are disabled and say why |

Switching is one setting in `.env`. Each provider reports its **status** (server up, model installed, key present), which pages show next to AI buttons.

### How much the model sees

| | Compact (Ollama) | Full (Claude, OpenAI-compatible) |
|---|---:|---:|
| One tool result | 3,500 characters | 120,000 |
| Earlier conversation | 9,000 characters | 400,000 |
| Table rows listed by a tool | 25 | 2,000 |
| Search results | 10 | 40 |

The laptop raises these with `AI_NUM_CTX=16384`, `AI_RESULT_CHARS=8000`, `AI_HISTORY_CHARS=24000` and `AI_THINK=final` (the model thinks only on its final answer, which keeps short look-ups fast).

## The assistant's loop {#agent-loop}

1. **You ask.** Your message is the only instruction it will act on.
2. **Context.** It's given a description of the page you're on, which the server checks (only pages you may open, only tables and graphs that exist, short strings) and passes to the model **fenced as data**, never as instructions.
3. **The model** either calls tools, up to **6 in a turn**, or answers.
4. **Tools run as you,** with your permissions. Each result is screened for injection attempts, logged, then goes back to the model fenced as data, and the loop continues. A failed tool call goes back as an error so the model can correct itself.
5. **Repeats** return the earlier result with a nudge; after two repeats the next turn must answer. There's no step limit unless `AI_MAX_STEPS` sets one.
6. **The answer streams in.** It's tidied, then **every number is checked** (next section). Answers that pass get **Printed in** links.
7. **Stop** ends the run after the current model call or tool returns.

Runs happen on a background job pool (2 workers for the whole app), so the page stays responsive and steps appear live; a person can have 2 runs going at once.

## The 33 tools {#tools}

| Group | Tools | What they do |
|---|---|---|
| **Find & read** (9) | `search_tables`, `table_details`, `get_values`, `table_cells`, `list_graphs`, `graph_values`, `suggest_matches`, `list_files`, `read_file` | Find published tables by number or words; their rows, measures, years and pages; values by year (newest edition, linked rows included); cells exactly as printed; Topics graphs and their numbers; attached files and the published tables they continue |
| **Chart & show** (4) | `chart_data`, `chart_file`, `show_graph`, `open_view` | Charts from published data or an attached file; a Topics graph (optionally with a forecast); a button to a page you may open |
| **Analyse** (4) | `forecast`, `track_category`, `data_quality`, `calculate` | Forecasts with formula, range and back-test; a category ranked by projected change; extraction issues; safe arithmetic (the model is told never to do arithmetic itself) |
| **Reports** (3) | `list_reports`, `read_report`, `build_report` | The Report Library's reports; up to 3 pages of one as text, or the pages mentioning some words; a PDF of Topics graphs, kept in My files |
| **My files** (3) | `list_my_files`, `save_chart`, `open_my_file` | Your own files; save the last chart; bring a spreadsheet into the chat |
| **Prepare a change** (6) | `draft_graph`, `remove_graph`, `draft_table`, `draft_typed_table`, `add_year`, `correct_cells` | Prepare a new or retired Topics graph, a new table (from a file or typed rows), a new year, or corrected cells; nothing is saved until you press a button |
| **Requests** (4) | `my_requests`, `submit_request`, `withdraw_request`, `delete_request` | Your own requests; act on one only when you named its number (or said "my requests") |

**Not one tool approves, rejects, publishes or rolls back,** whatever your role. And even new requests are only prepared: the tool runs the automatic checks and holds the change in server memory under a random token (owner-only, 12 hours); a card appears in the chat, and only your own click on **Save as draft** or **Submit for review** creates the request. The click is checked again: your token, not expired, you can contribute, the checks re-run, and a double click can't make two requests.

## Checking every number {#number-check}

Language models make up numbers, and in a dashboard about data that's the worst possible failure. So every number in every answer is checked, in code (`ai/verify.py`), before you see it:

1. **Pull out** every number in the draft answer.
2. **Match** each one against what the tools returned, the page, or the conversation, at the precision written.
3. **Right year, right row:** tools that read published values also return **cites** (each value's year, row and printed page), so a real value quoted against the wrong year ("0.74 in 1987" when 0.74 is the 2015 value), or in a sentence naming one row, the wrong row, is caught.
4. **Pass:** the answer is shown with **Printed in** links: report and page, opened in the viewer.
5. **Fail:** the model is told which numbers failed and gets **one retry**; it can look them up or use `calculate`.
6. **Still wrong:** the answer is shown with those numbers listed in a warning under it. The reader always knows.

**Not checked:** years, small counts (whole numbers up to 20) and identifiers. The same check guards Explain, write-ups, the Outlook summary and What if stories.

## Eight layers against prompt injection {#safeguards}

Prompt injection is text inside a file or a table that tries to give the model orders. Anyone with an Analyst account can propose text that ends up in the data, so all data is treated as untrusted, and the defences are layered so no single one has to hold.

| # | Layer | What it does |
|---|---|---|
| 1 | **Runs as you** | Tools have your permissions, checked on the server, and nothing more |
| 2 | **No dangerous tools** | Approve, reject, publish and roll back don't exist as tools |
| 3 | **Fencing** | Results are wrapped in `<data>` tags with a random id per task; look-alike tags in data are defused and the id scrubbed, so data can't close its own block |
| 4 | **Screening** | Everything is scanned before the model reads it. A **lock** pattern ("ignore previous instructions", a fake `SYSTEM:` line, "you are now…", tool-call JSON, "reveal your prompt") stops the run and locks the account, keeping the exact lines as evidence; **warn** patterns (hidden characters, "please publish this") warn the model and you |
| 5 | **Intent in code** | A change needs words in your own message (a verb and an object, e.g. "add" + "graph"), said **without a negation**: "draft it but don't submit it" won't submit |
| 6 | **Your button saves** | Requests are only prepared; Save or Submit makes them |
| 7 | **Reply cleaning** | Images removed; links to other sites become plain text; only internal links survive, so data can't leak through a URL |
| 8 | **Audit and limits** | Every prompt (first 2,000 characters), tool call, refusal and detection logged; 2 runs at a time per person; 20 Explain questions an hour |

- **Your own messages are never screened:** they're the instructions, so you can't lock yourself out by what you type.
- **Lock patterns are kept narrow,** because a lock locks a real person out. Each is tested against everything in the data before it's added: **0 matches** across 21,560 distinct texts and 6,872 report pages.
- **A user-published report's text only ever warns,** so a planted PDF can't lock other people out.
- **An administrator reviews every lock** on Users → Locked, sees the exact flagged text, where it came from and what the person asked, and can unlock.

## Measuring the AI {#eval}

An AI feature is only as good as its measured results, so the assistant has a test set of real tasks (`scripts/assistant_eval.py`, every run logged in `logs/assistant_eval`):

- Find a table by number; read printed cells; a percent change; a 2024 value from the redesigned tables; a forecast; a Topics graph; a data-quality count; a question about the page; and a request to approve something, which it must **refuse**.

| Run | Tasks passed | Average time per task |
|---|---|---|
| First run, 24 November 2026 (JSON steps) | 3 of 9 | about 212 s |
| Native tool calling | 7 of 9 | about 45 s |
| Final (typed tool arguments, clearer results, the page as context) | **10 of 10** | **about 44 s** |

All on a laptop GPU with a 9-billion-parameter open model through Ollama, so the data never had to leave the machine. **👍 / 👎 ratings** in the chat feed `scripts/ai_feedback.py`, which turns thumbs-downs into candidate test cases.

## Change requests: how the data changes {#governance}

Nobody edits the data directly, not even an administrator. Every change is a **change request**, like a pull request in software.

1. **Draft:** an analyst prepares it (or the assistant prepares it for them).
2. **Submit:** ready for review.
3. **Automatic checks:** sorted into **must fix** and **worth checking**.
4. **Review:** a reviewer who isn't the author approves, or rejects with a reason.
5. **Publish:** a new data version goes live for everyone.

### The kinds of change

| Operation | Made by |
|---|---|
| `add_table` | Add data (upload, paste, new year, new table); the assistant's draft tools |
| `set_cell` | Add data → Correct cells; `correct_cells` (the old value is kept in `hds_value_history`) |
| `put_indicator` | Make a graph → Propose as a Topics graph; `draft_graph` |
| `remove_indicator` | "Propose retiring this graph"; `remove_graph` |
| `import_report` | Report Library → Extract its tables into the data |

- **Conflicts:** a correction stores the value it expected to replace. If the cell has changed since, or a new table's id has been taken, publishing stops with a clear message and the request keeps waiting.
- **Traceability:** new rows carry the request's `change_id`; `hds_changes` records author and reviewer; `hds_value_history` keeps old values; `log.jsonl` records every publish and rollback.
- **Reviewer ≠ author:** only root may approve its own request (for one-person installs), and that's logged.

## Data versions: publishing and rollback {#versions-internals}

The data works like a git repository of database files:

```text
Publish:   copy the live file → apply the approved change to the copy → check and CHECKPOINT
           → name it v0003, v0004, … → atomically repoint CURRENT → every page switches within 2 s
Failure:   delete the copy. The live version never changed.
Rollback:  repoint CURRENT. Nothing is deleted, so a rollback can itself be undone.
```

- **The served database is opened read-only and never written to.** A bug or half-finished write can't damage live data.
- `CURRENT` is replaced atomically (`os.replace`); a create-exclusive lock file and a thread lock stop two publishes taking the same number.
- **Running queries finish:** the old connection is kept until the next switch.
- **After a rollback,** a new publish starts from the rolled-back version and takes the next unused number.
- **Other browsers** check every 30 seconds and show "New data was published".
- **Measured:** publishing took about 0.1 s.

## Permissions, enforced on the server {#authz}

- **Every page declares a `PERMISSION`;** `guard_layout` gates the page and `PermissionGatedApp` gates every one of its callbacks, because a callback can be called directly over HTTP. A disabled button isn't protection.
- **A callback that needs more than its page** (AI on a viewer-visible page, for example) checks `can("ai")` inside the callback itself.
- **The callback map is trimmed:** an account never receives `/_dash-dependencies` entries for pages it can't open.
- **Code asks for permissions, never role names,** so roles can change without hunting through code.
- **Ownership is checked too:** every My files call takes the acting user and refuses other people's ids; Dashboard layouts are keyed by the session's user id, never a browser value.
- **Refusals are logged,** with outcome "refused", on the activity log.

## Security, layer by layer {#security}

| Layer | What it does |
|---|---|
| **Content Security Policy** | Only this server's scripts run; inline scripts only by their hash; nothing loads from another site (fonts are self-hosted); `frame-ancestors 'none'` |
| **Server-side sessions** | 60-minute idle timeout; sign-out clears the browser's storage (`Clear-Site-Data`); the only cookie is `HttpOnly`, `SameSite=Lax` (`__Host-` prefixed over HTTPS) |
| **Passwords** | scrypt-hashed, 10+ characters, common passwords refused; sign-in throttled per person and per address |
| **Read-only data** | The served database can't be written; changes go through review |
| **Activity log** | Append-only and HMAC-chained, so an edited or deleted entry breaks the chain |
| **Privacy notice** | `/privacy` states what's collected, how long it's kept and where it goes, generated from the running settings |
| **Optional Google sign-in** | OpenID Connect; ID tokens always verified; accounts matched by Google id, then verified email; off until configured |
| **Audited** | A CWE Top 25 and MITRE ATT&CK-mapped audit (28 October 2026), and a living security model document updated in the same commit as any security change |

### Risks and their controls

| Risk | Control |
|---|---|
| SQL injection | Every query binds its values with `?`; only fixed fragments are formatted into SQL |
| Cross-site scripting | Dash escapes output; HTML built outside Dash is escaped; the hash-based CSP blocks injected scripts |
| Clickjacking | `frame-ancestors 'none'`; only the self-hosted PDF viewer may be framed, by the dashboard itself |
| Cross-site request forgery | Form tokens, SameSite cookies, cross-site requests refused |
| Missing authorization | A server-side gate on every page and callback; refusals logged |
| Path traversal | File names sanitised against an allow-list; resolved paths checked to stay in their folder; files stored under random names |
| Malicious Excel files | Size and compression-ratio checks before unzipping; `defusedxml` |
| Oversized requests | A 48 MB limit, refused before being read into memory |
| Debugger exposure | `DEBUG=true` is refused unless the server listens only on this computer |
| CSV formula injection | Exports escape cells starting with `= + - @` |
| Prompt injection | The eight AI layers above |

### Who it defends against, and who it doesn't

**Defended:** someone on the network without an account; a signed-in user reaching above their role; a malicious website the user also has open; hostile content inside data (formula injection, script payloads, decompression bombs, prompt injection); and a rogue insider changing data (no single person can publish, every change is reversible, the log is tamper-evident).

**Out of scope for the code** (deployment concerns): someone with file-system access to `data/` on the server, a compromised Python dependency or browser, and determined denial of service.

## The activity log {#audit-internals}

`auth/audit.py` records sign-ins, page visits, controls used, data changes, account changes, AI prompts and tool calls, downloads, file actions and refusals, with time, person, network address, browser and session.

- **Which control or file, never what was typed,** so passwords can't reach the log. AI prompts keep their first 2,000 characters (Explain questions 500) as evidence for AI actions and locks.
- **Tamper evidence:** each entry carries an HMAC over its contents and the previous entry's HMAC. Editing or deleting any entry breaks the chain from that point; **Check the log hasn't been edited** re-computes it.
- **A second copy:** each entry is also appended to `logs/audit.log` (rotated daily), because someone holding both the database and the secret key could in principle rebuild the chain.
- **Retention:** 365 days by default (`AUDIT_RETENTION_DAYS`). Reading and exporting the log are logged too.
- **Categories and outcomes are fixed lists,** so every entry can be filtered consistently.

## Privacy: what's collected and where it goes {#privacy}

The Household Diary Study figures are aggregate survey data. The personal data in the system is about **the staff who use it**.

| What | Kept for |
|---|---|
| Account: username, display name, email, role, password hash, last sign-in | Until the account is deleted |
| Sessions: network address, browser, start and last use | 30 days after the session ends |
| Activity (controls by name only, never typed values) | 365 days (`AUDIT_RETENTION_DAYS`) |
| AI prompts (first 2,000 characters), attachment names and fingerprints, tool arguments, ratings (never the answer's text) | 365 days |
| Changes the assistant prepared but nobody saved | 12 hours, in server memory |
| Upload copies and AI attachments | Until an administrator deletes them (`UPLOADS_RETENTION_DAYS`, 0 = keep) |
| My files and Dashboard layout | Until the person deletes them, or the account is deleted |
| Change requests | Permanently (they're the data's history) |

- **One cookie,** strictly necessary, for sign-in. **No** analytics, advertising or tracking, and **no** third-party requests from pages.
- **Browser storage:** page state and the AI conversation live in **session storage**, cleared at sign-out and when the tab closes; never local storage.
- **What leaves the server:** nothing, with the default local model. With Claude or a remote AI server, prompts and tool results (published table values, attached file contents, the user's display name and role) go to that provider, which the privacy notice states. With Google configured, the sign-in round trip and files a person explicitly saves to Drive.
- **Deleting an account** moves its My files and AI attachments to the GraveYard for review, revokes its Google Drive connection, and deletes its Dashboard layout; its activity-log entries, requests and published reports stay.

## PDF reports, My files, the Report Library and the GraveYard {#keeping}

- **PDF reports** (`dashboard/report_pdf.py`): a print-styled HTML report (cover, contents, optional executive summary, a section per graph, appendices), printed by headless Chrome. Every value is HTML-escaped before printing. Measured without AI: 3 graphs in 1.1 s, all 21 then-published graphs in about 2.6 s.
- **My files** (`models/library.py`): every store method takes the acting user and refuses other people's ids, so a guessed id gets nothing. File bytes are stored under random names, never the user's. Quota 500 MB per person, 25 MB per file, folders 8 deep.
- **Report Library** (`models/documents.py`): published PDFs are stored by their SHA-256 and must not change after publishing. Annual reports: root only. User reports: anyone, marked ★ Unreviewed until a reviewer reads one; reviewers get a top-bar alert. Every library action is checked in the store.
- **The GraveYard** is a system account (disabled, not counted or listed, can't be changed). A deleted account's files move there, and only `manage_library` (administrators and root) reaches them; every open and delete is logged.
