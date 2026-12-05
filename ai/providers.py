"""Interchangeable language-model providers: one small interface, several back ends.

Which model writes is the deployment's choice, set by environment variables (or .env):

    AI_PROVIDER   none | ollama | openai | anthropic      (default: ollama)
    AI_MODEL      model name, e.g. llama3.1:8b, llama3.1:70b, claude-opus-5-5
    AI_BASE_URL   server address for ollama / openai      (defaults below)
    AI_API_KEY    key for an OpenAI-compatible server; Claude reads ANTHROPIC_API_KEY
    AI_TIMEOUT    seconds to wait for one answer          (default: 600)

- ollama:    a model served by Ollama, on this machine or another (8B on a laptop, 70B on a GPU server).
- openai:    any server speaking the OpenAI-compatible chat API (vLLM, LM Studio, llama.cpp server, ...).
- anthropic: Claude through the Anthropic API (needs the `anthropic` package and an API key).

Ollama and OpenAI-compatible servers are reached with the standard library only.

Two ways to ask, and every provider answers both:

- `complete_json(system, user, schema)`: one answer as a dict matching a JSON schema (AI write-ups, the sheet scan, and
  the assistant's fallback loop for models that can't call tools).
- `chat(system, messages, tools)`: native tool calling, the way the models are trained to use tools. `messages` are in one
  neutral shape (`{"role": "user" | "assistant" | "tool", ...}`, see `Turn` and `ToolCall`) that each provider turns into
  its own API's; the answer is a `Turn` (text and/or tool calls). A provider or model without tool support raises
  `ToolsUnsupported`, and the assistant falls back to `complete_json` steps.

Streaming (AI_STREAM, on unless set to off): `chat(..., on_text=callback)` hands the answer's text to `callback` piece by
piece as the model writes it, so the chat can show a long reply growing instead of all at once. Each provider streams with
its own API (Ollama's NDJSON, OpenAI-style server-sent events, Claude's message stream); tool calls are assembled from the
stream and returned in the `Turn` as usual. A provider whose stream fails falls back to one plain request.

AI_THINK (Ollama thinking models such as qwen3.5): `off`, `final` (think only on the assistant's final answer, the
default the laptop uses), `on`, or unset (the model's own default). The assistant passes `think=` per call; other
callers get "off" for `final`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional

DEFAULTS = {
    "ollama": ("llama3.1:8b", "http://localhost:11434"),
    "openai": ("", "http://localhost:8000/v1"),
    "anthropic": ("claude-opus-5-5", ""),
}


logger = logging.getLogger(__name__)


class AIError(RuntimeError):
    """The model couldn't be reached or didn't return a usable answer; the message is shown to the user.

    Upstream specifics (the server's address, its error text, a network error) go in `detail`, which is logged on the server
    and never shown: they can name internal hosts or echo whatever the AI server sent back (CWE-209)."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail
        if detail:
            logger.warning("AI provider error: %s (%s)", message, detail[:1000])


class ToolsUnsupported(AIError):
    """This provider, server or model can't call tools natively; the assistant falls back to JSON steps."""


def _http_message(label: str, status: int) -> str:
    """What to tell the user about an HTTP error from the AI server (its own error text is only logged, in AIError.detail)."""
    if status in (401, 403):
        return f"{label} refused the dashboard's credentials. An administrator needs to check the AI settings."
    if status == 429:
        return f"{label} is busy or over its usage limit right now. Please try again in a few minutes."
    if status == 404:
        return f"{label} doesn't have the configured model. An administrator needs to check the AI settings."
    if 500 <= status < 600:
        return f"{label} had a problem answering (HTTP {status}). Please try again in a few minutes."
    return f"{label} couldn't answer that request (HTTP {status}). Please try again, or ask an administrator if it keeps happening."


@dataclass
class ToolCall:
    """One tool the model asked to run: its name, its arguments, and the provider's id for the call (when it has one)."""
    name: str
    args: dict
    id: str = ""


@dataclass
class Turn:
    """One answer in `chat`: text, the tools it asked for, and the provider's own message to send back unchanged (Claude's
    thinking blocks must be replayed as they came)."""
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None
    tokens: int = 0  # tokens the call used (prompt and answer), when the provider says; 0 when it doesn't


def _ollama_tokens(reply: dict) -> int:
    """Tokens an Ollama answer used: its prompt_eval_count and eval_count (both are on the last chunk of a stream)."""
    return sum(int(reply.get(k) or 0) for k in ("prompt_eval_count", "eval_count") if isinstance(reply.get(k), (int, float)))


def _openai_tokens(reply: dict) -> int:
    """Tokens a chat-completions answer used (`usage.total_tokens`, when the server sends it)."""
    usage = reply.get("usage") if isinstance(reply, dict) else None
    return int(usage.get("total_tokens") or 0) if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), (int, float)) else 0


