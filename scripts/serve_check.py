"""Serve the dashboard on mock data for visual checks, with test accounts and sample requests.

    python scripts/serve_check.py [port] [--ai] [--live]
        default port 8061; --ai keeps the configured AI model (else AI is off);
        --live serves the real data instead of mock data: a copy of the published versions (data/versions, so the
               version being served is the live one, not the original v0) and of the insights scan

Everything written (accounts, versions, requests, uploads) lives in a throwaway
temp folder, so the real data/ folder is never touched (--live only reads it). Accounts: root, reviewer, analyst,
viewer, admin, all with the password "check-pass-1". Two requests are waiting
for review: a pasted table and a Topics graph. The analyst's My files holds a
folder, a chart, a graph draft and a spreadsheet. Used by scripts/screenshots.py.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
PORT = int(ARGS[0]) if ARGS else 8061
HOME = Path(tempfile.mkdtemp(prefix="cx-check-"))
if "--live" in sys.argv:  # copies, so nothing here can change the real version history
    for name in ("versions", "insights"):
        if (ROOT / "data" / name).is_dir():
            shutil.copytree(ROOT / "data" / name, HOME / name)
os.environ.update(USERS_DB_PATH=str(HOME / "users.db"), SECRET_KEY="check", PORT=str(PORT), HOST="127.0.0.1",
                  USE_MOCK_DB="false" if "--live" in sys.argv else "true",
                  VERSIONS_DIR=str(HOME / "versions"), AUDIT_DB_PATH=str(HOME / "audit.db"), WORKSPACE_DB_PATH=str(HOME / "workspace.db"), UPLOADS_DIR=str(HOME / "uploads"))
if "--ai" not in sys.argv:
    os.environ["AI_PROVIDER"] = "none"
PASSWORD = "check-pass-1"

from auth.users import UserStore  # noqa: E402
from models import changes, tabular  # noqa: E402
from models import indicators as ind  # noqa: E402

users = UserStore(HOME / "users.db")
accounts = {name: users.create(name, PASSWORD, role, name.title()) for name, role in
            (("root", "root"), ("reviewer", "reviewer"), ("analyst", "analyst"), ("viewer", "viewer"), ("admin", "admin"))}

import app  # noqa: E402  (builds the app with the settings above)

data = app.app.data
grid = tabular.detect(tabular.read_paste(
    "Total Mail Volume: FY 2023 to 2025\n(Billions of Pieces)\nClass\t2025\nFirst-Class Mail\t44.0\nMarketing Mail\t59.0\nPeriodicals\t4.1\n"
    "Source: RPW Reports."))
table = changes.add_table(report_id="FY2025", fiscal_year=2025, table_number="1.1", title=grid.title, cells=grid.cells(), units=grid.units,
                          notes=grid.notes, source="upload:pasted table")
graph = ind.with_id(ind.Indicator(
    id="", topic="Mail volume", title="First-Class and Marketing Mail together", question="How much First-Class and Marketing Mail moves in total?",
    unit="Billions of pieces", title_keys=("total mail volume to",),
    lines=(ind.Line("First-Class Mail", rows=("First-Class Mail",)), ind.Line("Marketing Mail", rows=("Marketing Mail",)),
           ind.Line("Both", op="sum", of=("First-Class Mail", "Marketing Mail"))),
), set())
for title, ops, message in (("Add FY2025 total mail volume", [table], "From the FY2025 RPW summary."),
                            ("New graph: First-Class and Marketing Mail together", [changes.put_indicator(graph)], "")):
    problems = [{"message": p.message, "blocking": p.blocking} for p in changes.check(app.app.repo, ops)]
    data.requests.create(accounts["analyst"], kind=changes.kind_of(ops), title=title, message=message, ops=ops, problems=problems,
                         submit=not any(p["blocking"] for p in problems))  # the samples are written for mock data

# The analyst's My files: a folder, a saved chart, a graph draft and a spreadsheet, for screenshots.
import json  # noqa: E402

from dashboard import indicator_view as iv  # noqa: E402
from models.repository import HdsFilters  # noqa: E402

files, analyst = app.app.library, accounts["analyst"]
folder = files.create_folder(analyst, "Mail volume work")
# The sample graph above: built on the mock tables, so the chart has data (the seed Topics graphs have none in mock mode).
figure = json.loads(iv.figure(iv.compute(app.app.repo, graph, None, True, HdsFilters())).to_json())
files.save_json(analyst, "chart", "First-Class and Marketing Mail, with forecast", figure, parent_id=folder.id, meta={"page": "topic"})
files.save_json(analyst, "graph", graph.title, {"lines": [line.__dict__ for line in graph.lines], "title": graph.title, "topic": graph.topic,
                                               "question": graph.question, "unit": graph.unit, "display": "chart", "percent": []})
files.save_bytes(analyst, "sheet", "FY2025 volumes.csv", b"Class,2025\nFirst-Class Mail,44.0\nMarketing Mail,59.0\n", meta={"filename": "volumes.csv"})

# The Report Library: a report the analyst built and published (unreviewed, so reviewers see the alert), a copy of it in
# their My files, and a mock FY2026 annual report root added, ready for its tables to be extracted (mock data only).
if "--live" not in sys.argv:
    from utils.mock_data import SAMPLE_TABLES, mock_report_pdf  # noqa: E402

    built = mock_report_pdf("Mail volume trends, 2026 (analyst brief)", SAMPLE_TABLES[:1])
    files.save_bytes(analyst, "report", "Mail volume trends, 2026", built, parent_id=folder.id)
    app.app.documents.publish(analyst, built, filename="mail-volume-trends-2026.pdf", title="Mail volume trends, 2026",
                              summary="A short brief on First-Class and Marketing Mail volumes received by households.",
                              topic="Mail volume", fiscal_year=2025)
    app.app.documents.publish(accounts["root"], mock_report_pdf("Household Diary Study FY2026 (mock)", SAMPLE_TABLES),
                              filename="HDS-FY2026-mock.pdf", title="Household Diary Study FY2026 (mock)", category="annual",
                              fiscal_year=2026, report_id="FY2026")

print(f"Accounts in {HOME}; password {PASSWORD}", flush=True)
app.main()
