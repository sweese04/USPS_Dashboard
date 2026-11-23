# Security audit and hardening

> **Snapshot from 2026-10-28.** For how security works now, open gaps and the change log, see
> [SECURITY_MODEL.md](SECURITY_MODEL.md), which is kept up to date.

Audit of ChallengeX Analytics (Dash and Flask, SQLite accounts, DuckDB data, optional AI), 2026-10-28.
It covers what was found, what was changed, how the app stands against MITRE's 2025 CWE Top 25 and the
ATT&CK techniques that apply to a web dashboard, and what's left for whoever deploys it.

## What was already sound

The audit found these controls in place, and they're unchanged:

- **SQL**: every query is parameterised (`models/repository.py` `HdsFilters.where`, `?` placeholders throughout). No injection path was found.
- **Authorisation on the server**: each page layout and each of its callbacks checks a permission (`PermissionGatedApp`, `guard_layout`), so hiding links isn't the only control. Reviewers can't approve their own requests. Only authors change their own requests. Rollback is root-only and checked again in `DataService`.
- **Passwords**: Werkzeug salted hashes. Sign-in takes the same time whether or not the username exists. The last root account can't be removed.
- **Forms**: CSRF tokens on `/login` and `/setup`. The `next=` redirect stays on this site. The session cookie is cleared at sign-in (no session fixation), and it is `HttpOnly` and `SameSite=Lax`.
- **Files**: assistant attachments are confined to `uploads/assistant/<user>/<chat>/` (names are sanitised and the resolved path is checked). Uploads are never served back.
- **PDF reports**: every value is HTML-escaped before headless Chrome renders it. This matters because Chrome runs with file access.
- **AI**: the assistant acts with the user's own permissions (each tool re-checks them, as the matching page does). It can save requests as drafts or submit them, but it has **no tool** to approve, reject, publish or roll back, whatever the user's role, so a second person still reviews everything it proposes (`tests/test_assistant.py:test_it_can_submit_but_never_approve`). Its My files and request tools only reach the signed-in user's own items, through the same owner checks as the pages. **Prompt injection** (OWASP LLM01) is handled in layers (`ai/guard.py`), so no single one has to hold: (1) tool results and the conversation record reach the model inside `<data>` fences carrying a per-task random id, with look-alike tags neutralised; (2) every tool result is screened for instruction-like text. An unmistakable injection stops the run before the model reads the result, locks the account (`UserStore.lock`: it can't sign in or act, and every session ends) and keeps the exact source lines, the tool, the data's origin and the user's request with the lock and in a `security` audit event; an administrator reviews it on the Users page and unlocks (role rules as for any account change; CLI `python -m auth.users unlock`). Weaker signs only warn. The locking patterns are deliberately narrow (no match across the 21,441 distinct texts in the real data, nor in the tools' own messages), and the user's own messages never lock them; (3) every tool that changes anything checks in code that the user's own message asked for that kind of action (`Intent`), submitting needs the user's "submit", and withdraw/delete need a request number the user named or one made in the same task, with refusals logged; (4) replies are rendered without images or outside links, closing the Markdown-image exfiltration channel; (5) the system prompt is a fixed, numbered rulebook that puts the user's current message above all data. Tests: `tests/test_guard.py` and the injection tests in `tests/test_assistant.py`. `dcc.Markdown` doesn't render raw HTML.

## Findings and fixes

| # | Finding | Risk | Fix |
|---|---|---|---|
| 1 | **No audit trail.** Sign-ins, page views and changes left no record an administrator could review (CWE-778). | High | New activity log (`auth/audit.py`) and **Activity log** page (`/audit`). See below. |
| 2 | **Sessions couldn't be revoked.** The cookie alone proved identity: after sign-out, a copied cookie still worked for up to 12 h. There was no idle timeout (CWE-613). | High | Server-side sessions (`sessions` table): sign-out ends the session for good, there is an idle timeout (`SESSION_IDLE_MINUTES`, default 60, ignoring background polls), and administrators can end any session they manage. Password reset, disable, delete and role change end that account's sessions. |
| 3 | **No security headers.** Any site could frame the dashboard and trick a click on *Approve* or *Delete account* (clickjacking, CWE-1021), and there was no CSP backstop for XSS (CWE-79). | High | `dashboard/security.py`: a CSP that allows the page's own inline scripts **by hash**, not `unsafe-inline`, plus `frame-ancestors 'none'`, `connect-src`/`form-action 'self'`, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, COOP/CORP, HSTS (when `SESSION_COOKIE_SECURE`), and `no-store` on pages and data. Checked in headless Chrome with `scripts/csp_check.py`: 16 pages, no violations, charts draw. |
| 4 | **No server-side size limit.** `dcc.Upload`'s `max_size` only runs in the browser, so one large POST was read into memory (CWE-400). | Medium | `MAX_CONTENT_LENGTH` (`MAX_REQUEST_MB`, default 32) answers 413, and the refusal is logged. Assistant attachments are size-checked on the server too. |
| 5 | **Brute force.** Lock-out keyed only on (address, username) allowed password spraying (many names from one address) and distributed guessing of one name (CWE-307). | Medium | Three limits: 5 per address+name per 5 min, 20 per name per 15 min, and 30 per address per 15 min. Every failure is logged with its reason. |
| 6 | **Weak passwords allowed.** The minimum was 8 characters with no other check (CWE-521). | Medium | Minimum 10 characters (maximum 256), a short list of the most common passwords refused (not a full breached-password check), the username can't be inside the password, and at least 4 distinct characters. Existing passwords still work. |
| 7 | **`/setup` trusted the client address.** Behind a reverse proxy every request looks local, so anyone could create the first root account (CWE-306). | Medium (deployment-dependent) | Refused when proxy headers are present or `BEHIND_PROXY=true`. `ProxyFix` takes client addresses from X-Forwarded-For when you opt in. |
| 8 | **Debugger exposure.** `DEBUG=true` with the default `HOST=0.0.0.0` served Werkzeug's interactive debugger to the network, which can run arbitrary code (CWE-94/489). | Medium (config) | `app.py` turns the debugger off unless the host is loopback, and logs why. |
| 9 | **Decompression bombs in Excel uploads.** An `.xlsx` file is a zip, so a small upload could unpack to gigabytes (CWE-409). XML entity expansion was also possible (CWE-776). | Medium | The unpacked size and compression ratio are checked before opening, and sheets are capped at 50. `defusedxml` was added, so openpyxl parses with it. |
| 10 | **Admins could reset their own password from Users** without the current one. A stolen admin session could take the account over (CWE-620). | Low–Medium | Refused there; use My account, which asks for the current password. Five wrong current passwords end every session of that account. |
| 11 | **Background job results weren't tied to a user.** Anyone with the job id could read an AI sheet scan (CWE-639). | Low | Jobs carry an owner. Anyone else gets "unknown". |
| 12 | **`/healthz` was public** and gave out file paths and table names (CWE-200). | Low | The public response is `{"ok": ...}` only. Administrators get the details. |
| 13 | **Cross-site requests** relied on SameSite alone (CWE-352). | Low | POSTs with a foreign `Origin` or `Sec-Fetch-Site: cross-site` get 403 and are logged. |

New code is guarded too. The CSV export escapes cells that start with `= + - @`, so a username like `=HYPERLINK(...)` can't become a formula in Excel (CWE-1236).

## The activity log

Every event records: time, user, role, kind, action, what it was done to, outcome (`ok` / `denied` / `failed`), IP address, browser and a session reference. Kinds are:

| Kind | What's recorded |
|---|---|
| Sign-in | Sign-in (ok, or failed with the reason: wrong password, unknown name, disabled, form expired), sign-out, session ended, own password changes |
| Page visit | Every page opened, with its address |
| Control used | Every button, dropdown, upload or table click. Only the control's name is stored, **never what was typed**, so passwords can't reach the log. Controls the page sets while it loads aren't counted |
| Data change | Drafts, submissions, withdrawals, deletions, approvals (with the new version), rejections (with the comment), failed publishes, rollbacks, uploaded files (with a SHA-256 of the contents) |
| Account admin | Accounts created, changed (role and status, before → after), reset, deleted. Sessions ended by an administrator. `python -m auth.users` changes, as `cli:<os user>` |
| AI | Each prompt to the assistant (the first 2,000 characters), each tool it ran with its arguments, attachments, AI sheet scans |
| Report | PDF downloads, with what they contained |
| Security | Refused pages and callbacks, lock-outs, cross-site and oversized requests, log exports and integrity checks, server starts |

**Who sees it:** Administrator and Root (the new `audit` permission). Administrators can end sessions of viewer, analyst and reviewer accounts. Only root can end administrator or root sessions. Reading, exporting and checking the log are logged too.

**Tamper evidence (ATT&CK T1070):** each entry carries an HMAC over its contents and the previous entry's HMAC, keyed with the app's secret key. **Check the log hasn't been edited** reports the first entry that was changed, inserted or removed. Every entry is also written to the `cx.audit` logger (`logs/app.out.log`), so a second copy exists outside the database. Anyone who holds both the database and the secret key could rebuild the chain, so ship that log file to a separate system if this matters.

**Storage:** `data/audit.db` (`AUDIT_DB_PATH`, gitignored), with entries older than `AUDIT_RETENTION_DAYS` (default 365) pruned at start-up.

## MITRE CWE Top 25 (2025)

MITRE published the 2025 list on 11 Dec 2025. Ranks are given where MITRE's 2025 KEV insights page confirms them. The other web-relevant weaknesses are listed by CWE id only.

| CWE | 2025 rank | Status in this app |
|---|---|---|
| CWE-79 Cross-site scripting | #1 | React and Dash escape output, `dcc.Markdown` doesn't render HTML, and PDF HTML is escaped. **New:** the hash-based CSP blocks injected scripts. |
| CWE-89 SQL injection | #2 | All queries parameterised. No finding. |
| CWE-352 CSRF | #3 | Form tokens and SameSite=Lax. **New:** cross-origin POSTs refused. |
| CWE-862 Missing authorization | #4 | Server-side permission gate on every page and callback. **New:** every refusal is logged. |
| CWE-787 / 416 / 125 / 122 Memory safety | #5, #7, #8, #16 | Not applicable to Python code. Depends on keeping DuckDB, Polars, PyArrow and Chrome patched. |
| CWE-22 Path traversal | #6 | Upload names sanitised, and the resolved path is checked against the chat folder. No finding. |
| CWE-78 OS command injection | #9 | The only subprocess (Chrome PDF printing) takes an argument list with no shell and fixed temp paths. No finding. |
| CWE-94 Code injection | #10 | No `eval` or `exec`. **Fixed:** the Werkzeug debugger can't be exposed to the network. |
| CWE-502 Deserialization | #15 | No pickle or YAML. Session cookies are signed JSON. No finding. |
| CWE-306 Missing authentication for a critical function | #21 | Everything except `/login`, `/setup` and assets needs a session. **Fixed:** `/setup` behind a proxy. |
| CWE-287 / 307 / 521 / 613 Authentication | – | **Fixed:** password policy, layered lock-outs, revocable sessions, idle timeout. |
| CWE-434 Unrestricted upload | – | Extension allow-list, server-side size limits, files never served. **Fixed:** decompression-bomb guard. |
| CWE-400 Resource consumption | – | **Fixed:** request size limit. Grids capped at 2,000 × 60 cells. Two AI jobs at a time. |
| CWE-200 Information exposure | – | **Fixed:** `/healthz` details. Errors shown to users are friendly messages. |
| CWE-639 / 863 Incorrect authorization | – | Request author and reviewer rules checked in the model layer. **Fixed:** job ownership. |
| CWE-798 Hard-coded credentials | – | None in the code. The secret key is generated per install. **But see `accounts.txt` below.** |
| CWE-918 SSRF | – | AI server addresses come only from environment settings, never from users. No finding. |
| CWE-778 Insufficient logging | – | **Fixed:** the activity log. |

## MITRE ATT&CK techniques considered

| Technique | Mitigation now in place |
|---|---|
| T1110 Brute Force (.001 guessing, .003 spraying, .004 stuffing) | Three-way lock-outs, password blocklist, every failure logged with its address |
| T1078 Valid Accounts | Activity log by user and address, idle timeout, administrators can end sessions |
| T1539 Steal Web Session Cookie / T1550.004 Web Session Cookie | HttpOnly cookie, sessions revocable server-side, sign-out ends a session for good, `Secure` + HSTS once on HTTPS |
| T1185 Browser Session Hijacking | Frame blocking (clickjacking), cross-origin POSTs refused |
| T1098 Account Manipulation / T1136 Create Account / T1531 Account Access Removal | Role ceilings (administrators can't touch admin or root), no self-reset from Users, every change logged before → after, CLI changes logged |
| T1070 Indicator Removal | HMAC-chained log with an integrity check, a second copy in `logs/app.out.log`, no delete in the UI |
| T1565.001 Stored Data Manipulation | Data only changes through reviewed requests and new versions (unchanged), now with a full log trail |
| T1190 Exploit Public-Facing Application | Debugger guard, CSP, size limits, upload hardening |
| T1499 Endpoint Denial of Service | Request size limit, decompression-bomb guard, bounded throttle memory |
| T1087 Account Discovery | Timing-equal sign-in, same message for every failure, public health check trimmed |
| ATLAS AML.T0051 Prompt Injection (attached files steering the AI) | Tools run as the user and can only save drafts for review. Every tool call and its arguments are logged. |

## Google sign-in and Drive

Off unless a Google OAuth client is configured (docs/GOOGLE_SETUP.md). When on: authorization-code
flow with PKCE, single-use `state` (login CSRF) and `nonce` (replay), RS256 ID-token signatures
verified against Google's keys with issuer, audience, expiry and `email_verified` checked, the
Workspace domain enforced through the `hd` claim, accounts pinned to Google's permanent id after
the first sign-in, and automatic sign-up never granting an administrator role. Drive uses the
`drive.file` scope (only files the dashboard creates); refresh tokens are Fernet-encrypted with a
key derived from SECRET_KEY and revoked on disconnect. Tests: tests/test_google.py (fake Google,
real signatures).

## Left for deployment (not changed in code)

1. **Delete `accounts.txt`** once the passwords have been handed out. It holds every seeded password in plain text. It's gitignored, but anyone who can read the folder can read it (ATT&CK T1552.001).
2. **Serve over HTTPS** (a reverse proxy such as IIS, nginx or Caddy). Then set `SESSION_COOKIE_SECURE=true` (this also turns on HSTS) and `BEHIND_PROXY=true`.
3. **`HOST` still defaults to `0.0.0.0`**, which shares the dashboard on the network, as before. Set `HOST=127.0.0.1` if only this computer uses it.
4. **Restrict access to `data/`** with NTFS permissions. `data/.secret_key`, `users.db` and `audit.db` live there, and `chmod` does nothing on Windows.
5. **Consider multi-factor sign-in** for administrator and root accounts. It isn't built in.
6. **Scan dependencies regularly** (`pip install pip-audit && pip-audit -r requirements.txt`). This audit didn't run a vulnerability scan of the pinned versions.
7. **CSP compromises:** Plotly needs `'unsafe-eval'`, and the dropdowns need inline styles. Inline scripts are still allowed only by hash.
8. **Lock-out counters are in memory and per process.** They reset on restart, and several server processes would each keep their own. Use a shared store (Redis) if the app is scaled out.

## Checking it

```bash
python -m unittest discover -s tests -t .     # 170 tests; tests/test_security.py covers the items above
python scripts/serve_check.py                 # then, in another terminal:
python scripts/csp_check.py                   # every page in headless Chrome: CSP violations, rendering, charts
```
