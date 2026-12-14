"""Try the AI assistant against the configured model (AI_PROVIDER / AI_MODEL) on mock data, printing each step.

    python scripts/assistant_trial.py

Everything lives in a throwaway temp folder: a small CSV is attached to a chat,
and the assistant is given a few tasks. Use it to see whether a model follows the
tool protocol well enough before relying on it.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HOME = Path(tempfile.mkdtemp(prefix="cx-trial-"))
os.environ.setdefault("USERS_DB_PATH", str(HOME / "users.db"))

from ai import agent, providers  # noqa: E402
from dashboard import assistant as tools  # noqa: E402
from dashboard.config import Settings  # noqa: E402
from dashboard.factory import create_app  # noqa: E402

TASKS = [
    "I attached mail.csv. Read it and draw a chart of it.",
    "Find the published table about total mail volume and chart First-Class Mail and Periodicals over the years.",
]
CSV = b"Mail by class\nClass,2023,2024\nFirst-class mail,45.1,44.0\nMarketing Mail,60.2,58.9\nPeriodicals,4.3,4.1\n"


def main() -> None:
    """Build a mock-data app with a throwaway analyst account and an attached CSV, then run each task in TASKS through the
    configured model, printing every step."""
    app = create_app(replace(Settings(), use_mock_db=True, users_db_path=str(HOME / "users.db"), secret_key="trial"))
    user = app.users.create("trial", "trial-pass-1", "analyst", "Trial")
    folder = tools.chat_folder(app.server.extensions["cx_uploads"], user, "c" * 32)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "mail.csv").write_bytes(CSV)
    provider = providers.get_provider()
    print(f"Model: {provider.description} — {provider.status().message}\n")
    ctx = tools.Context(user=user, repo=app.repo, data=app.data, folder=folder)
    toolset = tools.build_tools(ctx)
    history: list[dict] = []
    for task in TASKS:
        print(f"USER: {task}")
        started = time.perf_counter()
        run = agent.Run(provider, toolset, tools.system_prompt(ctx, toolset), history, task, owner=user.id)
        run.execute()
        events, _ = run.snapshot()
        steps = []
        for e in events:
            if e.kind == "step":
                print(f"  [{e.tool}] {e.args} -> {e.summary}{'  (+chart)' if e.charts else ''}")
                steps.append({"tool": e.tool, "args": e.args, "summary": e.summary})
            else:
                print(f"  {e.kind.upper()}: {e.text}")
        print(f"  ({time.perf_counter() - started:.0f} s)\n")
        history += [{"role": "user", "text": task}, {"role": "assistant", "steps": steps, "text": events[-1].text}]
    app.db.close()


if __name__ == "__main__":
    main()
