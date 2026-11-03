"""Google sign-in (OpenID Connect) and Google Drive saving: the protocol side, without Flask.

Off unless GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set (see docs/GOOGLE_SETUP.md
for creating them). The web routes live in dashboard/google_auth.py; this module does:

- Building the authorization URL: authorization-code flow with PKCE (S256), a random
  `state` (CSRF) and, for sign-in, a `nonce` (replay), all kept in the signed session.
- Exchanging the code at Google's token endpoint, server to server.
- Verifying the ID token: RS256 signature against Google's published keys (JWKS, cached),
  issuer, audience (our client id), expiry, nonce, `email_verified`, and the Workspace
  domain (`hd` claim) when GOOGLE_ALLOWED_DOMAINS is set.
- Drive: the refresh token from the "Connect Google Drive" consent, stored encrypted
  (Fernet, key derived from the app's SECRET_KEY) in the users database; access tokens
  are fetched per upload and never stored. Scope is `drive.file`: the dashboard only
  sees files it created, never the rest of the user's Drive.

Every HTTP call goes through `transport`, which tests replace with a fake Google.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
LOGIN_SCOPES = "openid email profile"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
DRIVE_FOLDER = "ChallengeX Analytics"
FOLDER_MIME = "application/vnd.google-apps.folder"
SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
CLOCK_SKEW = 120  # seconds of clock difference tolerated on exp / iat
JWKS_TTL = 3600   # seconds Google's signing keys are cached


class GoogleError(RuntimeError):
    """Google sign-in or Drive failed; the message is fit to show the user."""


class DriveNotConnected(GoogleError):
    """The user hasn't connected Google Drive, or Google no longer honours the connection."""


@dataclass(frozen=True)
class GoogleConfig:
    """What the Google integration needs from Settings (dashboard/config.py)."""

    client_id: str
    client_secret: str
    allowed_domains: tuple[str, ...] = ()  # Workspace domains allowed to sign in; empty: any verified Google account

    @property
    def enabled(self) -> bool:
        """Whether both the client id and secret are set."""
        return bool(self.client_id and self.client_secret)


@dataclass(frozen=True)
class Identity:
    """A verified Google account, from an ID token."""

    sub: str            # Google's stable account id: what accounts are linked by
    email: str
    name: str
    domain: str         # the Workspace domain (`hd`), "" for consumer accounts


# --- HTTP ----------------------------------------------------------------------------


def _urllib_transport(method: str, url: str, data: Optional[bytes] = None, headers: Optional[dict] = None,
                      timeout: float = 20.0) -> tuple[int, bytes]:
    """(status, body) for one HTTPS request. HTTP errors return their status instead of raising."""
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310 (fixed https:// Google URLs only)
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GoogleError(f"The dashboard couldn't reach Google, so the request didn't go through. Please try again in a moment. ({exc})") from exc


# Replaced in tests (tests/test_google.py). Signature: (method, url, data, headers) -> (status, body bytes).
transport: Callable[..., tuple[int, bytes]] = _urllib_transport


def _json(method: str, url: str, *, form: Optional[dict] = None, body: Optional[bytes] = None,
          headers: Optional[dict] = None) -> tuple[int, dict]:
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}
    status, raw = transport(method, url, body, headers or {})
    try:
        return status, json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return status, {}


# --- authorization -------------------------------------------------------------------


def new_flow(purpose: str) -> dict:
    """The secrets for one authorization round trip (kept in the signed session until the callback)."""
    verifier = secrets.token_urlsafe(64)
    return {"purpose": purpose, "state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(24), "verifier": verifier,
            "started": int(time.time())}


def authorization_url(cfg: GoogleConfig, flow: dict, redirect_uri: str, *, login_hint: str = "") -> str:
    """Where to send the browser: Google's consent screen for sign-in ("login") or Drive access ("drive")."""
    challenge = _b64url(hashlib.sha256(flow["verifier"].encode()).digest())
    params = {
        "client_id": cfg.client_id, "redirect_uri": redirect_uri, "response_type": "code", "state": flow["state"],
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    if flow["purpose"] == "drive":
        # offline + consent: Google returns a refresh token, so uploads work after this sign-in ends.
        params.update(scope=f"openid email {DRIVE_SCOPE}", access_type="offline", prompt="consent", include_granted_scopes="true")
    else:
        params.update(scope=LOGIN_SCOPES, nonce=flow["nonce"], prompt="select_account")
        if len(cfg.allowed_domains) == 1:
            params["hd"] = cfg.allowed_domains[0]  # a hint for Google's account picker; the domain is still checked below
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URL}?{urllib.parse.urlencode(params)}"


def exchange_code(cfg: GoogleConfig, code: str, flow: dict, redirect_uri: str) -> dict:
    """Trade the callback's code for tokens (id_token, access_token, and refresh_token for Drive)."""
    status, data = _json("POST", TOKEN_URL, form={
        "code": code, "client_id": cfg.client_id, "client_secret": cfg.client_secret, "redirect_uri": redirect_uri,
        "grant_type": "authorization_code", "code_verifier": flow["verifier"],
    })
    if status != 200 or "id_token" not in data:
        raise GoogleError(f"Google didn't accept the sign-in ({data.get('error_description') or data.get('error') or status}). Please try again.")
    return data