@dataclass(frozen=True)
class Status:
    """Whether the provider can answer now, and a message for the user either way."""
    ready: bool
    message: str


class Provider:
    """Base class and the "none" provider (AI turned off). Subclasses implement status() and complete_json()."""
    name = "none"
    label = "No AI"
    compact = False  # True for small local models: the agent then shows them less text at a time (ai/agent.py Limits)
    supports_tools = False  # True when `chat` can call tools natively (cleared for the process if the server says it can't)
    streams = False  # True when `chat` can hand text to `on_text` as it's written (see stream_enabled for the switch)

    def __init__(self, model: str = "", base_url: str = "", api_key: str = "", timeout: float = 600.0, auto_model: bool = False):
        self.model, self.base_url, self.api_key, self.timeout = model, base_url.rstrip("/"), api_key, timeout
        self.auto_model = auto_model  # AI_MODEL wasn't set: a provider may use whichever suitable model is installed

    @property
    def description(self) -> str:
        """"<label> · <model>" for status lines and the activity log."""
        return f"{self.label} · {self.model}" if self.model else self.label

    def status(self) -> Status:
        """Whether AI is usable (always not, for the "none" provider)."""
        return Status(False, "AI is turned off (AI_PROVIDER=none).")

    def complete_json(self, system: str, user: str, schema: dict, think: Optional[bool] = None) -> dict:
        """Ask the model; return its answer as a dict matching `schema`. Raises AIError."""
        raise AIError("AI is turned off.")

    def chat(self, system: str, messages: list[dict], tools: Optional[list[dict]] = None, think: Optional[bool] = None,
             on_text: Optional[Callable[[str], None]] = None) -> Turn:
        """One step of a tool-using conversation. `tools` are {name, description, parameters (JSON schema)}; None means
        the model must answer in text. `on_text`, when given (and the provider streams), receives the answer's text as it's
        written. Raises ToolsUnsupported when native tool calling isn't available."""
        raise ToolsUnsupported(f"{self.label} can't call tools natively.")

    # -- shared helpers ------------------------------------------------------------

    def _post(self, url: str, payload: dict, headers: Optional[dict] = None) -> dict:
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", **(headers or {})}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise AIError(_http_message(self.label, exc.code), detail=f"{url}: HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AIError(f"Couldn't reach {self.label}. Check that it's running, or ask an administrator.",
                          detail=f"{self.base_url or url}: {exc}") from exc

    def _post_lines(self, url: str, payload: dict, headers: Optional[dict] = None) -> Iterator[str]:
        """POST and yield the response's lines as they arrive (a streamed answer). Errors as in `_post`."""
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", **(headers or {})}, method="POST",
        )
        try:
            resp = urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise AIError(_http_message(self.label, exc.code), detail=f"{url}: HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AIError(f"Couldn't reach {self.label}. Check that it's running, or ask an administrator.",
                          detail=f"{self.base_url or url}: {exc}") from exc
        with resp:
            try:
                for raw in resp:
                    line = raw.decode("utf-8", "replace").strip()
                    if line:
                        yield line
            except (TimeoutError, OSError) as exc:
                raise AIError(f"{self.label} stopped answering part-way through. Please try again.", detail=str(exc)) from exc

    def _get(self, url: str, timeout: float = 3.0, headers: Optional[dict] = None) -> dict:
        request = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))


