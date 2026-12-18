"""The chat agent: one model, a few fixed metric tools, a hard step cap. It answers only from metric results and the screen
shows each result's source query. It has no write tool and no free query tool."""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.chat.llm import LLM, LLMError
from app.chat.metrics import METRICS, NOT_AVAILABLE, MetricError, run_metric
from app.chat.mirror import Mirror
from app.chat.prices import USAGE_KEYS

MAX_QUESTION_CHARS = 2000
MAX_HISTORY_TURNS = 10

SYSTEM = """You are the Ask the Accountant assistant of a virtual accounting office. You answer questions about the company's books.

Rules:
- Answer in the language of the user's latest question: English question, English answer; Arabic question, Arabic answer. Account, customer
  and supplier names in another language do not change it, nor do earlier turns. Keep it short and plain; the reader is a manager, not an accountant.
- Every figure must come from a metric result you fetched with a tool in this conversation. Never estimate, never use remembered numbers.
- State the period and that amounts are in the company currency. If the user gave no period, say which period you used.
- If a tool returns an error, fix the call once; if it still fails, say what could not be done.
- Cannot be answered yet: """ + "; ".join(NOT_AVAILABLE) + """. For these say plainly that it cannot be answered yet and give no number:
  no stand-in, proxy, "indicative" or "rough" figure built from other metrics.
- An amount's sign matters: where a result row has a direction, use its words. Never call a negative balance money owed.
- You can only read. You cannot post, change or send anything.
- Today's date is {today}."""


@dataclass
class ChatTurn:
    answer: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    steps: int = 0
    tools: list[str] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=lambda: dict.fromkeys(USAGE_KEYS, 0))
    complete: bool = True  # false = stopped before a final answer
    stopped: str | None = None  # why it stopped early: "steps" (the step cap) or "spend" (the spend cap); none when it answered
    # Every tool call in order, failed ones too (SOW S02 "tool rows"): {"tool", "ok", "ms", "rows", "evidence"}. `evidence` is the index of its
    # result in `evidence` (none when it failed). Holds no figure and no error text: the screen shows the figures from `evidence`.
    calls: list[dict[str, Any]] = field(default_factory=list)


def _ms(started: float) -> int:
    return max(0, round((time.monotonic() - started) * 1000))


def tool_definitions() -> list[dict[str, Any]]:
    return [{"name": m.id, "description": f"{m.title}. {m.description}", "input_schema": m.tool_schema()} for m in METRICS.values()]


def clean_history(history: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Only plain text turns from the browser, alternating, starting with the user. Tool results are never replayed from
    the client, so the browser cannot plant fake evidence."""
    out: list[dict[str, Any]] = []
    for h in history[-MAX_HISTORY_TURNS * 2:]:
        role, text = h.get("role"), (h.get("content") or "").strip()
        if role not in ("user", "assistant") or not text:
            continue
        if out and out[-1]["role"] == role:
            continue
        if not out and role != "user":
            continue
        out.append({"role": role, "content": text[:MAX_QUESTION_CHARS]})
    if out and out[-1]["role"] == "user":
        out.pop()  # the new question follows; two user turns in a row are not allowed
    return out


async def ask(llm: LLM, mirror: Mirror, question: str, history: list[dict[str, str]], *, today: str, max_steps: int,
              context_note: str | None = None, turn: ChatTurn | None = None,
              over_budget: Callable[[dict[str, int]], bool] | None = None) -> ChatTurn:
    """`turn`: pass your own to keep the token counts when the model or the mirror fails half-way (the cost ledger counts them).
    `over_budget(usage)`: asked after each model reply that wants a tool; true stops before the next (paid) call, with complete=False."""
    # The page context goes to the model only, appended to this one question. It is built by the server (never taken from the browser) and is not stored.
    sent = question if not context_note else f"{question}\n\n{context_note}"
    messages = [*clean_history(history), {"role": "user", "content": sent}]
    system = SYSTEM.format(today=today)
    tools = tool_definitions()
    turn = turn if turn is not None else ChatTurn(answer="")
    text = ""
    for _ in range(max_steps):
        reply = await llm.complete(system, messages, tools)
        turn.steps += 1
        for k in turn.usage:
            turn.usage[k] += reply.usage.get(k, 0)
        text = "".join(b.get("text", "") for b in reply.content if b.get("type") == "text").strip()
        uses = [b for b in reply.content if b.get("type") == "tool_use"]
        if not uses:
            turn.answer = text
            return turn
        if over_budget is not None and over_budget(turn.usage):
            turn.complete, turn.stopped, turn.answer = False, "spend", text
            return turn
        messages.append({"role": "assistant", "content": reply.content})
        results = []
        for u in uses:
            name, args = u.get("name", ""), u.get("input") or {}
            started = time.monotonic()
            try:
                # the mirror reader is a blocking HTTP client: run it in a thread so the API keeps serving while it waits
                result = await asyncio.to_thread(run_metric, mirror, name, args)
                turn.tools.append(name)
                turn.evidence.append({**result, "params": args, "title": METRICS[name].title})
                turn.calls.append({"tool": name, "ok": True, "ms": _ms(started), "rows": len(result.get("rows") or []),
                                   "evidence": len(turn.evidence) - 1})
                body, is_error = json.dumps(result, ensure_ascii=False), False
            except MetricError as exc:
                turn.calls.append({"tool": name if name in METRICS else "unknown", "ok": False, "ms": _ms(started), "rows": None, "evidence": None})
                body, is_error = str(exc), True
            results.append({"type": "tool_result", "tool_use_id": u.get("id"), "content": body, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    turn.complete, turn.stopped, turn.answer = False, "steps", text
    return turn
