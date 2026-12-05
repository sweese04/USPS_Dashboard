"""Send every Dash callback values of the wrong type, as a hand-made request could, and list the ones that crash.

Everything from the browser is untrusted (CLAUDE.md): a callback should answer odd input calmly (a message, or no change),
never with a 500 and a traceback in the log. This builds the app on mock data and, as root (who can reach every callback), a viewer
and an analyst, fires each callback once per kind of junk value in every input and state. It prints the callbacks that
answered 500, with the exception, and exits 1 if there were any.

    .venv/Scripts/python.exe scripts/callback_fuzz.py            # every callback
    .venv/Scripts/python.exe scripts/callback_fuzz.py files-     # only callbacks whose outputs contain "files-"

tests/test_security.py:CallbackFuzzTest runs a quicker sweep (root, two kinds of junk). Pattern-matching inputs (ALL / MATCH) get an empty list, and
callbacks that only run in the browser (clientside) are skipped.
"""
from __future__ import annotations

import json
import logging
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

# Values a hand-made request might put in any input or state, chosen to break code that trusts a widget's type.
JUNK = {"text": "x'\"<>", "dict": {"x": 1}, "list": ["x", {"y": 2}], "huge": 10 ** 18, "negative": -1}
ROLES = ("root", "viewer", "analyst")


def _pattern(component_id) -> bool:
    """Whether a dependency's id is a pattern-matching one (it arrives as a JSON object in the callback map)."""
    return isinstance(component_id, dict) or (isinstance(component_id, str) and component_id.startswith("{"))


def payload(dep: dict, value) -> dict:
    """A /_dash-update-component body for `dep` with `value` in every plain input and state (patterns get [])."""
    def prop(i):
        """One input or state with the junk value (an empty list for pattern-matching ones)."""
        if _pattern(i["id"]):
            return []
        return {"id": i["id"], "property": i["property"], "value": value}

    outputs = [{"id": o.rsplit(".", 1)[0], "property": o.rsplit(".", 1)[1].split("@")[0]} for o in dep["output"].strip(".").split("...")]
    if any(_pattern(o["id"]) for o in outputs):
        return {}
    first = next((i for i in dep["inputs"] if not _pattern(i["id"])), None)
    if first is None:
        return {}
    return {"output": dep["output"], "outputs": outputs if dep["output"].startswith("..") else outputs[0],
            "inputs": [prop(i) for i in dep["inputs"]], "state": [prop(i) for i in dep["state"]],
            "changedPropIds": [f"{first['id']}.{first['property']}"]}


def sweep(app, client, only: str = "") -> list[tuple[str, str, str]]:
    """(output, junk kind, error) for every callback that answered 500 to a junk value. `client` is a function returning a
    freshly signed-in test client: each callback gets its own, since a junk value can sign the account out (Account's "end my
    other sessions", say), and a 401 after that would hide every later crash. A 401 or 403 is reported too."""
    make = client
    deps = make().get("/_dash-dependencies").get_json()
    crashed: list[tuple[str, str, str]] = []
    errors: list[str] = []

    class Catch(logging.Handler):
        """Keeps the exception Flask logs for a 500 (the response itself carries no details), with the app's own line it came from."""
        def emit(self, record):
            """Note the logged error: where in the app it was raised (its last three frames there) and the exception."""
            if not record.exc_info:
                errors.append(record.getMessage())
                return
            frames = [f for f in traceback.extract_tb(record.exc_info[2]) if ".venv" not in f.filename and "site-packages" not in f.filename]
            where = " < ".join(f"{Path(f.filename).relative_to(ROOT)}:{f.lineno}" for f in reversed(frames[-3:])) + " " if frames else "(in a library) "
            errors.append(where + traceback.format_exception_only(*record.exc_info[:2])[-1].strip())

    handler = Catch(level=logging.ERROR)
    app.server.logger.addHandler(handler)
    try:
        for dep in deps:
            if dep.get("clientside_function") or (only and only not in dep["output"]):
                continue
            for kind, value in JUNK.items():
                body = payload(dep, value)
                if not body:
                    break
                errors.clear()
                resp = make().post("/_dash-update-component", data=json.dumps(body), content_type="application/json")
                if resp.status_code >= 500:
                    crashed.append((dep["output"], kind, errors[-1] if errors else f"HTTP {resp.status_code}"))
                elif resp.status_code in (401, 403):
                    crashed.append((dep["output"], kind, f"HTTP {resp.status_code}: the test account lost access (signed out or disabled?)"))
    finally:
        app.server.logger.removeHandler(handler)
    return crashed


def build(role: str = "root"):
    """The app on mock data (temporary accounts, logs and stores), and a function giving a freshly signed-in `role` client."""
    from support import MOCK, signed_in_client

    from dashboard.factory import create_app

    app = create_app(MOCK)
    app.server.config["PROPAGATE_EXCEPTIONS"] = False  # a crash comes back as a 500, as it would in production
    return app, lambda: signed_in_client(app, role)


def main() -> int:
    """Run the sweep and print what crashed."""
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app, _ = build()
    crashed = []
    try:
        for role in ROLES:  # some branches depend on the role (explain mode for viewers, the AI for analysts and up)
            from support import signed_in_client
            crashed += [(f"{output} [{role}]", kind, error) for output, kind, error in
                        sweep(app, lambda role=role: signed_in_client(app, role), sys.argv[1] if len(sys.argv) > 1 else "")]
    finally:
        app.db.close()
    by_output: dict[str, list[str]] = {}
    for output, kind, error in crashed:
        by_output.setdefault(output, []).append(f"{kind}: {error}")
    for output, found in sorted(by_output.items()):
        print(output)
        for line in found:
            print("   ", line[:220])
    print(f"{len(by_output)} callback(s) crashed on junk input.")
    return 1 if by_output else 0


if __name__ == "__main__":
    raise SystemExit(main())