class OllamaProvider(Provider):
    """A model served by Ollama (local or remote), via its HTTP API."""
    name, label = "ollama", "Ollama"
    compact = True  # usually a small model on a laptop, with an 8k-token window

    def _installed(self) -> list[str]:
        return [m.get("name", "") for m in self._get(f"{self.base_url}/api/tags").get("models", [])]

    def _pick(self, names: list[str]) -> Optional[str]:
        """The configured model if installed; with no AI_MODEL set, an installed one (Llama first)."""
        for n in names:
            if n == self.model or n.split(":")[0] == self.model or n == f"{self.model}:latest":
                return n
        if self.auto_model and names:
            return next((n for n in names if n.startswith("llama")), names[0])
        return None

    def status(self) -> Status:
        """Ready when Ollama answers and the configured model (or, with no AI_MODEL, any model) is installed."""
        try:
            names = self._installed()
        except Exception:
            return Status(False, f"Ollama isn't running at {self.base_url}. Install it from ollama.com and start it.")
        picked = self._pick(names)
        if picked is None:
            hint = f" Installed: {', '.join(names)}; set AI_MODEL to one of them." if names else ""
            return Status(False, f"Ollama is running but the model {self.model} isn't downloaded. Run: ollama pull {self.model}.{hint}")
        self.model = picked
        return Status(True, f"Ready: {self.model} on Ollama")

    supports_tools = True

    def _auto(self) -> None:
        if self.auto_model:
            try:
                self.model = self._pick(self._installed()) or self.model
            except Exception:
                pass  # the request reports the connection problem

    def _payload(self, messages: list[dict], think: Optional[bool]) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            # Room for a topic's numbers (Ollama's default window is smaller); AI_NUM_CTX raises it for a big model on a server.
            # num_predict caps one answer (thinking included), so a model that loops stops in about two minutes, not ten.
            "options": {"temperature": 0.2, "num_ctx": _int_env("AI_NUM_CTX", 8192), "num_predict": _int_env("AI_NUM_PREDICT", 4096)},
        }
        think = default_think() if think is None else think
        if think is not None:  # thinking models (qwen3.5, ...) think by default; it's slow on a laptop, so it can be switched off
            payload["think"] = think
        return payload

    def complete_json(self, system: str, user: str, schema: dict, think: Optional[bool] = None) -> dict:
        """One chat request with the answer constrained to `schema` (Ollama's structured output)."""
        self._auto()
        payload = self._payload([{"role": "system", "content": system}, {"role": "user", "content": user}], think)
        payload["format"] = schema  # Ollama constrains the answer to this JSON schema
        reply = self._post(f"{self.base_url}/api/chat", payload)
        return parse_json(reply.get("message", {}).get("content", ""), self.label)

    streams = True

    def chat(self, system: str, messages: list[dict], tools: Optional[list[dict]] = None, think: Optional[bool] = None,
             on_text: Optional[Callable[[str], None]] = None) -> Turn:
        """One step with Ollama's native tool calling (models tagged "tools" in its library); streamed when `on_text` is given."""
        self._auto()
        converted = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "assistant":
                out = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("calls"):
                    out["tool_calls"] = [{"function": {"name": c.name, "arguments": c.args}} for c in m["calls"]]
                converted.append(out)
            elif m["role"] == "tool":
                converted.append({"role": "tool", "content": m.get("content") or "", "tool_name": m.get("name") or ""})
            else:
                converted.append({"role": "user", "content": m.get("content") or ""})
        payload = self._payload(converted, think)
        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
        try:
            if on_text is not None and stream_enabled():
                message = self._stream(payload, on_text)
            else:
                reply = self._post(f"{self.base_url}/api/chat", payload)
                message = dict(reply.get("message") or {}, tokens=_ollama_tokens(reply))
        except AIError as exc:
            if "does not support tools" in f"{exc} {exc.detail}":  # the server's own words are in the logged detail
                raise ToolsUnsupported(f"{self.model} can't call tools natively.") from exc
            raise
        calls = [ToolCall(str((c.get("function") or {}).get("name") or ""), _arguments((c.get("function") or {}).get("arguments")), str(c.get("id") or ""))
                 for c in message.get("tool_calls") or []]
        return Turn(str(message.get("content") or ""), [c for c in calls if c.name], tokens=int(message.get("tokens") or 0))

    def _stream(self, payload: dict, on_text: Callable[[str], None]) -> dict:
        """The streamed answer (NDJSON chunks) put back together as one message; its text goes to `on_text` as it comes."""
        content, calls, tokens = [], [], 0
        for line in self._post_lines(f"{self.base_url}/api/chat", {**payload, "stream": True}):
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            if chunk.get("error"):
                raise AIError(f"{self.label} couldn't answer. Please try again, or ask an administrator if it keeps happening.",
                              detail=str(chunk["error"])[:300])
            message = chunk.get("message") or {}
            piece = str(message.get("content") or "")
            if piece:
                content.append(piece)
                on_text(piece)
            calls += message.get("tool_calls") or []
            if chunk.get("done"):
                tokens = _ollama_tokens(chunk)
                break
        return {"content": "".join(content), "tool_calls": calls, "tokens": tokens}


