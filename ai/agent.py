"""A tool-using assistant that works with any provider (ai/providers.py).

Each step, the model gets the conversation, the steps it has taken for the
current request and their results, and answers one JSON object: call a tool
(with its arguments) or reply to the user. The loop runs the tool, adds the
result, and asks again, up to `max_steps` times; then it must reply.

This uses only `complete_json`, so the same agent runs on a local Ollama model,
an OpenAI-compatible server or Claude. The tools (dashboard/assistant.py) do the
work, with the signed-in user's permissions; the model only chooses them.

A `Run` executes on a background thread (utils/jobs.py) and records `events`
as it goes, so the chat page can show each step live while the model works.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ai.providers import AIError, Provider
from utils import jobs

MAX_RESULT_CHARS = 3500   # of one tool result, as the model sees it
MAX_HISTORY_CHARS = 9000  # of earlier turns, newest kept


class ToolError(ValueError):
    """A tool refused or failed in a way the model should hear about (and can correct)."""


@dataclass
class ToolResult:
    """What a tool hands back: text for the model, and a summary, charts and links for the chat."""
    text: str                                  # what the model reads
    summary: str = ""                          # one line for the chat ("Found 3 tables")
    charts: list[dict] = field(default_factory=list)   # Plotly figures (JSON) to show in the chat
    links: list[dict] = field(default_factory=list)    # {"href": ..., "label": ...}


@dataclass(frozen=True)
class Tool:
    """A function the model may call, with the argument descriptions it's shown."""
    name: str
    description: str
    params: dict[str, str]                     # argument name -> what it is (shown to the model)
    run: Callable[[dict], ToolResult]


@dataclass
class Event:
    """One thing that happened in a run (a tool step, the reply, or an error), for the chat to show."""
    kind: str                                  # "step" | "reply" | "error"
    text: str = ""
    tool: str = ""
    args: dict = field(default_factory=dict)
    summary: str = ""
    charts: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)


def step_schema(tool_names: list[str]) -> dict:
    """The JSON schema the model's every answer must match: one tool call, or the reply."""
    return {
        "type": "object",
        "properties": {
            "thought": {"type": "string", "description": "One short sentence: what you'll do next and why."},
            "tool": {"type": "string", "enum": [*tool_names, "reply"]},
            "args_json": {"type": "string", "description": "The tool's arguments as a JSON object, e.g. {\"file\": \"sales.xlsx\"}; {} for reply."},
            "reply": {"type": "string", "description": "Your answer to the user when tool is \"reply\"; otherwise empty."},
        },
        "required": ["thought", "tool", "args_json", "reply"],
        "additionalProperties": False,
    }


def describe_tools(tools: list[Tool]) -> str:
    """The tool list as text for the system prompt."""
    lines = []
    for t in tools:
        params = "; ".join(f"{k}: {v}" for k, v in t.params.items()) or "no arguments"
        lines.append(f"- {t.name}: {t.description} Arguments: {params}.")
    return "\n".join(lines)


def transcript(history: list[dict]) -> str:
    """Earlier turns as text, newest kept when long. `history` is the chat page's messages."""
    parts = []
    for m in history:
        if m.get("role") == "user":
            files = f" [attached: {', '.join(m['files'])}]" if m.get("files") else ""
            parts.append(f"USER: {m.get('text', '')}{files}")
        elif m.get("role") == "assistant":
            for s in m.get("steps", []):
                parts.append(f"ASSISTANT used {s['tool']} {json.dumps(s.get('args', {}))} -> {s.get('summary', '')}")
            if m.get("text"):
                parts.append(f"ASSISTANT: {m['text']}")
    text = "\n".join(parts)
    return text if len(text) <= MAX_HISTORY_CHARS else "…" + text[-MAX_HISTORY_CHARS:]


