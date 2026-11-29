"""Ask the Accountant. POST /chat: one question, a plain-text history from the browser, a complete (not streamed) answer with the
metric results it used. Streaming and a stored history are not built yet. The question text is NOT written to the audit log
(counts, tools and token use are)."""

import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat import agent
from app.chat.llm import LLM, AnthropicLLM, LLMError
from app.chat.metrics import METRICS
from app.chat.mirror import Json2Mirror, Mirror, MirrorUnavailable
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import User
from app.permissions import Capability
from app.sync.status import freshness

log = logging.getLogger("vo.chat")
router = APIRouter(prefix="/chat", tags=["chat"])


class HistoryItem(BaseModel):
    role: str = Field(max_length=12)
    content: str = Field(max_length=agent.MAX_QUESTION_CHARS)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=agent.MAX_QUESTION_CHARS)
    history: list[HistoryItem] = Field(default_factory=list, max_length=agent.MAX_HISTORY_TURNS * 2)


class EvidenceOut(BaseModel):
    metric: str
    title: str
    params: dict
    note: str
    truncated: bool
    rows: list[dict]
    source: dict


class DataTimeOut(BaseModel):
    state: str
    data_time: dt.datetime | None = None


class ChatOut(BaseModel):
    answer: str
    complete: bool
    evidence: list[EvidenceOut]
    data: DataTimeOut


class ChatStatusOut(BaseModel):
    available: bool
    metrics: list[str]


def get_llm() -> LLM | None:
    s = get_settings()
    if not s.chat_ready:
        return None
    return AnthropicLLM(s.anthropic_api_key.get_secret_value(), s.chat_model, max_tokens=s.chat_max_tokens, timeout=s.chat_timeout_seconds)


def get_mirror() -> Mirror | None:
    s = get_settings()
    if not s.chat_ready:
        return None
    return Json2Mirror(s.sync_mirror_url, s.sync_mirror_db, s.sync_mirror_key.get_secret_value())


@router.get("/status", response_model=ChatStatusOut)
async def chat_status(_: User = Depends(require(Capability.VIEW_DASHBOARDS)), llm: LLM | None = Depends(get_llm)) -> ChatStatusOut:
    return ChatStatusOut(available=llm is not None, metrics=[m.title for m in METRICS.values()])


@router.post("", response_model=ChatOut)
async def chat(
    body: ChatIn,
    request: Request,
    user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    llm: LLM | None = Depends(get_llm),
    mirror: Mirror | None = Depends(get_mirror),
) -> ChatOut:
    if llm is None or mirror is None:
        raise HTTPException(503, "Ask the Accountant is not switched on")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        turn = await agent.ask(llm, mirror, body.message.strip(), [h.model_dump() for h in body.history],
                               today=dt.date.today().isoformat(), max_steps=get_settings().chat_max_steps)
    except (LLMError, MirrorUnavailable) as exc:
        log.warning("chat failed: %s", exc)
        audit(session, "question_failed", user=user, request=request, detail={"reason": type(exc).__name__})
        await session.commit()
        raise HTTPException(502, "The assistant could not answer right now. Try again in a moment.") from None
    audit(session, "question_asked", user=user, request=request,
          detail={"chars": len(body.message), "steps": turn.steps, "tools": turn.tools, "complete": turn.complete, **turn.usage})
    await session.commit()
    return ChatOut(answer=turn.answer, complete=turn.complete, evidence=[EvidenceOut(**e) for e in turn.evidence],
                   data=DataTimeOut(state=fresh.state, data_time=fresh.data_time))
