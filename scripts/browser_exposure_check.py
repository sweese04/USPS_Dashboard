"""What a browser sees: signs in on a mock app and prints the cookie (decoded), response headers, the callback map and what answers without a session.

    .venv/Scripts/python.exe scripts/browser_exposure_check.py
"""
import base64, json, re, sys, zlib, logging
sys.path.insert(0, ".")
logging.disable(logging.CRITICAL)
from tests.support import MOCK, account, PASSWORD
from dashboard.factory import create_app

app = create_app(MOCK)
user = account(app, "analyst")
c = app.server.test_client()
r = c.get("/login")
csrf = re.search(rb'name="csrf" value="([^"]+)"', r.data).group(1).decode()
print("GET /login Set-Cookie:", r.headers.getlist("Set-Cookie"))
r = c.post("/login", data={"username": user.username, "password": PASSWORD, "csrf": csrf, "next": "/"})
cookies = r.headers.getlist("Set-Cookie")
print("POST /login status", r.status_code)
for ck in cookies:
    print("Set-Cookie:", ck[:60] + "...", "| attrs:", "; ".join(p.strip() for p in ck.split(";")[1:]))
val = cookies[-1].split(";")[0].split("=", 1)[1]
payload = val.split(".")
data = payload[1] if val.startswith(".") else payload[0]
raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
if val.startswith("."):
    raw = zlib.decompress(raw)
print("Decoded session cookie contents (readable by anyone holding the cookie):")
print(json.dumps(json.loads(raw), indent=1))
r = c.get("/dashboard")
print("\nGET /dashboard headers:")
for k, v in r.headers.items():
    print(f"  {k}: {v[:110]}")
r = c.get("/_dash-dependencies")
deps = r.get_json()
outs = sorted({d["output"].split(".")[0].strip(".") for d in deps})
print("\n/_dash-dependencies callbacks visible to an analyst:", len(deps))
print("  includes admin-page ids:", [o for o in outs if o.startswith(("users-", "audit-", "..users", "..audit"))][:8])
r = c.get("/logout")
print("\nGET /logout headers:", {k: v for k, v in r.headers.items() if k.lower() in ("set-cookie", "clear-site-data", "location")})
r2 = app.server.test_client().get("/_dash-layout")
print("unauthenticated /_dash-layout:", r2.status_code)
print("unauthenticated /assets/styles.css:", app.server.test_client().get("/assets/styles.css").status_code)
print("unauthenticated /healthz:", app.server.test_client().get("/healthz").get_json())