class Run:
    """One request to the assistant: the loop of model steps and tool calls, run on a background thread."""
    def __init__(self, provider: Provider, tools: list[Tool], system: str, history: list[dict], request: str,
                 owner: Any = None, max_steps: int = 8):
        self.provider, self.tools, self.system = provider, {t.name: t for t in tools}, system
        self.history, self.request, self.owner, self.max_steps = history, request, owner, max_steps
        self.events: list[Event] = []
        self.done = False
        self._lock = threading.Lock()

    def snapshot(self) -> tuple[list[Event], bool]:
        """(events so far, finished?) - read by the chat page's poll."""
        with self._lock:
            return list(self.events), self.done

    def _add(self, event: Event) -> None:
        with self._lock:
            self.events.append(event)

    def _prompt(self, steps: list[str], final: bool) -> str:
        earlier = transcript(self.history)
        parts = [f"Earlier in the conversation (already answered):\n{earlier}" if earlier else "This is the start of the conversation.",
                 f"\nThe user's request now:\n{self.request}"]
        if steps:
            parts.append("\nSteps you've taken for this request, with their results:\n" + "\n".join(steps))
        # Restated last: small models lose track of the request behind long tool results.
        parts.append(f"\nRequest: {self.request}")
        parts.append("Now reply to the user about this request (tool \"reply\"): what you found and did." if final else
                     "Decide the next step for this request: call one tool, or reply as soon as the request is done. "
                     "Don't do things the user didn't ask for.")
        return "\n".join(parts)

    def execute(self) -> None:
        """Run the loop to the end; errors become an error event so the chat never waits forever."""
        try:
            self._loop()
        except AIError as exc:
            self._add(Event("error", text=str(exc)))
        except Exception as exc:  # never leave the chat waiting forever
            self._add(Event("error", text=f"Something went wrong: {exc}"))
        finally:
            with self._lock:
                self.done = True

    def _loop(self) -> None:
        steps: list[str] = []
        seen: dict[str, ToolResult] = {}
        repeats = 0
        for n in range(self.max_steps + 1):
            final = n == self.max_steps or repeats >= 2  # going in circles: answer with what it has
            schema = step_schema([] if final else list(self.tools))
            answer = self.provider.complete_json(self.system, self._prompt(steps, final), schema)
            name = str(answer.get("tool", "reply"))
            if final or name == "reply" or name not in self.tools:
                self._add(Event("reply", text=str(answer.get("reply") or answer.get("thought") or "").strip() or "Done."))
                return
            raw = str(answer.get("args_json") or "{}")
            key = f"{name} {raw}"
            args: dict = {}
            try:
                parsed = json.loads(raw) if raw.strip() else {}
                if not isinstance(parsed, dict):
                    raise ToolError("args_json must be a JSON object.")
                args = parsed
                if key in seen:  # the same call again: hand back the same result, and stop if it keeps happening
                    repeats += 1
                    earlier = seen[key]
                    result = ToolResult(text="(You already made this call; same result. Use it, or reply.) " + earlier.text,
                                        summary="Same as before")
                else:
                    result = self.tools[name].run(args)
                    seen[key] = result
            except (ToolError, json.JSONDecodeError) as exc:
                result = ToolResult(text=f"Error: {exc}", summary=f"Couldn't: {exc}")
            except Exception as exc:  # a tool bug: tell the model and the user, keep going
                result = ToolResult(text=f"Error: {exc}", summary=f"Failed: {exc}")
            self._add(Event("step", tool=name, args=args, summary=result.summary or result.text[:120], charts=result.charts, links=result.links))
            text = result.text if len(result.text) <= MAX_RESULT_CHARS else result.text[:MAX_RESULT_CHARS] + " …(cut)"
            steps.append(f"{len(steps) + 1}. {name} {raw} -> {text}")


# --- running in the background ------------------------------------------------------------

_runs: dict[str, Run] = {}
_runs_lock = threading.Lock()


def start(run: Run) -> str:
    """Start `run` in the background; returns its id for polling. A few finished runs are kept for late polls."""
    run_id = jobs.submit(run.execute)
    with _runs_lock:
        _runs[run_id] = run
        for old in [k for k, r in _runs.items() if r.done and k != run_id][:-20]:  # keep a few finished runs
            del _runs[old]
    return run_id


def get(run_id: Optional[str]) -> Optional[Run]:
    """The run with this id, or None. Callers must check `run.owner` themselves."""
    with _runs_lock:
        return _runs.get(run_id or "")
