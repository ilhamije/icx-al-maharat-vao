"""The model client for the chat: Anthropic Messages API over httpx (no extra dependency). `FakeLLM` is what every test uses:
no test may reach the network or spend API money."""

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.chat.prices import USAGE_KEYS

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"

PROVIDER_TEXT_MAX = 200  # the provider's own message, cut: enough for "credit balance is too low" or "not scoped to a workspace"
_KEY_SHAPED = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


class LLMError(Exception):
    """The model could not be reached or refused. On a refusal it carries the provider's own error type and message (known-bugs/007:
    without them the 18 Dec refusal could not be read from the server), cut to PROVIDER_TEXT_MAX characters with anything shaped like a
    key blanked. Never the key, the question or the response body."""

    def __init__(self, message: str, *, status: int | None = None, error_type: str | None = None,
                 provider_message: str | None = None, request_id: str | None = None):
        super().__init__(message)
        self.status, self.error_type, self.provider_message, self.request_id = status, error_type, provider_message, request_id

    def audit_detail(self) -> dict[str, Any]:
        """For the question_failed audit row: only what is known."""
        found = {"status": self.status, "error_type": self.error_type, "error_message": self.provider_message,
                 "request_id": self.request_id}
        return {k: v for k, v in found.items() if v is not None}


def _plain(value: Any, limit: int, key: str) -> str | None:
    """A provider string made safe to log: one line, no key, at most `limit` characters. Anything not a string is dropped."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())  # newlines and control characters out: one log line, one audit value
    if key:
        text = text.replace(key, "[key]")
    text = _KEY_SHAPED.sub("[key]", text)
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text or None


def refusal(resp: httpx.Response, key: str) -> LLMError:
    """The LLMError for a non-200 answer. Reads only `error.type` and `error.message` of the provider's JSON
    ({"type": "error", "error": {"type": ..., "message": ...}}) and the request-id header; a body that is not that shape adds nothing."""
    try:
        data = resp.json()
    except ValueError:  # not JSON (a proxy's HTML page, an empty body): JSONDecodeError and UnicodeDecodeError are both ValueErrors
        data = None
    err = data.get("error") if isinstance(data, dict) else None
    err = err if isinstance(err, dict) else {}
    error_type = _plain(err.get("type"), 60, key)
    message = _plain(err.get("message"), PROVIDER_TEXT_MAX, key)
    request_id = _plain(resp.headers.get("request-id"), 80, key)
    text = f"model returned HTTP {resp.status_code}"
    if error_type:
        text += f" ({error_type})"
    if message:
        text += f": {message}"
    if request_id:
        text += f" [request {request_id}]"
    return LLMError(text, status=resp.status_code, error_type=error_type, provider_message=message, request_id=request_id)


@dataclass
class LLMReply:
    content: list[dict[str, Any]]  # Anthropic content blocks: {"type": "text"|"tool_use", ...}
    stop_reason: str
    usage: dict[str, int] = field(default_factory=dict)


class LLM(Protocol):
    async def complete(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply: ...


class AnthropicLLM:
    def __init__(self, api_key: str, model: str, *, max_tokens: int = 1500, timeout: float = 60.0,
                 client: httpx.AsyncClient | None = None):
        self._key, self.model, self.max_tokens = api_key, model, max_tokens
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def complete(self, system, messages, tools):
        body = {"model": self.model, "max_tokens": self.max_tokens, "system": system, "messages": messages, "tools": tools}
        headers = {"x-api-key": self._key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        try:
            resp = await self._client.post(API_URL, json=body, headers=headers)
        except httpx.TransportError as exc:
            raise LLMError(f"model unreachable ({type(exc).__name__})") from None
        if resp.status_code != 200:
            raise refusal(resp, self._key)
        data = resp.json()
        usage = data.get("usage") or {}
        # all four counts: the cost ledger prices cache writes and reads too (app/chat/prices.py)
        return LLMReply(data.get("content") or [], data.get("stop_reason") or "", {k: int(usage.get(k) or 0) for k in USAGE_KEYS})


class FakeLLM:
    """Replies from a script: each item is a list of content blocks, an LLMReply, or an LLMError to raise. Records what it was sent."""

    def __init__(self, script: list[Any], *, model: str = "claude-sonnet-5-5"):
        self.script, self.calls, self.model = list(script), [], model  # `model` only names the price the ledger uses; nothing is called

    async def complete(self, system, messages, tools):
        self.calls.append({"system": system, "messages": [dict(m) for m in messages], "tools": tools})
        if not self.script:
            raise LLMError("FakeLLM script is empty")
        item = self.script.pop(0)
        if isinstance(item, LLMError):
            raise item
        if isinstance(item, LLMReply):
            return item
        stop = "tool_use" if any(b.get("type") == "tool_use" for b in item) else "end_turn"
        return LLMReply(item, stop, {"input_tokens": 10, "output_tokens": 5})
