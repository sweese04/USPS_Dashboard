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
Every provider answers `complete_json(system, user, schema)` with a dict.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional

DEFAULTS = {
    "ollama": ("llama3.1:8b", "http://localhost:11434"),
    "openai": ("", "http://localhost:8000/v1"),
    "anthropic": ("claude-opus-5-5", ""),
}


class AIError(RuntimeError):
    """The model couldn't be reached or didn't return a usable answer; the message is shown to the user."""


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

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
        """Ask the model; return its answer as a dict matching `schema`. Raises AIError."""
        raise AIError("AI is turned off.")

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
            raise AIError(f"{self.label} returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise AIError(f"Couldn't reach {self.label} at {self.base_url or url}: {exc}") from exc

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

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
        """One chat request with the answer constrained to `schema` (Ollama's structured output)."""
        if self.auto_model:
            try:
                self.model = self._pick(self._installed()) or self.model
            except Exception:
                pass  # the request below reports the connection problem
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": schema,  # Ollama constrains the answer to this JSON schema
            "stream": False,
            # Room for a topic's numbers (Ollama's default window is smaller); AI_NUM_CTX raises it for a big model on a server.
            "options": {"temperature": 0.2, "num_ctx": _int_env("AI_NUM_CTX", 8192)},
        }
        think = _bool_env("AI_THINK")
        if think is not None:  # thinking models (qwen3.5, ...) think by default; it's slow on a laptop, so it can be switched off
            payload["think"] = think
        reply = self._post(f"{self.base_url}/api/chat", payload)
        return parse_json(reply.get("message", {}).get("content", ""), self.label)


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

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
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

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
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
            raise AIError(f"Claude returned HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError(f"Couldn't reach the Claude API: {exc}") from exc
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