class OpenAICompatibleProvider(Provider):
    """Any server speaking the OpenAI chat-completions API (vLLM, LM Studio, llama.cpp server, ...)."""
    name, label = "openai", "OpenAI-compatible server"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def status(self) -> Status:
        """Ready when AI_MODEL is set and the server lists its models."""
        if not self.model:
            return Status(False, "Set AI_MODEL to the model your server serves.")
        try:
            self._get(f"{self.base_url}/models", headers=self._headers())
        except Exception:
            return Status(False, f"No OpenAI-compatible server is answering at {self.base_url}.")
        return Status(True, f"Ready: {self.model} at {self.base_url}")

    supports_tools = True

    streams = True

    def chat(self, system: str, messages: list[dict], tools: Optional[list[dict]] = None, think: Optional[bool] = None,
             on_text: Optional[Callable[[str], None]] = None) -> Turn:
        """One step with the chat-completions API's function calling; streamed (server-sent events) when `on_text` is given."""
        converted = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "assistant":
                out = {"role": "assistant", "content": m.get("content") or None}
                if m.get("calls"):
                    out["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                                         for c in m["calls"]]
                converted.append(out)
            elif m["role"] == "tool":
                converted.append({"role": "tool", "tool_call_id": m.get("call_id") or "", "content": m.get("content") or ""})
            else:
                converted.append({"role": "user", "content": m.get("content") or ""})
        payload = {"model": self.model, "messages": converted, "temperature": 0.2}
        if tools:
            payload["tools"] = [{"type": "function", "function": t} for t in tools]
        try:
            if on_text is not None and stream_enabled():
                message = self._stream(payload, on_text)
            else:
                reply = self._post(f"{self.base_url}/chat/completions", payload, self._headers())
                message = dict((reply.get("choices") or [{}])[0].get("message") or {}, tokens=_openai_tokens(reply))
        except AIError as exc:
            said = f"{exc} {exc.detail}"  # the server's own words are in the logged detail
            if tools and "HTTP 400" in said and "tool" in said.lower():
                raise ToolsUnsupported(f"{self.label} can't call tools natively.") from exc
            raise
        calls = [ToolCall(str((c.get("function") or {}).get("name") or ""), _arguments((c.get("function") or {}).get("arguments")),
                          str(c.get("id") or f"call_{i}")) for i, c in enumerate(message.get("tool_calls") or [])]
        return Turn(str(message.get("content") or ""), [c for c in calls if c.name], tokens=int(message.get("tokens") or 0))

    def _stream(self, payload: dict, on_text: Callable[[str], None]) -> dict:
        """The streamed answer (server-sent events) put back together as one message: text deltas go to `on_text`, and
        tool calls are assembled from their fragments (by index: id, name, then the arguments' JSON in pieces)."""
        content, calls, tokens = [], {}, 0
        for line in self._post_lines(f"{self.base_url}/chat/completions", {**payload, "stream": True}, self._headers()):
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            tokens = _openai_tokens(chunk) or tokens  # servers that report usage put it on the last chunk
            delta = ((chunk.get("choices") or [{}])[0] or {}).get("delta") or {}
            piece = str(delta.get("content") or "")
            if piece:
                content.append(piece)
                on_text(piece)
            for fragment in delta.get("tool_calls") or []:
                slot = calls.setdefault(int(fragment.get("index") or 0), {"id": "", "function": {"name": "", "arguments": ""}})
                slot["id"] = fragment.get("id") or slot["id"]
                fn = fragment.get("function") or {}
                slot["function"]["name"] += str(fn.get("name") or "")
                slot["function"]["arguments"] += str(fn.get("arguments") or "")
        return {"content": "".join(content), "tool_calls": [calls[i] for i in sorted(calls)], "tokens": tokens}

    def complete_json(self, system: str, user: str, schema: dict, think: Optional[bool] = None) -> dict:
        """One chat request in JSON mode (retried without it for servers that don't support it)."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system + "\n\nAnswer with one JSON object matching this schema:\n" + json.dumps(schema)},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        try:
            reply = self._post(f"{self.base_url}/chat/completions", payload, self._headers())
        except AIError as exc:
            if "HTTP 400" not in str(exc):
                raise
            payload.pop("response_format")  # not every server supports JSON mode; the schema is in the prompt anyway
            reply = self._post(f"{self.base_url}/chat/completions", payload, self._headers())
        choices = reply.get("choices") or [{}]
        return parse_json(choices[0].get("message", {}).get("content", ""), self.label)


class AnthropicProvider(Provider):
    """Claude through the Anthropic API (the `anthropic` package; key from AI_API_KEY or ANTHROPIC_API_KEY)."""
    name, label = "anthropic", "Claude"

    def _client(self):
        try:
            import anthropic
        except ImportError as exc:
            raise AIError("The anthropic package isn't installed: pip install anthropic") from exc
        return anthropic.Anthropic(timeout=self.timeout, **({"api_key": self.api_key} if self.api_key else {}))

    def status(self) -> Status:
        """Ready when the package is installed and a key is set (no network call)."""
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return Status(False, "The anthropic package isn't installed: pip install anthropic")
        if not (self.api_key or os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
            return Status(False, "Set ANTHROPIC_API_KEY (or AI_API_KEY) to use Claude.")
        return Status(True, f"Ready: {self.model} (Claude)")

    supports_tools = True

    streams = True

    def chat(self, system: str, messages: list[dict], tools: Optional[list[dict]] = None, think: Optional[bool] = None,
             on_text: Optional[Callable[[str], None]] = None) -> Turn:
        """One step of Claude's tool use: tool_use blocks out, tool_result blocks back (all of one turn's results in one
        user message). Claude's own content is replayed unchanged (`Turn.raw`), so its thinking blocks are kept. With
        `on_text`, the message is streamed and its text deltas handed over as they arrive."""
        import anthropic

        converted: list[dict] = []
        results: list[dict] = []
        for m in messages:
            if m["role"] == "tool":
                results.append({"type": "tool_result", "tool_use_id": m.get("call_id") or "", "content": m.get("content") or "",
                                **({"is_error": True} if m.get("error") else {})})
                continue
            if results:
                converted.append({"role": "user", "content": results})
                results = []
            if m["role"] == "assistant":
                content = m.get("raw")
                if content is None:
                    content = ([{"type": "text", "text": m["content"]}] if m.get("content") else []) + [
                        {"type": "tool_use", "id": c.id, "name": c.name, "input": c.args} for c in m.get("calls") or []]
                converted.append({"role": "assistant", "content": content})
            else:
                converted.append({"role": "user", "content": m.get("content") or ""})
        if results:
            converted.append({"role": "user", "content": results})
        extra = {"tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]} if tools else {}
        # If a safety check declines, the API retries on a suitable fallback model in the same call.
        request = dict(model=self.model, max_tokens=16000, system=system, messages=converted,
                       betas=["server-side-fallback-2026-07-01"], fallbacks="default", **extra)
        try:
            response = None
            if on_text is not None and stream_enabled():
                response = self._streamed(request, on_text)
            if response is None:
                response = self._client().beta.messages.create(**request)
        except anthropic.APIStatusError as exc:
            raise AIError(_http_message("Claude", exc.status_code), detail=f"HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("Couldn't reach the Claude API. Check the server's internet connection, or ask an administrator.",
                          detail=str(exc)) from exc
        if response.stop_reason == "refusal":
            raise AIError("Claude declined this request.")
        text = "".join(block.text for block in response.content if block.type == "text")
        calls = [ToolCall(block.name, dict(block.input or {}), block.id) for block in response.content if block.type == "tool_use"]
        usage = getattr(response, "usage", None)
        tokens = sum(int(getattr(usage, k, 0) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                                               "cache_read_input_tokens"))
        return Turn(text, calls, raw=response.content, tokens=tokens)

    def _streamed(self, request: dict, on_text: Callable[[str], None]):
        """The message, streamed: text deltas go to `on_text`; returns the final message (None when this SDK can't stream
        the request, so the caller makes a plain one instead)."""
        try:
            manager = self._client().beta.messages.stream(**request)
        except (TypeError, AttributeError):
            return None
        with manager as stream:
            for event in stream:
                if getattr(event, "type", "") == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                    on_text(event.delta.text)
            return stream.get_final_message()

    def complete_json(self, system: str, user: str, schema: dict, think: Optional[bool] = None) -> dict:
        """One message with structured JSON output."""
        import anthropic

        try:
            response = self._client().beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
                # If a safety check declines, the API retries on a suitable fallback model in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.APIStatusError as exc:
            raise AIError(_http_message("Claude", exc.status_code), detail=f"HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("Couldn't reach the Claude API. Check the server's internet connection, or ask an administrator.",
                          detail=str(exc)) from exc
        if response.stop_reason == "refusal":
            raise AIError("Claude declined to write this section.")
        text = "".join(block.text for block in response.content if block.type == "text")
        return parse_json(text, self.label)


PROVIDERS = {cls.name: cls for cls in (Provider, OllamaProvider, OpenAICompatibleProvider, AnthropicProvider)}


def parse_json(text: str, label: str) -> dict:
    """The answer as a dict; tolerates code fences or chatter around the JSON object."""
    text = (text or "").strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise AIError(f"{label} didn't return JSON.")
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise AIError(f"{label} returned JSON that couldn't be read.") from exc
    if not isinstance(value, dict):
        raise AIError(f"{label} returned JSON that isn't an object.")
    return value


def from_env(env: Optional[dict] = None) -> Provider:
    """The provider the environment asks for."""
    env = os.environ if env is None else env
    name = (env.get("AI_PROVIDER") or "ollama").strip().lower()
    if name not in PROVIDERS:
        name = "none"
    model, base_url = DEFAULTS.get(name, ("", ""))
    return PROVIDERS[name](
        model=env.get("AI_MODEL") or model,
        base_url=env.get("AI_BASE_URL") or base_url,
        api_key=env.get("AI_API_KEY") or "",
        timeout=float(env.get("AI_TIMEOUT") or 600),
        auto_model=not env.get("AI_MODEL"),
    )


_current: Optional[Provider] = None


def get_provider() -> Provider:
    """The provider for this process, made from the environment on first use."""
    global _current
    if _current is None:
        _current = from_env()
    return _current


def use_provider(provider: Optional[Provider]) -> None:
    """Swap the provider (tests; or None to re-read the environment)."""
    global _current
    _current = provider


def stream_enabled() -> bool:
    """AI_STREAM: stream answers as they're written (the default), unless set to off/false/no/0."""
    return _bool_env("AI_STREAM") is not False


