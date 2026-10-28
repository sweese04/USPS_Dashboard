"""The AI assistant: the agent loop, its tools, and the chat page. Run with: python -m unittest discover -s tests -t ."""
from __future__ import annotations

import base64
import json
import time
import unittest

from ai import agent, providers
from dashboard import assistant as tools
from dashboard.factory import create_app
from tests.support import MOCK, account, signed_in_client
from tests.test_auth import _fire

CSV = b"Mail by class\nClass,2023,2024\nFirst-class mail,45.1,44.0\nMarketing Mail,60.2,58.9\n"


class Scripted(providers.Provider):
    """A stand-in model that answers each step from a script and records what it was asked."""

    name, label = "scripted", "Scripted"

    def __init__(self, steps):
        super().__init__(model="test")
        self.steps, self.prompts, self.schemas = list(steps), [], []

    def status(self):
        return providers.Status(True, "Ready: scripted")

    def complete_json(self, system, user, schema):
        self.prompts.append(user)
        self.schemas.append(schema)
        step = self.steps.pop(0) if self.steps else {"tool": "reply", "reply": "Done."}
        return {"thought": "", "args_json": json.dumps(step.get("args", {})), "reply": step.get("reply", ""), "tool": step["tool"]}


def call(tool, **args):
    return {"tool": tool, "args": args}


class ToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()

    def context(self, role="analyst", chat="a" * 32):
        user = account(self.app, role)
        folder = tools.chat_folder(self.app.server.extensions["cx_uploads"], user, chat)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "mail.csv").write_bytes(CSV)
        return tools.Context(user=user, repo=self.app.repo, data=self.app.data, folder=folder)

    def run_agent(self, ctx, steps, history=None, request="go"):
        provider = Scripted(steps)
        toolset = tools.build_tools(ctx)
        run = agent.Run(provider, toolset, tools.system_prompt(ctx, toolset), history or [], request, owner=ctx.user.id)
        run.execute()
        events, done = run.snapshot()
        self.assertTrue(done)
        return events, provider

    def test_reads_a_file_charts_it_and_drafts_it(self):
        ctx = self.context()
        events, provider = self.run_agent(ctx, [
            call("read_file", file="mail.csv"),
            call("chart_file", file="mail.csv"),
            call("suggest_matches", file="mail.csv"),
            call("draft_table", file="mail.csv", report_id="FY2025", fiscal_year=2025, table_number="9.9", match_title_key="total mail volume to"),
            {"tool": "reply", "reply": "Charted it and saved a draft."},
        ])
        steps = [e for e in events if e.kind == "step"]
        self.assertEqual([e.tool for e in steps], ["read_file", "chart_file", "suggest_matches", "draft_table"])
        self.assertIn("First-class mail: 45.1, 44.0", provider.prompts[1])  # the file's contents reached the model
        self.assertEqual(len(steps[1].charts), 1)
        self.assertEqual({t["name"] for t in steps[1].charts[0]["data"]}, {"First-class mail", "Marketing Mail"})
        self.assertIn("total mail volume to", provider.prompts[3])
        request_id = int(steps[3].links[0]["href"].split("=")[1])
        request = self.app.data.requests.get(request_id)
        self.assertEqual((request.status, request.author), ("draft", "test-analyst"))  # a draft: the user submits, a reviewer approves
        rows = {c["row_label"] for c in request.ops[0]["cells"]}
        self.assertIn("First-Class Mail", rows)  # renamed to the published name
        self.assertEqual(events[-1].text, "Charted it and saved a draft.")

    def test_searches_published_data_and_charts_it(self):
        events, provider = self.run_agent(self.context(), [
            call("search_tables", query="total mail volume"),
            call("table_details", title_key="total mail volume to"),
            call("get_values", title_key="total mail volume to", rows=["Periodicals"]),
            call("chart_data", title="Periodicals", series=[{"title_key": "total mail volume to", "row": "Periodicals"}]),
        ])
        self.assertIn('title_key="total mail volume to"', provider.prompts[1])
        self.assertRegex(provider.prompts[3], r"Periodicals: 2019=[\d.]+")
        self.assertEqual(len(events[3].charts), 1)

    def test_forgives_titles_case_and_placeholders(self):
        events, provider = self.run_agent(self.context(), [
            call("get_values", title_key="Total Mail Volume: FY 2022 to 2024", rows=["first-class mail"], measure="volume"),
            call("read_file", file="mail.csv", sheet="all sheets"),
        ])
        self.assertRegex(provider.prompts[1], r"First-Class Mail: 2019=[\d.]+")  # title → key, case-insensitive row, the only measure
        self.assertIn("Table 0", provider.prompts[2])

    def test_draft_graph_and_permissions(self):
        graph = call("draft_graph", title="Periodicals", topic="Periodicals", question="q", unit="Billions",
                     lines=[{"name": "Periodicals", "title_key": "total mail volume to", "row": "Periodicals"}])
        events, _ = self.run_agent(self.context(), [graph])
        self.assertTrue(events[0].links and events[0].charts)
        events, provider = self.run_agent(self.context("admin", chat="b" * 32), [graph])  # IT can't propose data changes
        self.assertFalse(events[0].links)
        self.assertIn("can't save requests", provider.prompts[1])

    def test_errors_go_back_to_the_model(self):
        events, provider = self.run_agent(self.context(), [
            call("read_file", file="../../users.db"),
            call("get_values", title_key="made up", rows=["x"]),
            {"tool": "chart_file", "args": {"file": "mail.csv"}},
            {"tool": "chart_file", "args": {"file": "mail.csv"}},  # the exact same call again
        ])
        self.assertIn("No attached file called", provider.prompts[1])
        self.assertIn("Unknown title_key", provider.prompts[2])
        self.assertIn("already made this call; same result", provider.prompts[4])
        self.assertEqual(events[-1].kind, "reply")

    def test_step_limit_forces_a_reply_and_history_is_sent(self):
        ctx = self.context()
        history = [{"role": "user", "text": "earlier question"}, {"role": "assistant", "text": "earlier answer", "steps": []}]
        provider = Scripted([call("list_files")] * 3)
        run = agent.Run(provider, tools.build_tools(ctx), "sys", history, "now", max_steps=2)
        run.execute()
        self.assertIn("USER: earlier question", provider.prompts[0])
        self.assertEqual(provider.schemas[-1]["properties"]["tool"]["enum"], ["reply"])  # must answer
        self.assertEqual(run.snapshot()[0][-1].kind, "reply")

    def test_chat_folder_rejects_bad_ids(self):
        with self.assertRaises(ValueError):
            tools.chat_folder(self.app.server.extensions["cx_uploads"], account(self.app, "analyst"), "../x")


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(MOCK)
        cls.app.server.config["PROPAGATE_EXCEPTIONS"] = True
        cls.analyst = signed_in_client(cls.app, "analyst")
        cls.deps = cls.analyst.get("/_dash-dependencies").get_json()

    @classmethod
    def tearDownClass(cls):
        cls.app.db.close()
        providers.use_provider(None)

    def fire(self, client, output, values, changed):
        """Fire the callback triggered by `changed` (several of this page's callbacks write the same stores)."""
        dep_id, prop = changed.split(".")
        deps = [d for d in self.deps if any(i["id"] == dep_id and i["property"] == prop for i in d["inputs"]) and output.split(".")[0] in d["output"]]
        resp = _fire(client, deps, output.split(".")[0], values, changed)
        self.assertIn(resp.status_code, (200, 204), resp.get_data(as_text=True)[:400])
        return resp.get_json()["response"] if resp.status_code == 200 else {}

    def test_viewers_cant_open_it(self):
        resp = _fire(signed_in_client(self.app, "viewer"), self.deps, "_pages_content",
                     {("_pages_location", "pathname"): "/assistant", ("_pages_location", "search"): ""})
        self.assertIn("No access", resp.get_data(as_text=True))

    def test_attach_send_and_watch_it_work(self):
        providers.use_provider(Scripted([call("read_file", file="mail.csv"), call("chart_file", file="mail.csv"),
                                         {"tool": "reply", "reply": "Here's the chart."}]))
        content = "data:text/csv;base64," + base64.b64encode(CSV).decode()
        out = self.fire(self.analyst, "ai-chat.data", {("ai-upload", "contents"): [content], ("ai-upload", "filename"): ["mail.csv"],
                                                       ("ai-pending", "data"): []}, "ai-upload.contents")
        chat, pending = out["ai-chat"]["data"], out["ai-pending"]["data"]
        self.assertEqual(pending, ["mail.csv"])
        out = self.fire(self.analyst, "ai-input.value", {("ai-send", "n_clicks"): 1, ("ai-input", "value"): "Chart this file",
                                                          ("ai-messages", "data"): [], ("ai-chat", "data"): chat, ("ai-pending", "data"): pending},
                        "ai-send.n_clicks")
        run_id, messages = out["ai-run"]["data"], out["ai-messages"]["data"]
        self.assertEqual(messages[0]["files"], ["mail.csv"])
        for _ in range(50):
            out = self.fire(self.analyst, "ai-live.data", {("ai-poll", "n_intervals"): 1, ("ai-run", "data"): run_id, ("ai-messages", "data"): messages},
                            "ai-poll.n_intervals")
            if "ai-messages" in out:
                break
            time.sleep(0.1)
        reply = out["ai-messages"]["data"][-1]
        self.assertEqual(reply["text"], "Here's the chart.")
        self.assertEqual([s["tool"] for s in reply["steps"]], ["read_file", "chart_file"])
        log = json.dumps(self.fire(self.analyst, "ai-log.children", {("ai-messages", "data"): out["ai-messages"]["data"], ("ai-live", "data"): None},
                                   "ai-messages.data"))
        self.assertIn("Here's the chart.", log)
        self.assertIn("ai-chart", log)
        # Another user can't read this run.
        other = signed_in_client(self.app, "reviewer")
        self.assertNotIn("ai-messages", self.fire(other, "ai-live.data", {("ai-poll", "n_intervals"): 1, ("ai-run", "data"): run_id,
                                                                            ("ai-messages", "data"): []}, "ai-poll.n_intervals"))


if __name__ == "__main__":
    unittest.main()