# --- ID token verification -------------------------------------------------------------

_jwks: dict = {"keys": {}, "fetched": 0.0}
_jwks_lock = threading.Lock()


def _signing_key(kid: str):
    """Google's public key with this id, from the (cached) JWKS; refetched once for an unknown id (key rotation)."""
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers

    with _jwks_lock:
        fresh = time.time() - _jwks["fetched"] < JWKS_TTL
        if not fresh or kid not in _jwks["keys"]:
            status, data = _json("GET", JWKS_URL)
            if status != 200 or not isinstance(data.get("keys"), list):
                raise GoogleError("The dashboard couldn't fetch Google's signing keys to check the sign-in. Please try again in a moment.")
            _jwks["keys"] = {k["kid"]: k for k in data["keys"] if k.get("kty") == "RSA" and "kid" in k}
            _jwks["fetched"] = time.time()
        jwk = _jwks["keys"].get(kid)
    if jwk is None:
        raise GoogleError("The sign-in couldn't be verified, because it was signed with a key Google doesn't publish. Please try again.")
    n, e = (int.from_bytes(_b64url_decode(jwk[x]), "big") for x in ("n", "e"))
    return RSAPublicNumbers(e, n).public_key()


def verify_id_token(cfg: GoogleConfig, id_token: str, nonce: Optional[str], now: Optional[float] = None) -> Identity:
    """The Google account an ID token vouches for, after checking every claim that matters. Raises GoogleError."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        head_b64, body_b64, sig_b64 = id_token.split(".")
        header = json.loads(_b64url_decode(head_b64))
        claims = json.loads(_b64url_decode(body_b64))
        signature = _b64url_decode(sig_b64)
    except (ValueError, AttributeError):
        raise GoogleError("The sign-in information from Google couldn't be read. Please try again.") from None
    if header.get("alg") != "RS256":
        raise GoogleError("The sign-in couldn't be verified, because it uses an unexpected signature type.")
    try:
        _signing_key(str(header.get("kid", ""))).verify(signature, f"{head_b64}.{body_b64}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        raise GoogleError("The sign-in couldn't be verified, because its signature doesn't check out.") from None
    now = time.time() if now is None else now
    if claims.get("iss") not in ISSUERS:
        raise GoogleError("The sign-in couldn't be verified, because it wasn't issued by Google.")
    aud = claims.get("aud")
    if aud != cfg.client_id and not (isinstance(aud, list) and cfg.client_id in aud):
        raise GoogleError("The sign-in couldn't be used, because Google issued it for a different application.")
    if float(claims.get("exp", 0)) < now - CLOCK_SKEW or float(claims.get("iat", 0)) > now + CLOCK_SKEW:
        raise GoogleError("The sign-in took too long and expired. Please try again.")
    if nonce is not None and not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
        raise GoogleError("The sign-in didn't match the attempt started on this page. Please try again.")
    if claims.get("email_verified") not in (True, "true") or not claims.get("email"):
        raise GoogleError("That Google account's email address hasn't been verified with Google, so it can't be used to sign in.")
    domain = str(claims.get("hd", "")).lower()
    if cfg.allowed_domains and domain not in cfg.allowed_domains:
        # `hd` is only present for Google Workspace accounts, so a personal account with a look-alike email can't pass.
        raise GoogleError(f"Please sign in with your {' or '.join(cfg.allowed_domains)} Google Workspace account. Personal Google accounts can't be used here.")
    return Identity(sub=str(claims["sub"]), email=str(claims["email"]).lower(), name=str(claims.get("name", "")), domain=domain)


# --- Drive ----------------------------------------------------------------------------

TOKENS_SCHEMA = """
CREATE TABLE IF NOT EXISTS google_tokens (
    user_id        INTEGER PRIMARY KEY,
    email          TEXT    NOT NULL DEFAULT '',
    refresh_token  TEXT    NOT NULL,          -- Fernet-encrypted with a key derived from SECRET_KEY
    folder_id      TEXT,                      -- the "ChallengeX Analytics" folder in their Drive, once made
    created_at     TEXT    NOT NULL
)
"""


class DriveTokens:
    """Each user's Drive connection (one refresh token per user), encrypted at rest, in the users database."""

    def __init__(self, db_path: str | Path, secret: str | bytes):
        from cryptography.fernet import Fernet

        self.path = Path(db_path)
        raw = secret.encode() if isinstance(secret, str) else secret
        self._fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"cx-google-drive-tokens\0" + raw).digest()))
        with closing(self._connect()) as con, con:
            con.execute(TOKENS_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def save(self, user_id: int, refresh_token: str, email: str) -> None:
        """Keep (or replace) a user's Drive connection."""
        with closing(self._connect()) as con, con:
            con.execute("INSERT OR REPLACE INTO google_tokens (user_id, email, refresh_token, folder_id, created_at) VALUES (?, ?, ?, NULL, ?)",
                        (user_id, email, self._fernet.encrypt(refresh_token.encode()).decode(), _now()))

    def get(self, user_id: int) -> Optional[tuple[str, str, Optional[str]]]:
        """(refresh token, email, folder id) for a connected user, or None."""
        from cryptography.fernet import InvalidToken

        with closing(self._connect()) as con:
            row = con.execute("SELECT refresh_token, email, folder_id FROM google_tokens WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        try:
            return self._fernet.decrypt(row[0].encode()).decode(), row[1], row[2]
        except InvalidToken:  # SECRET_KEY changed: the stored token can't be read; treat as not connected
            return None

    def email(self, user_id: int) -> Optional[str]:
        """The Google account a user connected, or None."""
        found = self.get(user_id)
        return found[1] if found else None

    def set_folder(self, user_id: int, folder_id: str) -> None:
        """Remember (or, with "", forget) the user's ChallengeX folder in Drive."""
        with closing(self._connect()) as con, con:
            con.execute("UPDATE google_tokens SET folder_id = ? WHERE user_id = ?", (folder_id, user_id))

    def delete(self, user_id: int) -> None:
        """Forget a user's Drive connection."""
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM google_tokens WHERE user_id = ?", (user_id,))


def access_token(cfg: GoogleConfig, tokens: DriveTokens, user_id: int) -> str:
    """A short-lived Drive access token for the user, from their stored refresh token."""
    found = tokens.get(user_id)
    if found is None:
        raise DriveNotConnected("Google Drive isn't connected yet. Connect it from the Google Drive panel on My files first.")
    status, data = _json("POST", TOKEN_URL, form={
        "client_id": cfg.client_id, "client_secret": cfg.client_secret, "refresh_token": found[0], "grant_type": "refresh_token",
    })
    if status == 400 and data.get("error") == "invalid_grant":  # revoked in their Google account, or expired
        tokens.delete(user_id)
        raise DriveNotConnected("The dashboard's access to your Google Drive was withdrawn, perhaps from your Google account settings. Please connect it again.")
    if status != 200 or "access_token" not in data:
        raise GoogleError(f"Google Drive didn't respond as expected ({data.get('error') or status}). Please try again in a moment.")
    return data["access_token"]


def _app_folder(cfg: GoogleConfig, tokens: DriveTokens, user_id: int, token: str) -> str:
    """The id of the user's "ChallengeX Analytics" Drive folder, made on first upload (drive.file sees only our files)."""
    found = tokens.get(user_id)
    if found and found[2]:
        return found[2]
    auth = {"Authorization": f"Bearer {token}"}
    query = urllib.parse.urlencode({"q": f"name = '{DRIVE_FOLDER}' and mimeType = '{FOLDER_MIME}' and trashed = false", "fields": "files(id)"})
    status, data = _json("GET", f"{DRIVE_FILES_URL}?{query}", headers=auth)
    folders = data.get("files") if status == 200 else None
    if folders:
        folder_id = folders[0]["id"]
    else:
        status, data = _json("POST", f"{DRIVE_FILES_URL}?fields=id", body=json.dumps({"name": DRIVE_FOLDER, "mimeType": FOLDER_MIME}).encode(),
                             headers={**auth, "Content-Type": "application/json"})
        if status != 200 or "id" not in data:
            raise GoogleError(f"The \"{DRIVE_FOLDER}\" folder couldn't be created in your Google Drive ({status}). Please try again.")
        folder_id = data["id"]
    tokens.set_folder(user_id, folder_id)
    return folder_id


def upload(cfg: GoogleConfig, tokens: DriveTokens, user_id: int, name: str, data: bytes, mime: str,
           convert_to: Optional[str] = None, _retry: bool = True) -> dict:
    """Upload a file to the user's ChallengeX folder in Drive; `convert_to` (e.g. SHEETS_MIME) makes it a Google file.

    Returns {"id", "name", "webViewLink"}.
    """
    token = access_token(cfg, tokens, user_id)
    folder = _app_folder(cfg, tokens, user_id, token)
    metadata = {"name": name, "parents": [folder], **({"mimeType": convert_to} if convert_to else {})}
    boundary = f"cx-{uuid.uuid4().hex}"
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    status, result = _json("POST", f"{DRIVE_UPLOAD_URL}?uploadType=multipart&fields=id,name,webViewLink", body=body,
                           headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/related; boundary={boundary}"})
    if status == 404 and _retry:  # the app folder was deleted in Drive: forget it, and try once more (which makes a new one)
        tokens.set_folder(user_id, "")
        return upload(cfg, tokens, user_id, name, data, mime, convert_to, _retry=False)
    if status != 200 or "id" not in result:
        raise GoogleError(f"Google Drive refused the upload ({(result.get('error') or {}).get('message') or status}). Please try again, or download the file instead.")
    return result


def revoke(tokens: DriveTokens, user_id: int) -> None:
    """Disconnect Drive: ask Google to revoke the token (best effort), and forget it here either way."""
    found = tokens.get(user_id)
    tokens.delete(user_id)
    if found:
        try:
            _json("POST", REVOKE_URL, form={"token": found[0]})
        except GoogleError:
            pass


# --- helpers --------------------------------------------------------------------------


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