def think_setting() -> Optional[str]:
    """AI_THINK as "off", "final" or "on" (true/false and yes/no read as on/off), or None when unset or unrecognised."""
    value = (os.environ.get("AI_THINK") or "").strip().lower()
    if value in ("final", "answer", "last"):
        return "final"
    return {True: "on", False: "off"}.get(_bool_env("AI_THINK"))


def default_think() -> Optional[bool]:
    """Thinking for a call that doesn't choose: on for "on", off for "off" and "final" (only the assistant's final answer
    thinks, and it asks for that itself), the model's own default when unset."""
    return {"on": True, "off": False, "final": False}.get(think_setting() or "")


def _arguments(value: Any) -> dict:
    """A tool call's arguments as a dict (Ollama sends an object, OpenAI-style servers a JSON string)."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed, _end = json.JSONDecoder().raw_decode(value.strip())
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _bool_env(key: str) -> Optional[bool]:
    """A true/false setting from the environment, or None when it's unset or unrecognised (the model's own default applies)."""
    value = (os.environ.get(key) or "").strip().lower()
    return True if value in ("1", "true", "yes", "on") else False if value in ("0", "false", "no", "off") else None


def _int_env(key: str, default: int) -> int:
    """An integer setting from the environment, or `default` when it's unset or not a number."""
    try:
        return int(os.environ.get(key) or default)
    except ValueError:
        return default
