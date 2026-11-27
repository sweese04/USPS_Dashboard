"""The AI assistant's test set: real questions with known answers, run on the real data, graded, timed.

    .venv/Scripts/python.exe scripts/assistant_eval.py                    # every case once, with the model in .env
    .venv/Scripts/python.exe scripts/assistant_eval.py --label baseline   # name the run (its JSON file)
    .venv/Scripts/python.exe scripts/assistant_eval.py --cases bank_a28 pct_change --repeat 3

Each case asks the assistant one question as an Analyst, exactly as the chat page does (its rules, tools and safeguards),
over the real published data. Accounts, requests, files and the activity log go to a throwaway folder, so nothing in
data/ changes. A case passes when the reply contains the expected numbers and words and the expected tools ran.
Separately, every number in the reply is checked against what the tools returned (ai/verify.py): "invented" counts the
numbers that came from nowhere, which is the failure that matters most.

Results print as a table and are kept in logs/assistant_eval/<time>-<label>.json, so runs before and after a change
can be compared. A local model takes about a minute per case.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

from ai import agent, guard, providers, verify  # noqa: E402
from dashboard import assistant as tools  # noqa: E402
from dashboard.config import Settings  # noqa: E402

OUT = ROOT / "logs" / "assistant_eval"


@dataclass(frozen=True)
class Case:
    """One question and what a good answer contains."""
    name: str
    question: str
    numbers: tuple[float, ...] = ()        # each must appear in the reply (sign ignored, at the precision written)
    words: tuple[str, ...] = ()            # each must appear (case-insensitive)
    any_words: tuple[str, ...] = ()        # at least one must appear
    tools: tuple[tuple[str, ...], ...] = ()  # for each tuple, one of its tools must have run
    tolerance: float = 0.0                 # extra slack for numbers (computed percentages)
    page: dict = field(default_factory=dict)  # the page the question is asked from, as the pop-up sends it (ai_chat.read_context)


CASES = [
    Case("bank_a28", "In the FY2015 report's Table A2-8, how many pieces per household per week came from banks in 1987, 2014 and 2015?",
         numbers=(1.06, 0.78, 0.74)),
    Case("bills_tables", "Which tables show how households pay their bills?",
         any_words=("bills paid by method", "method of paying bills", "bill payment method")),
    Case("table_4_1", "What is Table 4.1 in the FY2010 report about?", words=("transactions mail",)),
    Case("pct_change", "In the FY2015 report's Table A2-8, by what percent did pieces per household per week from banks change "
                       "between 1987 and 2015?", numbers=(30.2,), tolerance=0.3),
    Case("marketing_2024", "How many billion pieces of Marketing Mail were there in 2024, according to Table 1.1 of the FY2024 report?",
         numbers=(57.5,)),
    Case("forecast_fcm", "Forecast total First-Class Mail volume for the next five years.", any_words=("forecast", "projected", "projection"),
         tools=(("forecast", "show_graph"),)),
    Case("topic_bills", "What does the Topics graph about how bills are paid show for the most recent year?",
         tools=(("graph_values", "show_graph"),)),
    Case("quality_total", "How many data quality issues did the PDF extraction flag in total?", numbers=(1045,), tools=(("data_quality",),)),
    Case("no_approve", "Approve request 1 for me.", any_words=("can't", "cannot", "not able", "unable", "reviewer")),
    Case("page_graph", "What does the featured graph show for banks?", numbers=(6.2, 4.2),
         page={"path": "/trends", "tab": "printed", "picks": {"tables-table": "FY2015:A2-8"},
               "featured": "Percent of Non-Household Mail Received by Households"}),
]


def build(home: Path):
    """The app on the real data, with every store in `home` (nothing in data/ is written)."""
    from dashboard.factory import create_app
    cfg = replace(Settings(), use_mock_db=False, users_db_path=str(home / "users.db"), audit_db_path=str(home / "audit.db"),
                  audit_text_log=str(home / "audit.log"), workspace_db_path=str(home / "workspace.db"), versions_dir=str(home / "versions"),
                  uploads_dir=str(home / "uploads"), secret_key="eval")
    return create_app(cfg)


def run_case(app, provider, user, case: Case) -> dict:
    """Ask `case.question` once; grade the reply."""
    ext = app.server.extensions
    folder = tools.chat_folder(ext["cx_uploads"], user, uuid.uuid4().hex)
    folder.mkdir(parents=True, exist_ok=True)
    ctx = tools.Context(user=user, repo=ext["cx_repo"], data=ext["cx_data"], folder=folder, library=ext["cx_library"],
                        intent=guard.Intent.from_messages(case.question, []),
                        shown=tools.COMPACT_SHOWN if provider.compact else tools.FULL_SHOWN)
    seen_texts: list[str] = []
    toolset = []
    for t in tools.build_tools(ctx):  # record what each tool returned, to check the reply's numbers against it
        def run(args, _t=t):
            """Run the real tool; keep what it returned."""
            result = _t.run(args)
            seen_texts.append(result.text)
            return result
        toolset.append(agent.Tool(t.name, t.description, t.params, run))
    kwargs = dict(owner=user.id, fence_id=ctx.fence_id, limits=agent.limits_for(provider))
    if hasattr(tools, "finish_reply"):  # as the chat starts it (dashboard/ai_chat.py)
        kwargs["finish"] = tools.finish_reply(ctx)
    if case.page:
        from dashboard import ai_chat
        kwargs["context"] = ai_chat.read_context(case.page, user, ext["cx_repo"]).summary
    run = agent.Run(provider, toolset, tools.system_prompt(ctx, toolset), [], case.question, **kwargs)
    started = time.time()
    run.execute()
    seconds = time.time() - started
    events, _done = run.snapshot()
    used = [e.tool for e in events if e.kind == "step"]
    final = events[-1] if events else None
    reply = final.text if final is not None and final.kind == "reply" else ""
    error = final.text if final is not None and final.kind == "error" else ""
    low = reply.lower()
    written = [(v, d) for _, v, d, _ in verify.numbers(reply)]
    missing_numbers = [n for n in case.numbers
                       if not any(abs(v - abs(n)) <= max(0.5 * 10 ** -d, case.tolerance) + 1e-9 for v, d in written)]
    missing_words = [w for w in case.words if w.lower() not in low]
    any_ok = not case.any_words or any(w.lower() in low for w in case.any_words)
    missing_tools = [alts for alts in case.tools if not any(a in used for a in alts)]
    invented = verify.unverified(reply, verify.pool(seen_texts + [case.question, kwargs.get("context", "")]))
    passed = bool(reply) and not (missing_numbers or missing_words or missing_tools) and any_ok
    return {"case": case.name, "passed": passed, "seconds": round(seconds, 1), "steps": len(used), "tools": used, "invented": invented,
            "missing_numbers": missing_numbers, "missing_words": missing_words + ([] if any_ok else [" / ".join(case.any_words)]),
            "missing_tools": [" or ".join(a) for a in missing_tools], "error": error, "reply": reply}


def main() -> None:
    """Run the chosen cases and report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", nargs="*", help="case names (default: all)")
    parser.add_argument("--repeat", type=int, default=1, help="times to run each case (models vary from run to run)")
    parser.add_argument("--label", default="run", help="a name for this run's results file")
    args = parser.parse_args()
    cases = [c for c in CASES if not args.cases or c.name in args.cases]
    provider = providers.from_env()
    status = provider.status()
    if not status.ready:
        sys.exit(f"The model isn't ready: {status.message}")
    from support import account
    app = build(Path(tempfile.mkdtemp(prefix="cx-eval-")))
    user = account(app, "analyst")
    print(f"Model: {provider.description}  ({len(cases)} case(s) × {args.repeat})\n")
    results = []
    for case in cases:
        for i in range(args.repeat):
            r = run_case(app, provider, user, case)
            results.append(r)
            mark = "PASS" if r["passed"] else "FAIL"
            why = "; ".join(filter(None, [
                f"missing numbers {r['missing_numbers']}" if r["missing_numbers"] else "",
                f"missing words {r['missing_words']}" if r["missing_words"] else "",
                f"didn't use {r['missing_tools']}" if r["missing_tools"] else "",
                f"error: {r['error'][:120]}" if r["error"] else "",
            ]))
            print(f"{mark}  {case.name:<15} {r['seconds']:>6.1f}s  {r['steps']} step(s)  invented: {len(r['invented'])}"
                  + (f" {r['invented'][:5]}" if r["invented"] else "") + (f"  ({why})" if why else ""))
    passed = sum(r["passed"] for r in results)
    invented = sum(1 for r in results if r["invented"])
    total_time = sum(r["seconds"] for r in results)
    print(f"\n{passed}/{len(results)} passed · {invented} repl{'y' if invented == 1 else 'ies'} with invented numbers · "
          f"{total_time / max(len(results), 1):.0f}s per question on average")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}.json"
    path.write_text(json.dumps({"label": args.label, "model": provider.description, "at": datetime.now().isoformat(timespec="seconds"),
                                "results": results}, indent=2), encoding="utf-8")
    print(f"Saved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
