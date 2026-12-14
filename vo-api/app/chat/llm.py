"""The model client for the chat: Anthropic Messages API over httpx (no extra dependency). `FakeLLM` is what every test uses:
no test may reach the network or spend API money."""

from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.chat.prices import USAGE_KEYS

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class LLMError(Exception):
    """The model could not be reached or refused. The message never contains the key or the response body."""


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
            raise LLMError(f"model returned HTTP {resp.status_code}")
        data = resp.json()
        usage = data.get("usage") or {}
        # all four counts: the cost ledger prices cache writes and reads too (app/chat/prices.py)
        return LLMReply(data.get("content") or [], data.get("stop_reason") or "", {k: int(usage.get(k) or 0) for k in USAGE_KEYS})


class FakeLLM:
    """Replies from a script: each item is a list of content blocks (or an LLMReply). Records what it was sent."""

    def __init__(self, script: list[Any], *, model: str = "claude-sonnet-5-5"):
        self.script, self.calls, self.model = list(script), [], model  # `model` only names the price the ledger uses; nothing is called

    async def complete(self, system, messages, tools):
        self.calls.append({"system": system, "messages": [dict(m) for m in messages], "tools": tools})
        if not self.script:
            raise LLMError("FakeLLM script is empty")
        item = self.script.pop(0)
        if isinstance(item, LLMReply):
            return item
        stop = "tool_use" if any(b.get("type") == "tool_use" for b in item) else "end_turn"
        return LLMReply(item, stop, {"input_tokens": 10, "output_tokens": 5})
