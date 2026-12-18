# Security model (living document)

**What this is:** how ChallengeX Analytics protects itself, step by step, from the moment the server starts to the
moment a response leaves it. It describes the code **as it is now** and is the place to record every change to
how security is handled.

**Keep it current.** Any change that adds, removes or weakens a control (a new route, a new permission, a new upload
path, a new AI tool, a new setting, a new external service) updates the relevant section **and** adds a line to the
[change log](#16-change-log) at the bottom, in the same commit. If a section stops matching the code, the code wins:
fix the document.

Related documents:

- `docs/SECURITY.md`: the dated audit (2026-10-28): findings, fixes, and the MITRE CWE Top 25 / ATT&CK mapping. It's
  a snapshot. This file is the running record.
- `docs/AI_ASSISTANT.md`: the AI features in depth, including the prompt-injection defences summarised in section 9.
- `docs/DEVELOPMENT.md`: how to change the app safely.
- `CLAUDE.md`: the short "rules that keep it secure" for anyone, human or AI, editing the code.

Last full review: **2026-11-23** (whole codebase, then cookies, browser exposure, privacy and data collection; see section 14).

---

## Contents

1. [Threat model in one page](#1-threat-model-in-one-page)
2. [Start-up](#2-start-up)
3. [The life of a request](#3-the-life-of-a-request)
4. [Authentication](#4-authentication-who-are-you)
5. [Authorization](#5-authorization-what-may-you-do)
6. [Data integrity: how the published data changes](#6-data-integrity-how-the-published-data-changes)
7. [Untrusted input](#7-untrusted-input)
8. [Output encoding](#8-output-encoding)
9. [AI safeguards (summary)](#9-ai-safeguards-summary)
10. [Secrets and data at rest](#10-secrets-and-data-at-rest)
11. [Activity log (audit trail)](#11-activity-log-audit-trail)
12. [Privacy, browser exposure and data leaving the server](#12-privacy-browser-exposure-and-data-leaving-the-server)
13. [Deployment checklist](#13-deployment-checklist)
14. [Known gaps and open items](#14-known-gaps-and-open-items)
15. [How it's tested](#15-how-its-tested)
16. [Change log](#16-change-log)

---

## 1. Threat model in one page

**What's being protected**

| Asset | Where | Why it matters |
|---|---|---|
| The published HDS data | `data/analytics.duckdb`, `data/versions/*.duckdb` | Official figures. A silent edit is the worst outcome |
| Accounts and sessions | `data/users.db` | Whoever holds an admin or root session controls the dashboard |
| The activity log | `data/audit.db`, `logs/audit.log` | The evidence of who did what |
| The secret key | `SECRET_KEY` or `data/.secret_key` | Signs cookies, keys the log's HMAC chain, encrypts Drive tokens |
| Each user's files | `data/uploads/library/<user id>/`, `data/workspace.db` | Private work (reports, sheets, charts) |
| Published reports (Report Library) | `data/uploads/published/<sha256>.pdf`, `data/workspace.db` (`documents`) | Shared with every account; must not change after publishing |
| Deleted accounts' files (GraveYard) | `data/uploads/library/<graveyard id>/` | Other people's private work, kept until an administrator deletes it |
| Personal data about staff | `data/users.db`, `data/audit.db`, `logs/audit.log`, `data/uploads/` | Names, emails, IP addresses, activity, AI prompts (section 12) |
| Change requests and uploads | `data/workspace.db`, `data/uploads/` | Proposed data, which may be unpublished |
| AI provider credentials | `.env` (`ANTHROPIC_API_KEY`, `AI_API_KEY`) | Spend and data egress |

**Who the app defends against**

- **Someone on the network without an account.** Everything except the sign-in pages and static assets needs a session.
- **A signed-in user reaching above their role.** Every page and callback checks permissions on the server, not by hiding buttons.
- **A malicious website the user also has open.** CSRF, clickjacking and cross-origin requests are refused.
- **Hostile content inside data.** Uploaded files, published table text, request titles and file names can carry
  formula injection, XSS payloads, decompression bombs or prompt injection aimed at the AI assistant.
- **A rogue or compromised insider changing data.** No single person can publish a change (except root, see section 6),
  every change is versioned and reversible, and the log is tamper-evident.

**Not defended against (out of scope for the code):** someone with file-system access to `data/` on the server (they
hold every database and the secret key), a compromised Python dependency or browser, and denial of service from a
determined attacker on the network (only basic limits exist). Those are deployment concerns (section 13).

---

## 2. Start-up

What happens before the first request is served (`app.py`, `dashboard/factory.py:create_app`):

1. **Settings are read once** from the environment and `.env` into a frozen `Settings` (`dashboard/config.py`). Nothing
   reads `os.environ` for security decisions later, except the AI provider settings (`ai/providers.py:from_env`).
2. **The debugger guard.** `app.py:main` refuses `DEBUG=true` unless `HOST` is loopback (`127.0.0.1`, `localhost`, `::1`).
   Werkzeug's debugger runs any Python typed into an error page, so it must never be reachable from the network. With
   DEBUG off, the app is served by waitress (8 threads).
3. **The data is opened read-only.** `create_data` opens the live version from `data/versions/CURRENT` with
   `DuckDBManager(..., read_only=True)`. The app never writes to the database it serves (section 6).
4. **The secret key is loaded or created.** `dashboard/auth.py:app_secret` uses `SECRET_KEY`, or creates
   `data/.secret_key` (64 hex characters from `secrets.token_hex(32)`) with `O_CREAT | O_EXCL` and mode `0600` in one
   step, so no other local user can read it mid-creation and two processes starting together agree on one key.
5. **The stores open.** Users (SQLite, WAL), the activity log (SQLite, WAL, HMAC-keyed with the secret), change requests
   and My files (SQLite). Retention runs: the activity log prunes entries older than `AUDIT_RETENTION_DAYS`; sessions
   that ended over 30 days ago are deleted (`UserStore.prune_sessions`); upload copies and AI chat attachments older than
   `UPLOADS_RETENTION_DAYS` are deleted (`models/retention.py:prune_uploads`; My files are never pruned). Each prune is logged.
   The activity log's text copy is attached (`auth/audit.py:attach_text_log`, `AUDIT_TEXT_LOG`, section 11).
6. **The hardening is installed in a fixed order** (`create_app`):
   1. `security.init_app`: size limit, optional `ProxyFix`, cross-site refusal, 413 handler, response headers;
   2. `auth.init_app`: cookie settings, sign-in throttles, `require_login`, `/login`, `/setup`, `/logout`;
   3. `google_auth.init_app`: Google routes (404 unless configured); `privacy.init_app`: the public `/privacy` notice;
   4. `data.sync` as a `before_request` hook;
   5. each page registered with `guard_layout(page.layout, permission)` and its callbacks registered through
      `PermissionGatedApp(app, permission)`.

   Flask runs `before_request` hooks in registration order, so **an oversized or cross-site request is refused
   before the session is even looked up**, and an unauthenticated request never reaches Dash.
7. **A "server started" event** is written to the activity log, with the data mode and version.

---

## 3. The life of a request

Every HTTP request passes these steps in order. Each step names where it lives.

| # | Step | Where | Refusal |
|---|---|---|---|
| 1 | **Size limit.** Bodies over `MAX_REQUEST_MB` (default 48) are refused before being read into memory | `security.init_app` (`MAX_CONTENT_LENGTH`, `too_large`) | 413, logged `security / oversized request` |
| 2 | **Client address.** With `BEHIND_PROXY=true`, `ProxyFix(x_for=1, x_proto=1, x_host=1)` takes the address from the proxy's header. Otherwise `X-Forwarded-For` is ignored, so it can't be spoofed to dodge throttles | `security.init_app` | |
| 3 | **Cross-site refusal.** Any non-GET/HEAD/OPTIONS request whose `Origin` names another host, whose `Origin` is `null`, or which the browser marks `Sec-Fetch-Site: cross-site` | `security.refuse_cross_site` | 403, logged `security / cross-site request` |
| 4 | **Public assets skip the session lookup.** `/assets/*` is served without loading a user (nothing private lives there) | `auth.require_login` | |
| 5 | **Session check.** The cookie's token is hashed and looked up in `sessions`; the session must not be ended, expired or idle; the account must exist, be active, not locked, and its `session_key` must match the cookie's | `auth._session_user`, `UserStore.check_session` | Cookie cleared; logged `auth / session ended` |
| 6 | **Not signed in.** Public paths (`/login`, `/logout`, `/setup`, `/privacy`, `/healthz`, `/_favicon.ico`, the two public Google routes) pass. Dash requests (`/_...`) get **401** (`assets/auth.js` turns that into a trip to `/login`); page requests redirect to `/login?next=...` | `auth.require_login` | 401 or 302 |
| 7 | **Control audit.** For Dash callback requests from a signed-in user, the *names* of the controls the person used (clicks, value changes, uploads) are logged, never the values. Background polls (`n_intervals`) and the first 2.5 s after a page opens (the page filling itself in) aren't counted, and one click that fires several callbacks is logged once | `auth._audit_controls` | |
| 8 | **Idle tracking.** Background polls don't refresh `last_seen`, so an open tab doesn't keep an idle session alive | `auth._background` | |
| 9 | **Data version sync.** At most every 2 s, if `CURRENT` points at a different file (published or rolled back by another process), the read-only connection switches to it and the query cache clears | `DataService.sync` | |
| 10 | **Page permission.** A page layout renders only if the user has the page's `PERMISSION`; otherwise the "No access" page. Both outcomes are logged | `auth.guard_layout` | Logged `security / open page / denied` |
| 11 | **Callback permission.** Every server callback a page registers is wrapped: without the page's permission it raises `PreventUpdate` and logs the refusal. This is what stops someone calling a callback directly over HTTP | `auth.PermissionGatedApp` | Logged `security / run callback / denied` |
| 12 | **Finer checks inside callbacks and models.** Where one action needs more than the page's permission (AI write-ups on viewer-visible pages, approving, rollback, user management, owner-only files), the callback or the model checks again (section 5) | various | Friendly message, logged |
| 13 | **Callback map trimmed.** `/_dash-dependencies` (the list of every callback and component id Dash sends the browser) leaves out callbacks of pages the account can't open, so a viewer doesn't receive the Users or Activity log page's structure. `PermissionGatedApp` records each page callback's permission as it's registered | `auth.hide_unreachable_callbacks` | |
| 14 | **Response headers** on every response, and a CSP on HTML (below) | `security.headers` | |

### Response headers

Set on every response by `security.headers`:

| Header | Value | Defends against |
|---|---|---|
| `Content-Security-Policy` (HTML only) | `default-src 'self'`; `script-src 'self' 'unsafe-eval'` plus a `sha256` hash for each inline script in that response **that Dash's own page also has**; `style-src 'self' 'unsafe-inline'`; `font-src 'self' data:` (fonts are self-hosted, so no other site is named); `img-src 'self' data: blob:`; `connect-src 'self'`; `worker-src 'self' blob:`; `object-src 'none'`; `base-uri 'self'`; `form-action 'self'`; `frame-ancestors 'none'` | XSS (an injected `<script>` or `onclick` won't run), data exfiltration (`connect-src`, `form-action`), clickjacking |
| `X-Frame-Options` | `DENY`; `SAMEORIGIN` only for `/pdfjs/` (the PDF viewer the dashboard's own /viewer page frames) | Clickjacking in older browsers |
| CSP `frame-ancestors` | `'none'`; `'self'` only for `/pdfjs/` pages | Other sites framing any page; only the viewer can be framed, only by the dashboard |
| `X-Content-Type-Options` | `nosniff` | MIME sniffing of uploads or downloads |
| `Referrer-Policy` | `same-origin` | Leaking URLs to other sites |
| `Cross-Origin-Opener-Policy` / `-Resource-Policy` | `same-origin` | Cross-window attacks, other sites embedding responses |
| `Permissions-Policy` | camera, microphone, geolocation, payment, usb, interest-cohort all off | Abuse of browser features |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains`, **only when `SESSION_COOKIE_SECURE=true`** | Downgrade to HTTP |
| `Cache-Control: no-store`, `Pragma: no-cache` | everything except `/assets/`, `/_dash-component-suites/`, `/_favicon.ico` and the report PDFs | Pages and data left in a shared computer's cache |
| `Cache-Control: private, max-age=3600` | `/source-pdf/...`, `/library/...` (report PDFs) and `/pdfjs/...` (the viewer's code) | Re-downloading a 400-page report for every page link; never kept in a shared cache |
| `Server` | none: removed by the app, and waitress runs with `ident=""` so it doesn't add `Server: waitress` (`app.py:SERVER_IDENT`) | Fingerprinting |
| `Clear-Site-Data` | `"cache", "storage"` on `/logout` only | The next person at a shared computer reading what the last one left (section 12.2) |

**How the CSP hash works.** The trusted scripts are those of Dash's own page (its start-up script, its JSON config and the
inline clientside callbacks), worked out by rendering that page from the server's code (`security.trust_scripts_from(server,
app.index)`), never from a request. Each HTML response gets hashes only for the inline scripts it shares with that page, so a
script that reached a response any other way (a future page echoing what someone typed, say) gets no hash, doesn't run, and
is logged. The list is re-read when a response carries a script it lacks (Dash adds module-level clientside callbacks on its
first request); if the page can't be built, no inline script is allowed. **Rule:** never add inline scripts or `on*=`
handlers to Dash output; put JavaScript in `dashboard/assets/*.js`. `scripts/csp_check.py` opens every page in headless
Chrome and reports violations.

**Known CSP compromises:** `'unsafe-eval'` (Plotly needs it) and `style-src 'unsafe-inline'` (the dropdowns inject
`<style>` elements). Scripts are still allowed only from this server or by hash.

---

## 4. Authentication: who are you

### 4.1 Password sign-in (`/login`, `dashboard/auth.py:login`)

1. **No accounts yet:** redirect to `/setup` (4.4).
2. **`AUTH_MODE=google`:** a crafted password POST is refused and logged; the form isn't shown.
3. **CSRF token.** The form carries a random token kept in the session; it's compared with `hmac.compare_digest`. A stale
   or missing token gives "The form expired" and a logged failure.
4. **Three throttles (brute force, ATT&CK T1110)**, counted in `data/users.db` (`_Throttle` over `_Failures`), so every server
   process sharing it counts together:
   - 5 failures per (address, username) per 5 minutes;
   - 20 failures per username per 15 minutes, from anywhere (distributed guessing);
   - 30 failures per address per 15 minutes, across names (password spraying).

   A locked-out attempt is refused **before** the password is checked, and logged `security / locked out`. A success
   clears only the (address, name) counter. Each failure is stored as a keyed hash (HMAC-SHA256 under the app's secret) of
   the name and/or address with its time, never the typed name or the address itself; rows older than 15 minutes are deleted
   on every failure (so a spray of random names can't grow the table), and the table is emptied when the app starts.
5. **Password check** (`UserStore.authenticate`): Werkzeug salted hash. An unknown username is checked against a dummy
   hash, so a miss takes as long as a hit (no username discovery by timing). Disabled and locked accounts never pass.
6. **Same message for every failure** ("That username and password don't match an enabled account"), except: an account
   locked by the AI safeguard is told why **only if the correct password was given**, so guessing can't find locked accounts.
7. **Every failure is logged** with its real reason (wrong password, unknown username, disabled, locked, form expired).
8. **The page shows a monitoring notice** (what is recorded, with a link to `/privacy`); `SIGNIN_NOTICE` replaces the text,
   e.g. with an organization's official system-use banner.
9. **Success starts a session** (4.3) and redirects to `next`, which `_safe_next` restricts to same-site paths: it must
   start with `/`, not `//`, contain no `\`, have no scheme or host, and not point back at `/login`, `/logout` or `/setup`
   (no open redirect). Anything refused, and a bare `/`, lands on `auth.HOME` (`/dashboard`); a signed-in request for `/` is redirected there too.

### 4.2 Password rules (`auth/users.py:check_password_rules`)

At least 10 characters (at most 256); not a common password (a short built-in list, compared ignoring case and digits
or symbols at the ends); at least 4 distinct characters; can't contain the username. Applied on create, reset and change.
Existing passwords set under older rules still work. This is **not** a breached-password check.

### 4.3 Sessions (server-side)

- **Start** (`auth._start_session`): `session.clear()` first (no session fixation), then a new random token
  (`secrets.token_urlsafe(32)`) is put in the cookie. The `sessions` table stores only its **SHA-256**, so a leaked
  database can't sign anyone in. The cookie also carries the account's current `session_key`.
- **Cookie:** `cx_session` (over HTTPS: `__Host-cx_session`, which browsers accept only with `Secure`, `Path=/` and no
  `Domain`, so a sibling subdomain can't plant or read it), `HttpOnly`, `SameSite=Lax`, `Secure` when
  `SESSION_COOKIE_SECURE=true`. By default it has **no expiry, so it ends when the browser closes**; `SESSION_REMEMBER=true`
  keeps it for `SESSION_HOURS`. The server ends the session after `SESSION_HOURS` either way. It's Flask's signed (not
  encrypted) cookie: its holder can read it (user id, username, the account's session key, the random token) but not alter it.
- **Each request** (section 3, step 5): ended, expired (`SESSION_HOURS`) or idle (`SESSION_IDLE_MINUTES`, default 60;
  0 turns it off) sessions are refused. `last_seen` is written at most once a minute.
- **Ending sessions everywhere.** The account's `session_key` is rotated, which invalidates every cookie at once, on:
  password change or reset, disabling, locking (AI safeguard), Google email change. Role changes and deletion end the
  sessions in the table too.
- **Sign-out** (`/logout`) ends the session in the table for good, clears the cookie, and sends `Clear-Site-Data` so the
  browser drops the site's cache and storage. A copied cookie no longer works. Session storage is also cleared by the
  sign-in page and when a timed-out session gets a 401 (section 12.2).
- **Administrators end sessions** from the Activity log page: administrators can end viewer, analyst and reviewer
  sessions; only root can end administrator or root sessions. Session references are matched by exact hex prefix
  (at least 12 characters), never with `LIKE`, so a crafted reference can't end many sessions.
- **Own password change** (My account) needs the current password; five wrong attempts end every session of that
  account. The changing browser is signed back in (`refresh_session`).

### 4.4 First run (`/setup`)

Creates the root account when none exists. It answers **only requests from this machine**: the client address must be
loopback, `BEHIND_PROXY` must be false, and none of `X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `X-Forwarded-Host` may
be present (behind a proxy every request looks local). From anywhere else it shows the CLI command instead and logs the
refusal. CSRF-protected. In `AUTH_MODE=google` the root account gets no password and must sign in with the Google email given.

### 4.5 Google sign-in (optional; `auth/google.py`, `dashboard/google_auth.py`)

Off (routes 404) until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set. When on:

1. **Start** (`/auth/google/login`): a single-use flow (`state`, `nonce`, PKCE `verifier`, start time) is kept in the
   signed session; the browser goes to Google with an S256 code challenge.
2. **Callback** (`/auth/google/callback`): the flow is popped (single use); `state` must match (`compare_digest`) and be
   under 10 minutes old, else refused and logged. Errors go back through the session, never the URL.
3. **Code exchange** server-to-server, with the PKCE verifier.
4. **ID token verification** (`verify_id_token`): `alg` must be RS256; signature checked against Google's JWKS (cached
   1 h, refetched once for an unknown key id); issuer, audience (our client id), expiry and issued-at (2 min skew), nonce,
   `email_verified`; when `GOOGLE_ALLOWED_DOMAINS` is set, the `hd` claim must match (personal accounts have no `hd`).
5. **Account matching**, in order: pinned Google id (`google_sub`) → verified email (refused if that account is already
   pinned to a different Google id) → automatic sign-up with `GOOGLE_SIGNUP_ROLE` (**only** viewer, analyst or reviewer;
   any other value is ignored with an error in the log) → refused. Disabled and locked accounts are refused.
6. **All Google HTTP** goes through `auth.google.transport`, so tests use a fake Google with real signatures.

`AUTH_MODE` (`password` / `both` / `google`) and `Settings.password_login` are the single switch for whether passwords work.

### 4.6 Command line (`python -m auth.users`)

Works while the app runs; for recovery (lost root password, the only root account locked). Every change is logged
as `cli:<os user>`. Anyone who can run it already has file access to `data/users.db`.

---

## 5. Authorization: what may you do

### 5.1 Roles and permissions (`auth/users.py:PERMISSIONS`)

Code asks for a **permission**, never a role name (`user.can("review")`, `auth.can("ai")`). Disabled and locked
accounts have no permissions at all (`User.can`).

| Permission | viewer | analyst | reviewer | admin | root | Grants |
|---|:-:|:-:|:-:|:-:|:-:|---|
| `explore` | ✓ | ✓ | ✓ | ✓ | ✓ | Explore pages, My files, My account, Data versions (read) |
| `workspace` | | ✓ | ✓ | ✓ | ✓ | Analyst workspace pages (default for any page) |
| `explain` | ✓ | ✓ | ✓ | ✓ | ✓ | The guarded "explain this graph" pop-up: no tools, only the Topics graph on screen, a few questions an hour |
| `ai` | | ✓ | ✓ | ✓ | ✓ | AI assistant (page and pop-up chat), AI write-ups |
| `contribute` | | ✓ | ✓ | | ✓ | Propose changes: Requests, Make a graph, Add data, retiring a Topics graph |
| `review` | | | ✓ | | ✓ | Approve or reject other people's requests |
| `manage_users` | | | | ✓ | ✓ | Users page; manage viewer, analyst, reviewer accounts |
| `manage_admins` | | | | | ✓ | Create, change, remove admin and root accounts; approve own requests |
| `rollback` | | | | | ✓ | Make an earlier data version live |
| `audit` | | | | ✓ | ✓ | Activity log, end others' sessions, `/healthz` details |
| `publish` | ✓ | ✓ | ✓ | ✓ | ✓ | Publish a PDF to the Report Library's user reports (no review needed; marked ★ Unreviewed) |
| `publish_annual` | | | | | ✓ | Add an annual report to the Report Library, and import its tables |
| `manage_library` | | | | ✓ | ✓ | Remove, restore or delete any published report; open and delete GraveYard files |

### 5.2 Page permissions (`PERMISSION` in each `dashboard/pages/*.py`)

| Page | Path | Permission |
|---|---|---|
| Dashboard (Outlook, Topics, My dashboard, What if tabs), Topic detail, Reports, My files | `/dashboard`, `/topics/<id>`, `/reports`, `/files` | `explore` (What if: `ai`, section 5.3) |
| My account, Data versions | `/account`, `/versions` | `explore` |
| AI assistant | `/assistant` | `ai` |
| Trends (including the As printed tab, formerly the Table Explorer), Data Quality | `/trends`, `/quality` | `workspace` (default) |
| Requests, Make a graph, Add data | `/requests`, `/builder`, `/add-data` | `contribute` |
| Report Library | `/library` | `explore` (finer checks per action, section 5.3) |
| Viewer | `/viewer` | `explore` (and the file must be one the account may open, section 5.3) |
| Users | `/users` | `manage_users` |
| Activity log | `/audit` | `audit` |
| Privacy notice, sign-in, health check | `/privacy`, `/login`, `/healthz` | none (public; `/healthz` gives details only to `audit`) |

The retired addresses redirect after sign-in (`factory.install_moved_pages`): `/topics` → the Dashboard's Topics tab,
`/tables?pick=` → `/trends?tab=printed&table=` (checked by the page), `/compare` and `/insights` → Trends, `/overview` → the Report
Library's Annual reports tab.

The shell's own callbacks (nav highlight, Refresh data, the new-version banner) need only a signed-in session; they
read the version pointer and change nothing. The AI chat's shell callbacks (the pop-up, polling a task; `dashboard/ai_chat.py`)
check `ai` or `explain` themselves, and the pop-up and its stores are only put in the page for accounts that have one.

### 5.3 Checks beyond the page permission

Callbacks can be fired directly over HTTP, so a disabled button is never the protection. These are checked in code:

| Action | Check | Where |
|---|---|---|
| AI write-up on a Topic page or in Reports | `can("ai")` inside the callback (the pages are `explore`) | `pages/topic_detail.py:draft`, `pages/reports.py` |
| Approve or reject | `can_review`: needs `review`, request must be `submitted`, and **not the author's own** unless the reviewer has `manage_admins` (root) | `models/requests.py:can_review`, `RequestStore._reviewable` |
| Submit, withdraw, delete a request | Only the author; only in the right state (delete: drafts and rejected only); submitting also needs `contribute` (an analyst since made an administrator can't submit old drafts). Each change of status is conditional on the status it expects and takes `RequestStore.lock` (section 6) | `RequestStore._own`, `submit`, `delete`, `_move` |
| Create any request | `contribute`, plus no blocking problems to submit | `RequestStore.create` |
| Roll back | `rollback`, re-checked in the service | `DataService.rollback` |
| Manage accounts | `assignable_roles`: root any role, admins only viewer/analyst/reviewer; can't act on own account from Users (use My account); the last active root can't be demoted, disabled or deleted | `pages/users.py:manage`, `UserStore.update/delete` |
| Unlock an AI-locked account | Same role ceiling as any account change; not your own | `pages/users.py:manage` |
| End a session | Admins: lower roles only; root: any | `pages/audit.py` |
| My files | Every `LibraryStore` method takes the acting `User` and filters by `owner_id`; another user's id looks like "not found" | `models/library.py` |
| Dashboard layout | Read and written only for the signed-in user's id (`LayoutStore.get/save/reset`, keyed by `current_user().id`, never by a browser value); every layout and every change from the browser rebuilt by `dashboard_layout.validate` from known kinds, styles, sizes, published graph ids and their lines (non-strings never match; at most 30 cards, 8 lines, 60-character labels); logged as "customise dashboard" with the action only | `models/dashboard_layout.py`, `pages/dashboard.py` |
| Dashboard → Outlook | The Dashboard's own `explore` permission; reads only the server's insights scan; the scope control checked against a fixed list; a picked card's key only used if it's one of the scan's rows. The summary is written by the configured model from a facts sheet in the background scan (no user input reaches it), and kept only if every number in it is in the facts (`ai/verify.py`) | `dashboard/outlook_view.py`, `models/outlook.py`, `models/insights.py:InsightService` |
| Dashboard → What if | `can("ai")` inside every callback (the tab is left out for other accounts, but the Dashboard is `explore`); `AI_WHATIF_PER_HOUR` AI scenarios per person (the sliders aren't limited); the question goes to the model fenced as data, its answer rebuilt by `scenarios.clean` from known drivers, a fixed range and outlook years (anything else dropped); the model never writes the results' numbers, only the story, which is number-checked; slider values and the stored assumptions from the browser are rebuilt by `clean` too; the job is owner-only (`utils/jobs`); the question is logged (as any AI prompt); the CSV prefixes cells that start with `= + - @` so a spreadsheet never runs them; Keep in My files goes through `LibraryStore` as the session user | `dashboard/whatif_view.py`, `models/scenarios.py` |
| Make a graph | The page needs `contribute`; Let the AI pick also `can("ai")`; pasted and uploaded data (5 MB, read by `models/tabular.py` as in Add data) stay in the browser's memory and are rebuilt by `builder.frame` (known columns and types, at most 5,000 cells) on every use; nothing is published from it; Propose as a Topics graph only for a published table, its column and rows checked against the table's own, and only as a **draft** change request | `dashboard/pages/builder.py` |
| Retire a Topics graph | `can("contribute")` inside the callback (topic pages are `explore`; the panel is only drawn for accounts that may use it); only a **draft** `remove_indicator` request, reviewed like any data change | `pages/topic_detail.py:_register_retire` |
| Trends → Insights | Gated by Trends' own `workspace` permission (its callbacks, and absent from other roles' callback map); controls checked against fixed lists; the scan runs on the server's own data in a background thread and is written only to `<data>/insights/` (no user input reaches it); the Dashboard's insights card links table series only for accounts that can open Trends | `dashboard/insights_view.py`, `models/insights.py`, `dashboard/dashboard_cards.py` |
| Background job results | Only the job's `owner` can read it; anyone else gets `unknown`. A failed job's error is shown only when it was written for people (a `ValueError`, or an app-defined `RuntimeError` such as `AIError`); anything else is logged with its traceback and shown as a plain sentence | `utils/jobs.py:status`, `jobs.shown` |
| Background job queue | At most `JOBS_PER_PERSON` (3) jobs waiting or running per person (AI sheet scans and graph picks, What if, report checks and extractions); the page says to wait (`jobs.Busy`). The two workers are shared, so without it one person could hold up everyone | `utils/jobs.py:submit` |
| Assistant runs | Polling checks `run.owner == current_user().id`; at most `AI_MAX_RUNS_PER_USER` (2) going per person | `ai_chat.poll_run`, `ai_chat.start` |
| Pop-up chat | Each callback checks `ai` (full assistant) or `explain` (no tools) itself; explain answers only on a Topics graph's page, the Dashboard (Outlook, Topics and My dashboard tabs) or a report page in the viewer, from what the server reads (the report must be one the library knows or a published library report), `AI_EXPLAIN_PER_HOUR` per account | `dashboard/ai_chat.py` |
| Chat buttons (Stop, 👍 / 👎, Save as draft / Submit for review) | Shell callbacks with pattern ids; each checks the account's mode itself. Stop acts only on the user's own run; a rating only on an assistant message in the user's own conversation; Save / Submit only with the user's own unexpired proposal token, `contribute`, and the request store's own checks | `ai_chat.register`, `assistant.ProposalStore` |
| Page context sent with a question | Untrusted: only pages the account may open, only tables and graphs that exist, short strings; fenced as data; dropped if instruction-like; never widens the intent | `ai_chat.read_context` |
| `?pick=` / `?show=` (assistant buttons) | Checked against the published data and the allowed graph kinds; applied on first load only; `?forecast=` only ever switches Trends' forecasting on | `printed_tables.py`, `trends.py`, `table_graphs.py` |
| Assistant tools | Each tool re-checks the user's permission (e.g. `contribute` to prepare requests, `explore` for the Report Library) and the user's own words (section 9) | `dashboard/assistant.py` |
| `/healthz` details | `can("audit")`; everyone else gets `{"ok": ...}` only | `factory.py:healthz` |
| Callback map | Callbacks of pages the account can't open are left out of `/_dash-dependencies` | `auth.hide_unreachable_callbacks` |
| Role-dependent tabs | A tab a role can't use (Roll back for non-root, To review for non-reviewers) isn't drawn at all, components included, so a `?tab=` link can't reveal it; the actions behind it are still checked in the model (`DataService.rollback`, `can_review`) | `components.subpages` (`None` entries), `pages/versions.py`, `pages/requests.py` |
| Tab-added callbacks | Context lines, tab badges, Requests' list tabs, Add data's step advance: registered through the page's `PermissionGatedApp`, so gated like the rest of the page (`tests/test_subpages.py`) | the page modules |
| Deleting an account | Its My files and AI attachments move to the GraveYard account, where only `manage_library` (administrators, root) can open or delete them (`LibraryStore.as_graveyard`); its Google Drive connection is revoked at Google and forgotten; its Dashboard layout is forgotten | `pages/users.py:manage`, `auth/users.py` CLI, `models/retention.py:retire_account` |
| Report PDFs (`/source-pdf/<key>`) | Needs a session (`require_login`) and `explore` (every role); the key is only compared with the library's own keys (report ids, or `file-<hash>` for unextracted PDFs) and the file is found by the name recorded at extraction, directly inside `SOURCE_PDF_DIR`, `.pdf` only; open/download logged once per file (not per range request) | `dashboard/sources_view.py`, `models/sources.py:SourceLibrary` |
| Report Library | Publish: `publish` (user reports) or `publish_annual` (annual). Mark reviewed: `review`. Remove (hide, kept with a reason): the author, or `manage_library` (annual: root). Restore, delete: `manage_library` (annual: root). All checked in `DocumentStore`, whatever the page shows | `models/documents.py` |
| Extracting a report's tables | `contribute` (annual reports: `publish_annual`); the result is only a **draft change request**, reviewed like any data change | `pages/report_library.py:extract`, `models/report_import.py` |
| Report templates (`/library/template/<name>`) and Check a PDF | Templates: `explore`, a fixed list of three names (anything else 404), downloads logged. Check: reads one of the account's own My files (`LibraryStore`) or an upload (same PDF validation and size limit as publishing) in an owner-only background job, in a temporary folder that's removed afterwards; nothing is stored or published | `sources_view.report_template`, `models/report_template.py`, `pages/report_library.py` |
| Library PDFs (`/library/<id>/pdf`) | `explore` for published reports; removed ones only `manage_library`; logged once per file | `sources_view.library_pdf` |
| GraveYard (`/files/graveyard/<id>/download`, Users → GraveYard, `/viewer?grave=`) | `manage_library`, through `LibraryStore.as_graveyard(actor, graveyard)`: the one sanctioned way to reach files that aren't the actor's own, and only a deleted account's | `models/library.py`, `pages/users.py`, `sources_view.graveyard_file` |
| The viewer (`/viewer?doc=|pub=|file=|grave=`) | Every query value is checked before anything is shown: the source report must be one the library knows; a My files item the account's own; a library report published (or the viewer an administrator); GraveYard needs `manage_library`. PDF.js then loads the file from the same routes the Download buttons use, which check again | `pages/viewer.py` |
| Reviewers' alert (top bar) | A shell callback (no page permission behind it), so it checks `review` itself and shows nothing to anyone else | `layout.review_alert` |
| GraveYard system account | Disabled (can't sign in), unusable password, not counted or listed as a person; can't be changed, enabled, reset or deleted; its username is reserved | `auth/users.py:graveyard`, `is_system` |
| My files downloads (`/files/item/<id>/download`) | Owner only, through `LibraryStore.read_bytes(current_user, id)` (someone else's id is "not found"); downloads by default, opens in the browser (`?inline=1`) only when the item really is a PDF; logged | `dashboard/sources_view.py:my_file` |

---

## 6. Data integrity: how the published data changes

The data works like a git repository, and **the served database is never written in place**.

1. **Read-only serving.** The live version is opened read-only. There is no code path that writes to it.
2. **Propose.** A change (new table, new year, corrected cell, Topics graph, graph removal) is a list of operations
   (`models/changes.py`) saved as a **request** in `data/workspace.db`. Automatic checks attach problems; blocking ones
   prevent submitting.
3. **Review.** A reviewer who isn't the author approves or rejects on the Requests page (a reason is required to
   reject). **Root may approve its own requests**: a deliberate exception so a one-person install can work; it means the
   two-person rule doesn't bind root.
4. **Publish** (`DataService.approve` → `DataVersions.publish`): under a lock, the live file is **copied**, the operations
   are applied to the copy (cell corrections record the old value in `hds_value_history` and fail with `ChangeConflict` if
   the cell changed since the request was written), the change is recorded in `hds_changes`, and only then does
   `CURRENT` move. A failure leaves the live data untouched and is logged. Approving holds `RequestStore.lock` for the
   whole publish, and every change of a request's status takes the same lock and only applies from the status it expects
   (`UPDATE ... WHERE status = 'submitted'`), so a second reviewer's Reject (or the author's Withdraw) can't land part-way
   through and leave a request saying "rejected" while its change is live; whoever is second is told it moved on. Across
   processes a lock file serialises publishes; a live one is waited for (60 s, then the publish fails cleanly), never taken,
   and only one left by a process that died (over ten minutes old) is taken over.
5. **Rollback** (root only) points `CURRENT` at an older file. Nothing is deleted, so a rollback can itself be undone.
   Every publish and rollback is appended to `data/versions/log.jsonl` and the activity log.
6. **Multiple processes** pick up a new `CURRENT` within 2 s (`DataService.sync`).
7. **SQL injection.** Every query binds values with `?`. The only formatted SQL fragments are fixed strings
   (`MEASURE_SQL`, `HdsFilters.where()` clauses, fixed column names in migrations, `?` placeholder lists, the keys of
   `LibraryStore._update` which come from its own callers). **Rule:** all HDS SQL lives in `models/repository.py`.
8. **Importing a report's tables** (`models/report_import.py`): the extraction runs on a stored, fingerprinted PDF and is
   saved once, gzipped, under its own SHA-256; the change request carries only that fingerprint. At approval the
   extraction is read back and **re-verified against its fingerprint** (a changed file refuses to publish), the edition
   must still be new, and its rows are written to the copy like any other change, tagged with the change id. Imported
   tables keep their PDF pages, so their sources link straight to them.
9. **The retired ETL** (`etl/load_hds.py`) refuses to run once `data/versions/CURRENT` exists (`--force` overrides),
   so it can't overwrite the history.

---

## 7. Untrusted input

Everything from the browser is untrusted: callback inputs, `dcc.Store` contents (session storage is editable by the
user), slider values, file contents and file names. What the code does with each kind:

| Input | Handling | Where |
|---|---|---|
| Request bodies | `MAX_REQUEST_MB` (default 48: room for a whole report PDF) | `security.init_app` |
| Uploads (Add data, assistant, My files) | Size re-checked on the server (Add data and assistant 20 MB, My files 25 MB per file plus a per-user quota, `LIBRARY_QUOTA_MB`); extension allow-list (`.csv .txt .tsv .xlsx .xlsm`, plus `.pdf` in My files, which must start with `%PDF-`); malformed base64 refused | `pages/add_data.py`, `pages/assistant.py:attach`, `pages/files.py:_upload` |
| Excel files | Zip checked **before** opening: unpacked size ≤ 200 MB and compression ratio ≤ 200 (decompression bombs); at most 50 sheets; `defusedxml` installed so openpyxl parses without entity expansion; grids capped at 2,000 rows × 60 columns | `models/tabular.py` |
| File names | `safe_name`: base name only, `[A-Za-z0-9._ -]`, at most 100 characters; the resolved path must sit directly in the chat folder | `dashboard/assistant.py:safe_name`, `_Tools._path` |
| Chat id (session storage) | Must be 32 hex characters; folder is `uploads/assistant/<user id>/<chat id>/` | `assistant.chat_folder` |
| My files ids and names | Ids looked up with `owner_id`; names are labels only; bytes are stored under random names (`<user id>/<uuid>.bin`) | `models/library.py` |
| Numbers that size work | Clamped server-side (forecast horizon 1–10, audit export ≤ 50,000 rows, grid caps) | `models/forecast.py`, `assistant._horizon`, `insights._horizon_value`, `auth/audit.py:query` |
| PDFs published or added as annual reports | Must start `%PDF-` **and** open with pypdfium2 (page count); at most 36 MB through the page (`MAX_REQUEST_MB` is 48 for the base64 upload); stored under their SHA-256, never under the uploaded name | `models/documents.py:pdf_pages`, `pages/report_library.py` |
| Annual edition id | `[A-Za-z0-9][A-Za-z0-9_-]{1,31}`, unique, and not the `UR-` prefix kept for user-report imports | `models/documents.py`, `pages/report_library.py` |
| Viewer query (`doc`, `pub`, `file`, `grave`, `page`) | Ids parsed as integers, report keys matched against the library's own, page clamped 1–99,999; the frame's address is built on the server with the PDF URL percent-encoded | `pages/viewer.py` |
| `/pdfjs/<path>` | Served only from `dashboard/static/pdfjs` (`send_from_directory` / `safe_join`); HTML read and returned whole so it gets the CSP | `dashboard/viewer_route.py` |
| Report key in `/source-pdf/<key>` | Regex `[A-Za-z0-9_.-]{1,64}`, then matched against the library's own keys; a slash can't reach the route (it falls through to Dash's "Page not found"); never joined onto a path | `models/sources.py:KEY_RE`, `SourceLibrary.document` |
| Links in the AI chat (from session storage) | Only exact viewer addresses, source-PDF or My files addresses become links, all in the same tab (a PDF to read goes to the viewer, a download is a download link); the "Printed in:" source links must be viewer addresses; other links must be in-app paths (`dcc.Link`); anything else is dropped | `ai_chat.VIEWER_LINK`, `ai_chat.PDF_LINK`, `ai_chat._link` |
| Report page from the viewer (pop-up) | `{doc, pub, page}` from the browser: `doc` must be a report the Source Library knows (key shape checked), `pub` a published library report (removed ones for `manage_library` only); the page is clamped to the file | `ai_chat._viewer_report` |
| `?tab=` in the URL | Only compared with the page's own tab keys; anything else opens the first tab. Never rendered or used to build anything. Logged (clipped) with the page visit | `components.subpages` |
| A tab's `n_clicks` (when a server callback switches tabs) | `bump_clicks` treats anything but a non-negative whole number as 0 | `components.bump_clicks` |
| Audit log search text | `LIKE` wildcards escaped | `AuditLog.query` |
| Session references | Hex only, exact prefix match | `UserStore.end_session` |
| Usernames, emails, display names | Regex-validated; display names trimmed to 64 characters | `auth/users.py` |
| Uploaded files are **never served back as web content**: downloads go through `dcc.send_bytes` as attachments, to their owner only. Files are never executed (an `.xlsm`'s macros are just bytes) | | |

---

## 8. Output encoding

| Output | Protection | Where |
|---|---|---|
| Dash pages | React/Dash escape all text; `dcc.Markdown` doesn't render raw HTML; `dangerously_allow_html` is never used | everywhere |
| Login and setup pages | Jinja autoescape via `render_template_string` | `dashboard/auth.py:PAGE` |
| PDFs in the viewer | PDF.js renders them itself with **PDF scripting off** (a PDF's JavaScript never runs), saved preferences ignored, links inside a PDF opened in a new tab, and an in-memory stand-in for browser storage; it only opens same-origin URLs | `scripts/fetch_pdfjs.py` → `static/pdfjs/web/cx-viewer.js` |
| Source links in tables | DataTable markdown with `html: False` (no raw HTML), links built on the server from report ids and page numbers | `sources_view.markdown_pdf_link` |
| PDF reports | Every interpolated value HTML-escaped before headless Chrome renders it (matters because Chrome runs with `--allow-file-access-from-files`); Chrome gets an argument list, no shell, and fixed temp paths | `dashboard/report_pdf.py`, `utils/chrome_pdf.py` |
| CSV export (activity log) | Cells starting with `= + - @` are escaped so Excel won't run them as formulas (CWE-1236) | `pages/audit.py` |
| Text log (`logs/audit.log`) | Control characters escaped as `\xNN`, so a username with a newline can't forge log lines | `auth/audit.py:_one_line` |
| AI assistant replies | Images removed, outside links turned into plain text (section 9) | `ai/guard.py:clean_reply` |
| Error messages | Users see friendly text; stack traces go to the server log only (some AI provider errors pass upstream text through: see 14) | |

---

## 9. AI safeguards (summary)

Full detail in `docs/AI_ASSISTANT.md`. In short, the assistant (`/assistant` and the pop-up chat on every page, permission `ai`):

1. **Acts as the user.** Tools run with the signed-in user's permissions and re-check them.
2. **Can never approve, reject, publish or roll back.** There's no tool for it, whatever the user's role
   (`tests/test_assistant.py:test_it_can_submit_but_never_approve`).
3. **Fences data.** Tool results and the conversation record reach the model inside `<data ... id="...">` blocks with a
   per-run random id; look-alike tags in data are neutralised (`guard.fence`).
4. **Screens every tool result** for instruction-like text (`guard.screen`). A "lock" match stops the run before the model
   reads it, **locks the account and signs it out everywhere**, and keeps the exact lines, tool, source and user request as
   evidence for an administrator (`assistant._screened`, `UserStore.lock`). "Warn" matches only warn.
5. **Decides what may change in code, from the user's own words** (`guard.Intent`, `_Tools._require`): each change tool
   needs matching verbs in the user's message, said without a negation in the same clause ("don't submit it" doesn't ask
   to submit); submitting needs "submit" / "send for review"; withdraw and delete need a request number the user named.
   Refusals are logged. A short "yes" confirms only the chat's previous turn **as the server kept it** (`guard.TurnLog`:
   the user's own message and, written by code, each action the tools refused for want of their say-so, such as "submit
   request #12 for review"), never the model's reply or the history held in the browser.
5a. **Never saves a new request itself.** Change tools only *prepare* a request (`assistant.ProposalStore`, server memory,
   owner-only, 12 hours); the user's Save as draft / Submit for review button makes it, as the signed-in user, with the
   checks run again (`ProposalStore.confirm`). A double click can't make two requests; someone else's click is refused.
6. **Cleans replies** so nothing it writes can make the browser contact another site (`guard.clean_reply`): images go, and
   a link stays only if its target is a path on this site with no backslash (browsers read `/\host` as `//host`). Every
   `](target)` is checked again on its own, so link text with brackets inside it (`[a [b] c](https://...)`) can't slip past.
7. **Logs** every prompt (first 2,000 characters), attachment (with SHA-256) and tool call (arguments clipped to 300 characters).
8. **The conversation is cleared from the browser at sign-out** (it lives in the tab's session storage; section 12.2).
9. **Checks the numbers in its replies** against what its tools returned (`ai/verify.py`), and a cited value against the
   year (or row) its sentence names; failing numbers get one retry, then are listed under the reply. Arithmetic goes
   through the `calculate` tool, which walks a syntax tree and runs no code.
10. **Treats the page as data.** The page, tab and table the pop-up sends are checked, fenced and dropped if instruction-like.
11. **Uses only the first JSON object of a step's arguments**; whatever a model writes after it (including invented tool
    results) is discarded unread.
12. **Reads reports as data.** `read_report` text is fenced and screened like any tool result. A **user report's** text
    (anyone can publish one, unreviewed) only ever *warns*: otherwise a planted PDF could lock out whoever's assistant read
    it. The 25 real report PDFs (6,872 pages) match no pattern (`scripts/scan_report_text.py`).
13. **Streams only cleaned text.** The answer in progress is passed through `guard.clean_reply` before the chat draws it.
14. **Can be stopped** by its owner (Stop): nothing runs after the current model call or tool.
15. **Has a budget.** Past `AI_MAX_STEPS` steps, `AI_MAX_MINUTES` or `AI_MAX_TOKENS` tokens (defaults 40, 20 and 1,000,000 for
    providers billed by the token; none for a local Ollama model) the next call must answer, and the chat says which limit.
16. **Write-ups and sheet scans** send their data fenced and screened too (`ai/writer.py`, `ai/sheet_scan.py`); a match
    only warns (the log for write-ups, a callout on Add data for scans), since neither can act. Write-ups run as background
    jobs, never in a web request thread.

**Explain** (`explain`, every account) has no tools at all: the server reads what's on screen (a Topics graph's numbers, the
Dashboard's Outlook projections, cards or list of graphs, or the text of a report page open in the viewer) and the model may only explain it (same
number check), at most `AI_EXPLAIN_PER_HOUR` questions an hour. A report page whose text screens as instruction-like is
never given to the model.

AI write-ups and "Scan with AI" can't act on anything: write-up numbers are checked against the data and mismatches are
flagged; scanned values that aren't on the sheet are flagged as ungrounded.

---

## 10. Secrets and data at rest

| File | Holds | Protection |
|---|---|---|
| `data/.secret_key` (or `SECRET_KEY`) | The app secret | Created `0600`, gitignored. **Used three ways:** Flask cookie signing, the activity log's HMAC key, and (through SHA-256 with a fixed prefix) the Fernet key for Drive tokens. Changing it signs everyone out, makes stored Drive tokens unreadable (users reconnect), and makes `verify()` report the log as broken from the first entry |
| `data/users.db` | Accounts (Werkzeug password hashes), sessions (SHA-256 of tokens), lock evidence, Google Drive refresh tokens (Fernet-encrypted) | Gitignored. No plain-text secrets |
| `data/audit.db` | Activity log | HMAC chain (section 11) |
| `data/workspace.db` | Change requests (may hold unpublished data), My files metadata | Owner checks in code |
| `data/uploads/` | Copies of uploaded spreadsheets, assistant attachments, My files bytes | Random file names for My files; never served as web content; upload copies and attachments pruned after `UPLOADS_RETENTION_DAYS` (default 365) |
| `logs/audit.log` | Text copy of the activity log (includes usernames and IP addresses) | Appended, rotated at midnight, kept `AUDIT_RETENTION_DAYS` files |
| `data/versions/` | Every published version | Read-only while served |
| `data/uploads/published/` | Report Library PDFs, named by SHA-256 | Can't be edited in place; a deleted report's file goes only when nothing else uses it and its tables were never imported |
| `data/uploads/imports/` | Report extractions for change requests (gzipped JSON, named by SHA-256) | Verified against the name at approval |
| `pdf/` (`SOURCE_PDF_DIR`) | The published HDS report PDFs | In the repository (public USPS reports; `.gitattributes` keeps them binary so the fingerprints hold); served only to signed-in people, read-only; SHA-256 checked against the value recorded at extraction (the Report Library's Annual reports tab shows a file that isn't on the server) |
| `.env` | AI keys, Google client secret | Gitignored; `.env.example` has no values |
| `accounts.txt` | Seeded passwords in plain text (from `scripts/seed_accounts.py`) | Gitignored. **Delete after handing out passwords** |

On Windows `chmod` does nothing: restrict `data/` with NTFS permissions (section 13).

---

## 11. Activity log (audit trail)

`auth/audit.py:AuditLog`, viewed on `/audit` (permission `audit`).

- **What's recorded:** time, user, role, category, action, target, outcome (`ok` / `denied` / `failed`), detail (JSON,
  ≤ 4,000 characters), IP, browser, session reference. Categories (fixed list): `auth`, `page`, `ui`, `data`, `admin`,
  `ai`, `report`, `files`, `security`.
- **What's never recorded:** values typed into forms or passwords. Only the control's name is logged.
  **Exception:** assistant prompts are logged (first 2,000 characters), because what was asked is the evidence for any
  AI action and any lock.
- **Tamper evidence (ATT&CK T1070):** each entry carries an HMAC-SHA256 over its fields and the previous entry's HMAC.
  Writes take SQLite's write lock (`BEGIN IMMEDIATE`) before reading the last hash, so concurrent processes can't fork
  the chain. "Check the log hasn't been edited" (`verify`) reports the first changed, inserted or removed entry.
  Pruning keeps the chain checkable from the oldest kept entry.
- **Second copy:** every entry also goes to the `cx.audit` logger, which `attach_text_log` writes to its own file
  (`AUDIT_TEXT_LOG`, default `logs/audit.log`): **appended, never truncated by a restart**, rotated at midnight into
  `audit.log.YYYY-MM-DD`, and kept for `AUDIT_RETENTION_DAYS` files. (Until 2026-11-23 the copy went to the console log,
  which `start.bat` overwrote on every start.) The CLI appends to the same file. Anyone holding both the database and the
  secret key could rebuild the chain, so ship `logs/audit.log` to another system if it matters.
- **Never breaks the app:** `record` swallows its own errors (logged to the server log).
- **Use it:** `dashboard.auth.audit(action, category=..., target=..., outcome=..., detail=...)` for anything a person does
  or is refused. Background work passes `origin=` (captured with `current_origin()`), as the assistant does.

---

## 12. Privacy, browser exposure and data leaving the server

The HDS figures are aggregate survey data. The personal data in the system is about the **staff who use it**.

### 12.1 What's collected about people

| What | Where | Kept for | Why |
|---|---|---|---|
| Account: username, display name, email, role, password hash, last sign-in, Google id | `data/users.db` | Until the account is deleted | Sign-in and permissions |
| Sessions: IP address, browser, start and last use | `data/users.db` | 30 days after the session ends (`UserStore.prune_sessions`, at start-up and when sessions are listed) | Session security, ending sessions |
| Failed sign-ins: time, and an HMAC of the username tried and of the address (neither readable) | `data/users.db` (`sign_in_failures`) | 15 minutes; emptied at start-up | The sign-in throttles (section 4) |
| Activity: sign-ins, page visits, controls used (names only, never typed values), with IP, browser, session | `data/audit.db` + `logs/audit.log` | `AUDIT_RETENTION_DAYS` (365) | Security and accountability |
| AI prompts (first 2,000 characters; explain questions 500; What if questions and Make a graph wishes included), attachment names and SHA-256, the page asked from (page, tab, table, graph id or report page; never values), tool arguments, Stop, prepared changes saved or submitted (which request) | `data/audit.db` + `logs/audit.log` | `AUDIT_RETENTION_DAYS` | Trace AI actions to requests; injection evidence |
| AI answer ratings (👍 / 👎): the rating, conversation id, which answer, tools used, how many numbers were flagged; never the answer's text | `data/audit.db` + `logs/audit.log` | `AUDIT_RETENTION_DAYS` | Improving the assistant (`scripts/ai_feedback.py`) |
| Changes the assistant prepared, not yet saved | Server memory (`ProposalStore`) | 12 hours, or until a restart | Saved only by the owner's button |
| Each AI chat's last turn: the user's message and code-written summaries of actions refused for want of their say-so | Server memory (`guard.TurnLog`, keyed by user and chat id; at most 5,000 turns) | 12 hours, or until a restart | A short "yes" confirms only these (section 9) |
| AI-lock evidence | `data/users.db` | Until unlocked | Administrator review |
| Upload copies (Add data) and AI attachments | `data/uploads/`, `data/uploads/assistant/<user>/` | Until an administrator or root deletes them (`UPLOADS_RETENTION_DAYS` = 0 by default; set days to prune at start-up) | Request provenance; the assistant reads them |
| Published reports: the PDF, title, summary, author's username | `data/uploads/published/`, `data/workspace.db` | Until an administrator or root deletes them (the author can only hide one) | Shared reading |
| My files | `data/uploads/library/<user>/`, `data/workspace.db` | Until the user deletes them, or the account is deleted | The user's own storage |
| Dashboard layout: the cards chosen, their order, size and style (no typed text) | `data/workspace.db` (`dashboard_layouts`) | Until the user resets it, or the account is deleted | The user's own Dashboard |
| Change requests | `data/workspace.db`, `hds_changes` | Permanent (the data's history); drafts/rejected until deleted by the author | Accountability for data changes |

**Deleting an account** (Users page or `python -m auth.users delete`) moves its My files and AI attachments to the
**GraveYard** system account, in a folder named after it, where administrators and root review them and delete them for
good when they choose; its Google Drive connection is revoked at Google and forgotten; its Dashboard layout is deleted (`models/retention.py:retire_account`;
the result is in the "delete account" log entry). Kept as they were: its activity-log entries, the change requests it wrote
or reviewed, and its published reports. Account ids are never reused.

### 12.2 Cookies and browser storage

| Where | What | Cleared |
|---|---|---|
| Cookie `cx_session` / `__Host-cx_session` | Sign-in (section 4.3). The only cookie; strictly necessary; `HttpOnly`, `SameSite=Lax` | Sign-out; browser close (unless `SESSION_REMEMBER=true`) |
| Session storage | Page state: whether the sidebar shows page names (`nav-open`), the **AI assistant conversation** (shared by the page and the pop-up: prompts, step summaries, charts that may hold attached-file data, ratings, prepared changes' tokens), the running task's id, whether the pop-up is open, attachments pending, the open My files folder, command-hub picks, chart types, report options | Sign-out (`Clear-Site-Data`, over HTTPS or on localhost), the sign-in page (`assets/signin.js`, which acts only on `<body data-clear-storage>`), a 401 from a timed-out session (`assets/auth.js`), closing the tab |
| Local storage | `cx-hub-sound`: the command hub's sound on/off. The PDF viewer would keep a viewing history here; it gets an in-memory stand-in instead | Never (not personal) |

No analytics, advertising or tracking cookies or scripts, and no third-party requests from pages.

**What a user sees with the browser's developer tools:** every response their own account receives (nothing secret: no
keys, file paths or other people's data reach the browser), the self-hosted scripts, the callback map trimmed to pages
they can open (section 3, step 13), and their own session storage, which they can edit. Editing it, or crafting callback
requests by hand, gets nothing extra: every callback checks permissions and ownership on the server (section 5).

### 12.3 The privacy notice (`/privacy`)

Public, linked from the sign-in page (with a short monitoring notice) and the account menu. Built from the running
settings by `dashboard/privacy.py`, so retention periods, the cookie's lifetime, whether Google sign-in or Drive is on, and
where AI requests go are always current (internal AI server addresses are never named). `PRIVACY_CONTACT` names who to
contact; `SIGNIN_NOTICE` replaces the sign-in page's notice. **Rule:** a change to what's collected, how long it's kept, or
where it goes updates the notice's template and this section together.

### 12.4 External services: what leaves the server

| Service | When | What leaves | Controls |
|---|---|---|---|
| **AI provider** | `AI_PROVIDER` is `anthropic`, or `openai` / `ollama` pointed at another machine | System prompt (includes the user's **display name and role**), the user's prompt, earlier turns, **tool results: published table values, attached file contents, My files names, request titles**; facts sheets for write-ups; sheet contents for AI scans | Server address and key come only from environment settings, never from users (no SSRF). With the default local Ollama, nothing leaves the machine. Stated on the privacy notice. **Check the data-handling terms before pointing it at an external API** |
| Google OAuth / Drive | Only when Google is configured | Sign-in round trip; files a user explicitly saves to Drive (`drive.file` scope: only files the dashboard creates) | Section 4.5; refresh tokens encrypted, revoked on disconnect and on account deletion |
| Headless Chrome | PDF builds, local process | Nothing leaves the machine | Argument list, no shell, temp profile |
| ~~Google Fonts~~ | Removed 2026-11-23 | Nothing: the fonts are self-hosted in `dashboard/assets/fonts/` (SIL OFL; `scripts/fetch_fonts.py`) | CSP names only `'self'` |

---

## 13. Deployment checklist

Before anyone other than the developer uses it:

- [ ] **HTTPS** via a reverse proxy (IIS, nginx, Caddy). Then `SESSION_COOKIE_SECURE=true` (also enables HSTS) and `BEHIND_PROXY=true`.
- [ ] **`HOST`**: the default `0.0.0.0` shares the dashboard on the network. Use `127.0.0.1` for this computer only, or bind behind the proxy.
- [ ] **`DEBUG`** off (it's refused on non-loopback hosts anyway).
- [ ] **`SECRET_KEY`**: set the same value on every worker; back it up with `data/` (losing it breaks log verification and Drive tokens).
- [ ] **Restrict `data/`** (and `logs/`, `.env`) with NTFS permissions to the service account.
- [ ] **Delete `accounts.txt`** once seeded passwords are handed out.
- [ ] **Ship `logs/audit.log`** to a separate system if the audit trail must survive a server compromise.
- [ ] **Privacy:** set `PRIVACY_CONTACT`; replace the sign-in notice with your organization's official wording (`SIGNIN_NOTICE`) if one is required (for a federal system, the NIST SP 800-53 AC-8 system-use notification); check `/privacy` reads correctly; review `AUDIT_RETENTION_DAYS` and `UPLOADS_RETENTION_DAYS` against your records policy.
- [ ] **Shared computers:** leave `SESSION_REMEMBER=false`; serve over HTTPS so `Clear-Site-Data` is honoured everywhere.
- [ ] **AI provider:** decide whether an external API may receive HDS data, user names and uploads (section 12). Review the AI budget (`AI_MAX_STEPS`, `AI_MAX_MINUTES`, `AI_MAX_TOKENS`) for a paid API.
- [ ] **Google:** set `GOOGLE_ALLOWED_DOMAINS` and `GOOGLE_REDIRECT_BASE` if enabled; leave `GOOGLE_SIGNUP_ROLE` empty unless self-sign-up is wanted.
- [ ] **Dependencies:** `pip install pip-audit && pip-audit -r requirements.txt`, and keep Chrome patched.
- [ ] **Several processes:** sign-in throttles are shared through `data/users.db`; each process has its own two job workers
  (and its own per-person job limit), and assistant tasks and proposals live in the process that started them.

---

## 14. Known gaps and open items

Status of each item: **open** (not addressed), **accepted** (deliberate, with reasons), **fixed** (move it to the change
log when fixed). Severity is for this app's setting: an internal dashboard on a trusted network.

### From the 2026-11-23 review

| # | Item | Severity | Status | Notes / suggested fix |
|---|---|---|---|---|
| 1 | **One user can occupy the AI workers.** The "already running" check in `pages/assistant.py:send` reads `ai-run` from the browser's own store, so clearing it (or opening several tabs) starts more runs. Runs, AI sheet scans and anything else on `utils/jobs.py` share **2 workers**, so one user can block AI for everyone | Medium (availability) | **fixed** | Assistant runs per person on the server (`AI_MAX_RUNS_PER_USER`, 2026-11-24); every other background job per person too (`JOBS_PER_PERSON`, 2026-12-05). Still possible: a separate pool for assistant runs |
| 2 | **No step or cost cap by default.** `AI_MAX_STEPS` is unset, so a run continues until the model replies or repeats a call twice. With a paid API a confused model can spend a lot | Medium (cost) | **fixed** | 2026-12-05: a run budget (`agent.Budget`): 40 steps, 20 minutes and 1,000,000 tokens by default for Claude and OpenAI-compatible servers (tokens as each answer reports them), none for a local Ollama model unless set; past it the next call must answer and the chat says so |
| 3 | **AI write-ups run inside web request threads.** `pages/topic_detail.py:draft` and `pages/reports.py` call the model synchronously; waitress has 8 threads and the model can take minutes, so a few concurrent write-ups can stall the whole server | Low–Medium (availability) | **fixed** | 2026-12-05: the topic page's Draft and Reports' AI write-ups run on `utils/jobs.py` with a poll; the PDF is built from the job's own result |
| 4 | **Confirmations widen intent from client-held history.** A short "yes" pulls the previous user message **and the assistant's last reply** (from session storage) into `guard.Intent`. That reply may have been shaped by data, so injected text could get the model to *ask* for an action the user then confirms. Since 2026-11-25 a new request also needs the user's Save / Submit button, so this only reaches submit, withdraw and delete of existing requests | Low | **fixed** | 2026-12-05: confirmations read the chat's previous turn from `guard.TurnLog` (server memory, keyed by user and chat): the user's own message plus code-written summaries of refused actions; the model's reply no longer counts |
| 5 | **Write-ups and AI scans skip the injection screen.** `ai/writer.py` and `ai/sheet_scan.py` send data (graph titles, line names, sheet cells) to the model without `guard.fence`/`screen`. Neither can act (numbers are checked, scanned values flagged), so the impact is misleading text | Low | **fixed** | 2026-12-05: fenced (`guard.fence`) and screened (`guard.screen`), warn only |
| 6 | **Upstream error text reaches users.** Provider errors include up to 300 characters of the HTTP response body and the server address; the agent shows `Something went wrong: {exc}` for unexpected errors (CWE-209) | Low | **fixed** | 2026-12-05: users see a plain message (`AIError`'s text, by HTTP status); the body, address and network error go to `AIError.detail`, which is logged; unexpected errors and tool failures are logged with their traceback and shown generically |
| 7 | **Prompt size isn't capped.** A prompt can be up to `MAX_REQUEST_MB`; it is logged clipped but sent to the model in full | Low | **fixed** | Both send boxes (page and pop-up) cut the prompt to 4,000 characters on the server (found already in place in the 2026-12-05 review) |
| 8 | **`/logout` is a GET.** A link on another site can sign a user out (a nuisance, not a takeover: `SameSite=Lax` stops it from image or script tags) | Low | accepted | Make it a POST with the CSRF token if this matters |
| 9 | **Assistant prompts are kept in the activity log** (first 2,000 characters), so anything pasted into a prompt is readable by administrators for `AUDIT_RETENTION_DAYS` | Info | accepted | Needed as evidence for AI actions and locks; tell users |

### From the 2026-12-05 review

| # | Item | Severity | Status | Notes / suggested fix |
|---|---|---|---|---|
| 35 | **AI replies could still link off-site.** `clean_reply` kept `[x](/\host)` (browsers read `/\` as `//`) and links whose text had brackets inside it (`[a [b] c](https://host)`), so text injected into data could steer the model into a link that leaves with data in its address (needs a click; the CSP's `img-src 'self'` already blocked such images) | Medium | **fixed** | `_internal` refuses backslashes; every `](target)` is re-checked on its own; any `![` left becomes text |
| 36 | **Review race.** Reject, withdraw and delete didn't take the publishing lock and changed status unconditionally, so a reject arriving during a publish could leave a request "rejected" while its change was live | Medium (integrity) | **fixed** | `RequestStore.lock` held by `approve`; status changes conditional on the expected status (`MOVED_ON`) |
| 37 | **Old drafts after a role change.** Submitting checked only authorship, so an analyst made an administrator (who doesn't propose changes) could still submit their old drafts | Low | **fixed** | `submit` needs `contribute` |
| 38 | **Background jobs per person.** Report extractions and template checks had no limit; any number could be queued onto the two shared workers | Low (availability) | **fixed** | `JOBS_PER_PERSON` (item 1) |
| 39 | **Publish lock taken after 60 s.** `_FileLock` deleted another process's live lock after waiting 60 s (stale is 10 minutes), so a slow publish could run alongside another | Low (integrity, several processes only) | **fixed** | A live lock is never taken; the waiting publish fails cleanly |
| 40 | **Throttle memory.** Expired keys were only dropped when the same key came back, contrary to section 4 | Low | **fixed** | Sweep at 10,000 keys |
| 41 | **Chat ids with a trailing newline**, and Windows device names (`NUL.csv`, `CON`) as attachment names | Low | **fixed** | `fullmatch`; `safe_name` prefixes device names |
| 42 | **The CSP trusts every inline `<script>` in an HTML response** (it hashes whatever is there). Safe today: no HTML response carries unescaped user text (Dash escapes, the sign-in and privacy pages autoescape, `report_pdf.py` escapes, Plotly's JSON escapes `<`), but a future page that echoed raw input would get its script allowed | Info | **fixed** | 2026-12-05: only scripts that Dash's own page (rendered from code) also has are hashed (`security._allowed_hashes`); others are logged |
| 43 | **Crafted callback values give 500s.** Many callbacks assume the type the widget sends (`int(...)` on a picker value, `.strip()` on a text box); a hand-made request gets "callback error" and a server traceback (no data leaks, nothing changes). My files' Move and folder path and Versions' rollback were fixed | Info | **fixed** | 2026-12-05: `scripts/callback_fuzz.py` sends every callback junk of each type as root, a viewer and an analyst; the 42 that crashed now validate their inputs (helpers in `dashboard/state.py`; ids also checked in `UserStore`, `RequestStore`, `LibraryStore` and the repository), and Dash's page router gets only what an address bar can send (`factory.install_router_check`). `tests/test_security.py:CallbackFuzzTest` runs a quick sweep |
| 44 | **My files quota race.** The quota was checked before the write, so saves at the same moment could all pass it and go over together | Low | **fixed** | 2026-12-05: checked again inside the write transaction (`LibraryStore._reserve`, `BEGIN IMMEDIATE`) |
| 45 | **Background job errors reached users.** A failed job's exception text (paths, database errors) was shown as is | Low | **fixed** | 2026-12-05: `jobs.shown` (see section 5) |

### From the 2026-12-14 repository clean-up (before sharing with the USPS)

| # | Item | Severity | Status | Notes / suggested fix |
|---|---|---|---|---|
| 46 | **Removed files are still in the git history.** The clean-up removed presentation decks, personal notes, planning documents (one names people outside the project), screenshots (including captures of a third-party site) and `.claude/settings.local.json` from the working tree, but earlier commits still hold them, so anyone given a clone can recover them | Low (disclosure) | open | Before handing over a clone, rewrite the history (`git filter-repo --path ... --invert-paths`, then force-push) or share a fresh repository with one commit of the current tree. No secrets were ever committed (checked: no `.env`, keys, accounts or databases in any commit) |

### From the 2026-11-23 cookies, browser and privacy review

| # | Item | Severity | Status | Fix |
|---|---|---|---|---|
| 18 | The activity log's text copy went to the console log (`logs/app.err.log`, not `app.out.log` as documented), which `start.bat` overwrites on every start | Medium | **fixed** | Own appended file, rotated daily, kept `AUDIT_RETENTION_DAYS` (`attach_text_log`, `AUDIT_TEXT_LOG`) |
| 19 | The AI chat stayed in the tab's session storage after sign-out: readable in developer tools, and shown to the next person signing in to that tab | Medium | **fixed** | `Clear-Site-Data` on `/logout`; `assets/signin.js` on the sign-in page; `assets/auth.js` on a 401 |
| 20 | No privacy notice or monitoring notice | Medium | **fixed** | `/privacy` built from settings; monitoring notice on the sign-in page (`SIGNIN_NOTICE`, `PRIVACY_CONTACT`) |
| 21 | `Server: waitress` sent in production despite the app removing the header | Low | **fixed** | `serve(..., ident="")` |
| 22 | Deleting an account left its My files, AI attachments and Drive refresh token (not revoked) | Low | **fixed** | `models/retention.py:purge_account` from the Users page and the CLI; since replaced by `retire_account`, which moves the files to the GraveYard for an administrator to review instead of deleting them (section 5.3) |
| 23 | Upload copies and AI attachments kept forever | Low | **fixed** | `UPLOADS_RETENTION_DAYS` (default 365), pruned at start-up |
| 24 | The sign-in cookie outlived the browser (12 h) | Low | **fixed** | Browser-session cookie by default (`SESSION_REMEMBER`); `__Host-` prefix over HTTPS |
| 25 | Google Fonts received every visitor's IP and browser, before sign-in too | Low | **fixed** | Fonts self-hosted; Google removed from the CSP |
| 26 | Every signed-in account received the whole callback map, admin pages included | Info | **fixed** | `/_dash-dependencies` trimmed by permission |
| 27 | Ended sessions (IP, browser) were deleted only when an admin opened the Activity log | Low | **fixed** | `prune_sessions` also at start-up |
| 28 | Dash's script URLs carry library version numbers (`?v=...`) | Info | accepted | Cache-busting Dash needs; versions are also public in `requirements.txt` |
| 30 | User-published PDFs are visible to everyone before any review | Info | accepted | Decided: publishing changes no data, so it isn't held back; the ★ Unreviewed mark and the reviewers' alert make the status obvious; anyone can be removed by its author or an administrator |
| 31 | Administrators and root can open deleted accounts' files (GraveYard) | Info | accepted | Decided, so nothing is lost when someone leaves; reached only through `as_graveyard`, every open and delete logged; stated on the privacy notice |
| 32 | Files are kept until an administrator deletes them (`UPLOADS_RETENTION_DAYS` 0, published reports, GraveYard) | Info | accepted | Decided for the long-lived archive; storage grows; set a retention period if a records policy requires one |
| 33 | Published and uploaded PDFs aren't sanitised (active content, embedded files) or virus-scanned | Low | open | PDF.js runs with scripting off and same-origin only, which covers reading in the dashboard; downloads are opened elsewhere. Add pikepdf stripping and/or a ClamAV scan at publish if PDFs come from outside the organisation |
| 34 | `MAX_REQUEST_MB` raised from 32 to 48 for whole report PDFs | Low | accepted | Still refused before being read into memory; lower it if no large uploads are needed |
| 29 | Report PDFs are served as they are (a PDF can contain scripts or links) | Low | accepted | They're the published USPS reports, placed in `SOURCE_PDF_DIR` by an administrator (never uploads); browsers' PDF viewers sandbox them; the fingerprint check flags a replaced file |

### Carried over from the 2026-10-28 audit

| # | Item | Severity | Status | Notes |
|---|---|---|---|---|
| 10 | Root can approve its own requests (no two-person rule for root) | Info | accepted | Needed for single-person installs; every approval is logged |
| 11 | CSP needs `'unsafe-eval'` (Plotly) and inline styles (dropdowns) | Low | accepted | Scripts are still restricted to this server and per-response hashes |
| 12 | Sign-in throttles are in memory and per process | Low | **fixed** | 2026-12-05: counted in `data/users.db` as keyed hashes (`_Failures`), shared by every process; emptied at start-up |
| 13 | No multi-factor sign-in | Medium | open | Use Google sign-in with Workspace MFA (`AUTH_MODE=google`), or add TOTP for admin and root |
| 14 | No breached-password check | Low | open | Only a short common-password list |
| 15 | Dependency vulnerability scan not automated | Medium | open | Run `pip-audit` in CI or before each release |
| 16 | HTTP by default, `HOST=0.0.0.0` | Medium (deployment) | accepted | By design for the local install; see section 13 |
| 17 | The secret key does three jobs (cookies, log HMAC, Drive token key) | Low | accepted | Domain-separated for Drive; rotating it has the effects listed in section 10 |

---

## 15. How it's tested

```bash
.venv/Scripts/python.exe -m unittest discover -s tests     # whole suite (a few minutes), must stay green
.venv/Scripts/python.exe scripts/serve_check.py            # mock data and throwaway accounts on :8061; then, in another terminal:
.venv/Scripts/python.exe scripts/csp_check.py              # every page in headless Chrome: CSP violations, rendering, charts
.venv/Scripts/python.exe scripts/callback_fuzz.py          # every callback sent junk of each type as root, a viewer and an analyst: none may 500
```

| Area | Tests |
|---|---|
| Headers, CSP hashes (only Dash's own inline scripts), cross-site refusal, size limit, `/setup` behind a proxy, spraying, throttles shared between processes (no names stored), sessions, log integrity, log forgery, admin rules, `/healthz`, job ownership and safe job errors, decompression bombs, no callback crashing on junk input | `tests/test_security.py` |
| Password hashing and rules, permissions, role ceilings, last root, sign-in/out, `next=`, throttles, page and callback role checks, AI write-up refusal for viewers, `/setup` locality | `tests/test_auth.py` |
| Google: state, nonce, PKCE, signatures, claims, domains, account matching, Drive tokens | `tests/test_google.py` (fake Google, real RSA signatures) |
| Prompt-injection patterns, fencing, intent (confirmations from the server's record of the turn), reply cleaning | `tests/test_guard.py`, `tests/test_assistant.py` |
| Assistant permissions, can't approve, injection can't trigger actions, request numbers, chat ids, viewers refused | `tests/test_assistant.py` |
| Prepared changes saved only by the owner's button (someone else's click, bad tokens, double clicks), negation-aware intent, Stop owner-only, ratings logged without text, safe source links, explain only on known report pages, a hostile user report warns but never locks | `tests/test_ai_features.py` |
| Lock on injection, locked sign-in, admin review and unlock, role ceilings for unlock, own words never lock | `tests/test_ai_lock.py` |
| My files owner isolation, quota (also for saves at the same moment) | `tests/test_library.py` |
| Report Library store and roles, annual root-only, PDF validation, remove/restore/delete rules, file stored once; extraction → draft request with pages, tampered extraction refused at approval, imported tables' sources and PDF; library lists by role and the reviewers' alert; publishing only your own files; the viewer's access checks; PDF.js served with scripting off and framed only by the dashboard; GraveYard transfer, admin-only access, system-account rules | `tests/test_report_library.py`, `tests/test_privacy.py` |
| Cookie lifetime and `__Host-` name, `Clear-Site-Data` and storage clearing, monitoring notice, `/privacy` content and escaping, no third-party requests, trimmed callback map, audit text log appended across restarts, account clean-up, upload and session retention, no `Server` header | `tests/test_privacy.py` |
| Change requests: author/reviewer rules, conflicts, publish and rollback | `tests/test_changes.py` |

**When adding a control:** add a test that proves the refusal (call the callback directly over HTTP with
`tests/test_auth.py:_fire`, using a role that should be refused), not just that the happy path works.

---

## 16. Change log

Newest first. One line per change to how security is handled: date, what changed, where.

| Date | Change | Where |
|---|---|---|
| 2026-12-18 | The source report PDFs (`pdf/`, the published USPS reports) are committed so a deployment gets them with the code; `*.pdf binary` in `.gitattributes` so git never rewrites their bytes (the SHA-256 check against extraction). No change to any control | `.gitignore`, `.gitattributes`, repository |
| 2026-12-14 | Repository cleaned before sharing with the USPS: decks, notes, planning documents and screenshots removed; `.claude/settings.local.json` and the Insights cache untracked; `screenshots/`, `data/insights/` and `.claude/settings.local.json` gitignored (history: section 14, item 46). Dead code removed (`dashboard/crystal_chart.py`, `sources_view.report_files`). No change to any control | `.gitignore`, repository |
| 2026-12-05 | Review follow-ups (section 14, items 2, 3, 4, 5, 12, 42–45): AI run budget (steps, minutes, tokens; defaults for paid providers); AI write-ups as background jobs; confirmations from a server-side record of the last turn (`guard.TurnLog`); write-up and sheet-scan inputs fenced and screened; sign-in throttles shared through `data/users.db` as keyed hashes; the privacy notice and §12.1 list the failed sign-ins and the AI turn record (server memory, 12 hours); the CSP allows only Dash's own inline scripts; every callback validated against junk input (`scripts/callback_fuzz.py`) and Dash's router checked; the My files quota checked inside the write; failed jobs show only messages meant for people | `ai/agent.py`, `ai/providers.py`, `ai/guard.py`, `ai/writer.py`, `ai/sheet_scan.py`, `dashboard/auth.py`, `dashboard/security.py`, `dashboard/factory.py`, `dashboard/state.py`, `dashboard/privacy.py`, `dashboard/pages/*`, `models/library.py`, `models/requests.py`, `models/repository.py`, `auth/users.py`, `utils/jobs.py` |
| 2026-12-05 | Code review (section 14, items 35–43): AI reply links that only looked internal (`/\host`) or hid behind bracketed text removed; request status changes conditional and serialised with publishing (`RequestStore.lock`), submit needs `contribute`; AI provider errors shown generically with details logged (item 6); per-person background job limit (`JOBS_PER_PERSON`, item 1); the publish lock file never taken while live; throttle sweep; chat ids `fullmatch`; device names refused as attachment names; What if CSV also guards tab/CR; My files refuses crafted folder ids and Versions crafted version numbers | `ai/guard.py`, `models/requests.py`, `models/publishing.py`, `ai/providers.py`, `ai/agent.py`, `utils/jobs.py`, `utils/versions.py`, `dashboard/auth.py`, `dashboard/assistant.py`, `dashboard/whatif_view.py`, `dashboard/pages/files.py`, `dashboard/pages/versions.py` |
| 2026-12-05 | Nothing opens a new tab any more except links to other sites (Google Drive, links printed inside a PDF): every DataTable's markdown links stay in this tab (`components.data_table` default), and the AI chat's PDF links open the dashboard's viewer (downloads are plain download links). The accepted link shapes are unchanged | `dashboard/components.py`, `dashboard/ai_chat.py`, `tests/test_report_library.py:test_no_page_opens_a_new_tab` |
| 2026-11-26 | Dashboard consolidation: Topics folded into the Dashboard (a tab), Table Explorer into Trends (As printed tab), Overview into the Report Library; old addresses redirect. New **Outlook** tab (`explore`; reads the insights scan; AI summary written in the background from facts, number-checked). New **What if** tab: `ai` checked in every callback, `AI_WHATIF_PER_HOUR`, AI output rebuilt from known drivers and ranges, story number-checked, owner-only jobs, CSV cells can't start a formula, questions logged (privacy notice updated). **Make a graph** replaces the Graph builder (`contribute`; pasted/uploaded data rebuilt from the browser on every use, never published; proposals only as drafts from published tables); Topics graphs are retired from their own page by a draft request (`contribute` checked in the callback) instead of edited | `dashboard/pages/dashboard.py`, `dashboard/outlook_view.py`, `dashboard/whatif_view.py`, `models/outlook.py`, `models/scenarios.py`, `dashboard/pages/builder.py`, `dashboard/pages/topic_detail.py`, `dashboard/printed_tables.py`, `dashboard/ai_chat.py`, `dashboard/privacy.py` |
| 2026-11-25 | New home page, the **Dashboard** (`/dashboard`, `explore`, read-only, built from the published Topics graphs). `auth.HOME` is now `/dashboard`. The pop-up's explain mode also answers on the Dashboard, from its own numbers as a facts sheet (no tools). The "As of year" value from the browser is only used when it's one of the printed years; a class clicked in the mix only when it's one of the chart's classes | `dashboard/pages/dashboard.py`, `models/dashboard_metrics.py`, `dashboard/auth.py`, `dashboard/ai_chat.py` |
| 2026-11-25 | Compare Across Years and Future Insights merged into **Trends** (`/trends`, `workspace`, as both were). The old paths redirect after sign-in (`factory.install_moved_pages`; only a known `?tab=` is translated and `pick`/`show` are passed on, URL-encoded, for the page's own checks). New address parameter `?forecast=on` only switches forecasting on. The assistant's `open_view` page key is now `trends` | `dashboard/pages/trends.py`, `dashboard/factory.py`, `dashboard/assistant.py`, `dashboard/ai_chat.py` |
| 2026-11-25 | AI assistant, second round: change tools only **prepare** requests (`ProposalStore`, owner-only, 12 h, in memory); the owner's Save as draft / Submit for review button makes them, with the checks run again and one request per proposal; intent ignores negated verbs ("don't submit it"); the request-made-in-this-task exception for submit/withdraw/delete is gone (the user names the request); Stop (owner only; nothing runs after the current step); 👍 / 👎 ratings logged without the answer's text (privacy notice updated); "Printed in:" source links (viewer addresses only, same tab); viewer links in the chat open in the same tab; `list_reports` / `read_report` (`explore`; user-report text warn-only so a planted PDF can't lock anyone out; 6,872 real report pages match no pattern); explain mode on the Topics page and on a report page in the viewer (`_viewer_report` accepts only known reports; instruction-like page text isn't passed on); streamed text cleaned before it's drawn | `dashboard/assistant.py`, `dashboard/ai_chat.py`, `ai/guard.py`, `ai/agent.py`, `ai/verify.py`, `ai/providers.py`, `models/report_text.py`, `dashboard/privacy.py` |
| 2026-11-25 | Welcome lobby retired: sign-in, `/setup` and a bare or refused `next` land on `auth.HOME` (`/topics`, `explore`, which every role has); `/` redirects there for signed-in accounts (signed-out requests still go to `/login` first). No change to permissions or to what `_safe_next` refuses | `dashboard/auth.py`, `dashboard/pages/__init__.py`, `dashboard/factory.py` |
| 2026-11-26 | Customisable Dashboard and Trends → Insights: per-account Dashboard layouts in `workspace.db` (owner-only by the session's user id; every browser value rebuilt by `validate`, non-string values never match; deleted with the account by `retire_account`; privacy notice and §12.1 updated); the Insights scan runs in a background thread over the served data and writes gzipped JSON to `<data>/insights/` (`INSIGHTS_ON_START`); its tab and callbacks need `workspace` like the rest of Trends; Trends' `?measure=`/`?row=` checked against the table's own columns and rows; the sidebar's "show names" choice in session storage. Linked tables (FY2024/FY2025 joined to their history) are registered DataFrames in memory, never written to the database | `models/dashboard_layout.py`, `models/insights.py`, `models/retention.py`, `dashboard/pages/dashboard.py`, `dashboard/insights_view.py`, `dashboard/pages/trends.py`, `dashboard/privacy.py`, `models/table_links.py`, `utils/db.py` |
| 2026-11-24 | AI assistant upgrade: native tool calling (Ollama, OpenAI-compatible, Claude; JSON steps as fallback); reply numbers checked against tool results (`ai/verify.py`), one retry then a warning; `calculate` tool (syntax-tree arithmetic, no code); `open_view` buttons checked against page permissions, with `?pick=`/`?show=` checked on the pages; the pop-up chat on every page, whose shell callbacks check `ai`/`explain` themselves; page context checked, fenced and dropped if instruction-like; `AI_MAX_RUNS_PER_USER` per person; new `explain` permission (every role) for a no-tools "explain this graph" mode with `AI_EXPLAIN_PER_HOUR`; the page a question came from is logged (privacy notice updated) | `ai/agent.py`, `ai/providers.py`, `ai/verify.py`, `ai/calc.py`, `dashboard/ai_chat.py`, `dashboard/assistant.py`, `auth/users.py`, `dashboard/privacy.py` |
| 2026-11-24 | AI assistant: a step's tool arguments are the first JSON object in the model's `args_json` and nothing after it (a local model's trailing text, including invented tool results, is discarded unread); repeat detection compares parsed arguments. Ollama can be told not to think (`AI_THINK`). No change to which tools run, their permission and intent checks, or screening | `ai/agent.py:parse_args`, `ai/providers.py` |
| 2026-11-24 | Viewer opens in the same tab, with Back and Full screen (`assets/viewer.js`: click handlers only, nothing stored or sent). The PDF.js frame gets `allow="fullscreen"`; the Permissions-Policy is unchanged and no new permission or origin is involved | `dashboard/pages/viewer.py`, `dashboard/assets/viewer.js`, `dashboard/sources_view.py` |
| 2026-11-24 | Report template: `/library/template/<name>` (fixed names, `explore`, logged) and Check a PDF (owner-only job, own files or a validated upload, temporary folder, nothing kept) | `models/report_template.py`, `dashboard/sources_view.py`, `dashboard/pages/report_library.py` |
| 2026-11-24 | Report Library, report import, in-dashboard viewer, GraveYard: new permissions `publish` (all), `publish_annual` (root), `manage_library` (admin, root); `DocumentStore` checks every action; PDFs validated (header + opens) and stored by SHA-256; table import only as a draft change request, its extraction stored by SHA-256 and re-verified at approval; `/library/<id>/pdf` (removed reports admin-only) and `/files/graveyard/<id>/download` (`manage_library` via `as_graveyard`); `/viewer` re-checks every query value; PDF.js self-hosted (pinned by SHA-256) with scripting off, no browser storage, same-origin files only, framed only by the dashboard (`/pdfjs/`: X-Frame-Options SAMEORIGIN, frame-ancestors 'self'; everything else still DENY/'none'); reviewers' alert checks `review` itself; deleted accounts' files go to the GraveYard system account (disabled, reserved, unchangeable) instead of being deleted; `UPLOADS_RETENTION_DAYS` default 0; `MAX_REQUEST_MB` default 48. Section 14 items 30–34 | `models/documents.py`, `models/report_import.py`, `models/library.py`, `auth/users.py`, `dashboard/pages/report_library.py`, `dashboard/pages/viewer.py`, `dashboard/viewer_route.py`, `dashboard/sources_view.py`, `dashboard/security.py` |
| 2026-11-23 | Sources and report PDFs: `/source-pdf/<key>` (session + `explore`, key matched against the library's own, file found by its recorded name inside `SOURCE_PDF_DIR`, private 1-hour caching, logged once per file) and `/files/item/<id>/download` (owner-only via `LibraryStore`, inline only for real PDFs); source links in DataTables as markdown without HTML; chat links restricted to exact Flask addresses or in-app paths; report PDFs' SHA-256 checked against extraction | `dashboard/sources_view.py`, `models/sources.py`, `dashboard/security.py`, `dashboard/pages/assistant.py`, `tests/test_sources.py` |
| 2026-11-23 | Sub-page tabs on every page: one clientside callback in the shell shows and hides panels already drawn for the account (no server action, generic pattern ids, so it's in every role's callback map and reveals nothing); `?tab=` treated as untrusted; role-dependent tabs left out of the layout entirely; every callback the tabs added is gated by the page's permission. No change to who can open a page or run an action | `dashboard/components.py`, `dashboard/layout.py`, `dashboard/assets/subpages.js`, `tests/test_subpages.py` |
| 2026-11-23 | Privacy and browser fixes (section 14, items 18–27): audit text copy in its own appended, rotated `logs/audit.log`; browser storage cleared at sign-out (`Clear-Site-Data`, `signin.js`, `auth.js`); public `/privacy` notice and sign-in monitoring notice; no `Server` header; account deletion removes My files, AI attachments and the Drive connection; `UPLOADS_RETENTION_DAYS`; browser-session cookie by default and `__Host-` over HTTPS; self-hosted fonts and a CSP naming only `'self'`; callback map trimmed by permission; ended sessions pruned at start-up. Section 12 rewritten | `auth/audit.py`, `dashboard/auth.py`, `dashboard/privacy.py`, `dashboard/security.py`, `models/retention.py`, `app.py`, `tests/test_privacy.py` |
| 2026-11-23 | Living security model written from a full code review; new findings recorded in section 14 (items 1–9) | `docs/SECURITY_MODEL.md` |
| 2026-11 | AI assistant safeguards expanded: per-run fences, screening with account lock and admin review/unlock, intent checks in code, reply cleaning | `ai/guard.py`, `dashboard/assistant.py`, `auth/users.py:lock` (commit 8557c9b) |
| 2026-11 | Google sign-in (OIDC + PKCE) and Drive (`drive.file`, encrypted refresh tokens); private My files with owner checks | `auth/google.py`, `dashboard/google_auth.py`, `models/library.py` (commit 7957187) |
| 2026-10-28 | Audit and hardening: activity log with HMAC chain, server-side sessions and idle timeout, security headers and hashed CSP, size limit, three-way throttles, password rules, `/setup` proxy check, debugger guard, decompression-bomb guard, `/healthz` trimmed, job ownership, cross-site refusal, CSV formula escaping | see `docs/SECURITY.md` |
