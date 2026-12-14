# Switching on Google sign-in and Google Drive

The dashboard ships with Google sign-in and Google Drive saving built in but **switched
off**. Nothing changes until you give it a Google OAuth client. This guide covers making
one, turning it on, and moving people over without locking anyone out.

What you get:

- **Sign in with Google** on the sign-in page, alongside passwords (`AUTH_MODE=both`) or
  instead of them (`AUTH_MODE=google`).
- **Google Drive in My files**: each person can connect their own Drive and use
  **Save to Google Drive** on a report (saved as a PDF) or a spreadsheet (converted to a
  Google Sheet). Files go into a "ChallengeX Analytics" folder in their Drive. Drive saving
  works in every `AUTH_MODE`, including plain passwords, once the client is configured.

## 1. Create the OAuth client (Google Cloud console, about 10 minutes)

Do this with an account that administers your Google Workspace, if you have one.

1. Go to <https://console.cloud.google.com/>, create a project (e.g. "ChallengeX Analytics").
2. **APIs & Services → Library**: enable **Google Drive API**. (Sign-in itself needs no API.)
3. **APIs & Services → OAuth consent screen** (also called *Google Auth Platform → Branding / Audience*):
   - User type **Internal** if everyone is in your Google Workspace: only your organisation
     can use it and Google doesn't need to review the app. Otherwise **External**, and add
     testers while it's in testing.
   - App name, support email, and your organisation's domain.
   - Scopes: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`, and
     `.../auth/drive.file`. **`drive.file` only lets the dashboard see files it creates**
     (never the rest of anyone's Drive), and Google treats it as non-sensitive.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type **Web application**.
   - **Authorized redirect URIs**: the dashboard's address plus `/auth/google/callback`, exactly:
     - production: `https://dashboard.example.org/auth/google/callback`
     - trying it on your own computer: `http://localhost:8050/auth/google/callback`
       (Google allows plain http only for localhost)
   - Create, then copy the **Client ID** and **Client secret**.

## 2. Configure the dashboard

In `.env` (see `.env.example`):

```ini
GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-...
AUTH_MODE=both                       # start here: passwords keep working while you link accounts
GOOGLE_REDIRECT_BASE=https://dashboard.example.org   # leave empty for localhost
GOOGLE_ALLOWED_DOMAINS=example.org   # only your Workspace accounts may sign in
# GOOGLE_SIGNUP_ROLE=viewer          # optional: make a Viewer account on someone's first Google sign-in
```

For anything other than localhost, also serve over HTTPS and set `SESSION_COOKIE_SECURE=true`
(and `BEHIND_PROXY=true` if a reverse proxy terminates HTTPS). Restart the dashboard.

Keep `SECRET_KEY` (or `data/.secret_key`) stable: it also encrypts the stored Drive
connections, so changing it disconnects everyone's Drive (they just connect again).

## 3. Link people to their Google accounts

A Google account signs in as the dashboard account whose **Google email** matches its
verified email. The first Google sign-in then pins that account to Google's permanent
account id, so a later reassignment of the email address can't take the account over.

- **Users page** (administrators): the add and change forms have a *Google email* field
  once Google is configured. Adding someone with a Google email and **no password**
  makes a Google-only account.
- **Command line**: `python -m auth.users link <username> <email>`, or
  `python -m auth.users create <username> --role analyst --email <email> --google-only`.
- With `GOOGLE_SIGNUP_ROLE` set, people from `GOOGLE_ALLOWED_DOMAINS` who have no account
  get one on their first sign-in, with that role (viewer, analyst or reviewer only; never
  an administrator). Without it, anyone not added is told to ask an administrator.

Changing an account's Google email unpins the old Google account and signs the account
out everywhere.

## 4. Switch to Google only (optional)

When every account that should keep working has a Google email (check the *Google email*
column on the Users page; a ✓ means that person has already signed in with Google),
set `AUTH_MODE=google` and restart. The password form disappears and password sign-ins
are refused. **Link root first**: `python -m auth.users link <root-username> <email>`;
the command line keeps working whatever the mode, if you need to fix an account.

On a brand-new install in `AUTH_MODE=google`, the first-run page (`/setup`, from the
dashboard's own computer) asks for root's Google email instead of a password, then sends
you to sign in with that Google account.

## How it's protected

- Authorization-code flow with PKCE, a one-time `state` checked on return (no login CSRF),
  and a `nonce` checked inside the ID token (no replay). The round trip expires after 10 minutes.
- The ID token's RS256 signature is verified against Google's published keys, and its
  issuer, audience (your client id), expiry and `email_verified` are checked.
- `GOOGLE_ALLOWED_DOMAINS` is checked against the token's `hd` claim, which only Google
  Workspace accounts carry, so a personal Google account with a look-alike email can't pass.
- Drive refresh tokens are encrypted at rest; access tokens are never stored. Disconnecting
  revokes the token with Google. If someone removes the app in their Google account, the
  next save says so and asks them to connect again.
- Every Google sign-in (and refusal), Drive connection, save and disconnection is in the
  Activity log.

## What changes for people's privacy

Turning Google on adds Google as an external service: the privacy notice (`/privacy`) says so automatically (it's built from the
running settings), including that the account keeps the Google email it signs in with and that Google confirms each sign-in. Files saved to Drive are under each person's own
Google account and policies; deleting a dashboard account revokes its Drive connection (the files already in Drive stay there).

## If something goes wrong

| Problem | Fix |
|---|---|
| Google says `redirect_uri_mismatch` | The redirect URI in the Google console must be exactly `GOOGLE_REDIRECT_BASE` + `/auth/google/callback` (scheme, host, port and path) |
| "No dashboard account uses <email>" | Add the person's Google email on the Users page (or `python -m auth.users link`), or set `GOOGLE_SIGNUP_ROLE` |
| A personal Gmail account is refused | Expected with `GOOGLE_ALLOWED_DOMAINS` set: only Workspace accounts of those domains carry the `hd` claim |
| Everyone's Drive disconnected after a move | `SECRET_KEY` (or `data/.secret_key`) changed; restore it, or people connect again |
| "Already linked to a different Google account" | An administrator changes the account's Google email (that unpins the old Google account) |
| Locked out after `AUTH_MODE=google` | On the server: `python -m auth.users link <root-username> <email>`, or set `AUTH_MODE=both` and restart |

Code: `auth/google.py` (protocol), `dashboard/google_auth.py` (routes and account matching),
`dashboard/pages/files.py` (Drive panel); tests in `tests/test_google.py` run against a fake Google.
