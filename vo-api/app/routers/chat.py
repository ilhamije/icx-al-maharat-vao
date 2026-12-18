"""Ask the Accountant. POST /chat: one question, a complete (not streamed) answer with the metric results it used.

Conversations are stored per user (chat_sessions, chat_messages) and are private:
  * every query on a session filters by the signed-in user, and another user's session id answers 404 (so its existence does not leak);
  * the history the model sees is read from the database, never from the browser, so nobody can plant earlier turns;
  * the vendor role has no access to the content, only to counts (GET /chat/metadata);
  * the audit log keeps counts and the session id, never the question or the answer;
  * a conversation idle for VO_CHAT_RETENTION_DAYS is deleted, and its owner may delete it at any time.
Every question writes one cost_ledger row (counts and money, no content) and is refused before any paid call once a spend cap is reached
(app/spend.py). Streaming is not built yet.
"""

import datetime as dt
import logging
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import control, spend
from app.chat import agent
from app.chat.llm import LLM, AnthropicLLM, LLMError
from app.chat.metrics import METRICS
from app.chat.mirror import Json2Mirror, Mirror, MirrorUnavailable
from app.chat.prices import cost_micros
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import ChatMessage, ChatSession, Finding, User, utcnow
from app.permissions import Capability, Role, capabilities_for
from app.sync.status import freshness

log = logging.getLogger("vo.chat")
router = APIRouter(prefix="/chat", tags=["chat"])

# The chat is the "analyst" piece of the Office, which serves the Strategy & BI room (vo-app/lib/officeRooms.ts): its spend counts against that
# department's cap.
CHAT_DEPARTMENT = "bi"
MAX_MESSAGES = 100  # per conversation (50 questions); a longer one asks the user to start a new conversation
MAX_SESSIONS_LISTED = 200
TITLE_CHARS = 60


class ChatContextIn(BaseModel):
    """What the person is looking at (the floating chat's "Context" chip). Only the id is used: the server looks the item up itself, so the
    browser cannot put its own words in front of the model. `label` is accepted for display only and ignored."""

    kind: Literal["finding"]
    id: uuid.UUID
    label: str | None = Field(default=None, max_length=200)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=agent.MAX_QUESTION_CHARS)
    session_id: uuid.UUID | None = None  # none = start a new conversation
    context: ChatContextIn | None = None  # optional: the page the question was asked from


async def context_note(session: AsyncSession, user: User, ctx: ChatContextIn | None) -> str | None:
    """A one-line note for the model about the item on screen, from the database. Nothing for a person who may not view findings, for an
    item that does not exist, or when there is no context."""
    if ctx is None or Capability.VIEW_FINDINGS not in capabilities_for(Role(user.role)):
        return None
    f = await session.get(Finding, ctx.id)
    if f is None:
        return None
    clean = lambda s, n: " ".join(str(s).split())[:n]  # noqa: E731  one line, bounded: a record title is data, never an instruction
    return f"(Context: the person is looking at the finding {clean(f.reference, 80)}, titled \"{clean(f.title_en, 160)}\". Use it only to resolve words like \"this\".)"


class EvidenceOut(BaseModel):
    metric: str
    title: str
    params: dict
    note: str
    truncated: bool
    rows: list[dict]
    source: dict


class ToolCallOut(BaseModel):
    """One tool call of an answer (SOW S02 "tool rows"): which metric, whether it worked, how long it took, how many rows came back."""

    tool: str
    ok: bool
    ms: int
    rows: int | None = None
    evidence: int | None = None  # index into `evidence`; none when the call failed


class DataTimeOut(BaseModel):
    state: str
    data_time: dt.datetime | None = None


class ChatOut(BaseModel):
    answer: str
    complete: bool
    stopped: Literal["steps", "spend"] | None = None  # why an incomplete answer stopped: the step cap or the spend cap
    department: str = CHAT_DEPARTMENT  # who handled it (the routing line); one department today, the Chief of Staff's routing is not built
    calls: list[ToolCallOut] = []
    evidence: list[EvidenceOut]
    data: DataTimeOut
    session_id: uuid.UUID
    title: str


class SpendStateOut(BaseModel):
    """Whether a spend cap stops new questions now. No amounts: anyone who may ask sees this; the money is behind VIEW_CONTROL (GET /spend)."""

    blocked: bool
    cap: Literal["department_monthly", "office_daily"] | None = None
    resets_at: dt.datetime | None = None


class ChatStatusOut(BaseModel):
    available: bool
    metrics: list[str]
    retention_days: int  # idle conversations are deleted after this many days; the screen says so
    spend: SpendStateOut
    paused: bool = False  # the control tower's switch is on: no question is sent to the model until it is resumed


class SessionOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: dt.datetime
    updated_at: dt.datetime
    message_count: int


class StoredMessage(BaseModel):
    role: str
    content: str
    reply: dict | None = None
    at: dt.datetime


class SessionDetail(SessionOut):
    messages: list[StoredMessage]


class MetadataRow(BaseModel):
    """What the vendor may see about the client's conversations: that they exist and how much, never what they say (not even the title)."""

    user_id: uuid.UUID
    email: str
    full_name: str
    sessions: int
    messages: int
    last_active: dt.datetime | None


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


def title_from(question: str) -> str:
    one_line = " ".join(question.split())
    return one_line if len(one_line) <= TITLE_CHARS else one_line[: TITLE_CHARS - 1].rstrip() + "…"


async def own_session(session: AsyncSession, user: User, session_id: uuid.UUID) -> ChatSession:
    """The user's own conversation. Someone else's id and a missing id look the same: 404."""
    row = (await session.execute(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return row


async def purge_expired(session: AsyncSession, now: dt.datetime, days: int) -> int:
    """Delete every conversation (all users) idle for more than `days`. Returns how many. Content is gone; the caller audits the count."""
    cutoff = now - dt.timedelta(days=days)
    ids = list((await session.execute(select(ChatSession.id).where(ChatSession.updated_at < cutoff))).scalars())
    if ids:
        await session.execute(delete(ChatMessage).where(ChatMessage.session_id.in_(ids)))
        await session.execute(delete(ChatSession).where(ChatSession.id.in_(ids)))
    return len(ids)


def spend_refusal(block: spend.Block) -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {
        "code": "spend_cap", "cap": block.cap, "department": block.department, "resets_at": block.resets_at.isoformat(),
        "message": "The spending limit for questions has been reached. Asking works again when it resets."})


@router.get("/status", response_model=ChatStatusOut)
async def chat_status(_: User = Depends(require(Capability.VIEW_DASHBOARDS)), llm: LLM | None = Depends(get_llm),
                      session: AsyncSession = Depends(get_session)) -> ChatStatusOut:
    _, block = await spend.headroom(session, get_settings(), CHAT_DEPARTMENT, utcnow())
    state = SpendStateOut(blocked=False) if block is None else SpendStateOut(blocked=True, cap=block.cap, resets_at=block.resets_at)
    return ChatStatusOut(available=llm is not None, metrics=[m.title for m in METRICS.values()],
                         retention_days=get_settings().chat_retention_days, spend=state, paused=await control.is_paused(session))


@router.get("/metadata", response_model=list[MetadataRow])
async def metadata(_: User = Depends(require(Capability.MANAGE_USERS)), session: AsyncSession = Depends(get_session)) -> list[MetadataRow]:
    """Counts per user for the vendor. No title, no text: the vendor does not read the client's conversations."""
    q = (
        select(User.id, User.email, User.full_name, func.count(func.distinct(ChatSession.id)), func.count(ChatMessage.id), func.max(ChatSession.updated_at))
        .select_from(User)
        .join(ChatSession, ChatSession.user_id == User.id)
        .outerjoin(ChatMessage, ChatMessage.session_id == ChatSession.id)
        .group_by(User.id, User.email, User.full_name)
        .order_by(User.email)
    )
    return [MetadataRow(user_id=r[0], email=r[1], full_name=r[2], sessions=r[3], messages=r[4], last_active=r[5])
            for r in (await session.execute(q)).all()]


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(request: Request, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                        session: AsyncSession = Depends(get_session)) -> list[SessionOut]:
    purged = await purge_expired(session, utcnow(), get_settings().chat_retention_days)
    if purged:
        audit(session, "chat_sessions_purged", request=request, detail={"count": purged, "days": get_settings().chat_retention_days})
        await session.commit()
    q = (
        select(ChatSession, func.count(ChatMessage.id))
        .outerjoin(ChatMessage, ChatMessage.session_id == ChatSession.id)
        .where(ChatSession.user_id == user.id)
        .group_by(ChatSession.id)
        .order_by(ChatSession.updated_at.desc())
        .limit(MAX_SESSIONS_LISTED)
    )
    return [SessionOut(id=s.id, title=s.title, created_at=s.created_at, updated_at=s.updated_at, message_count=n)
            for s, n in (await session.execute(q)).all()]


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(request: Request, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                         session: AsyncSession = Depends(get_session)) -> SessionOut:
    row = ChatSession(user_id=user.id, title="")
    session.add(row)
    await session.flush()
    audit(session, "chat_session_created", user=user, request=request, detail={"session": str(row.id)})
    await session.commit()
    return SessionOut(id=row.id, title=row.title, created_at=row.created_at, updated_at=row.updated_at, message_count=0)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_conversation(session_id: uuid.UUID, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                           session: AsyncSession = Depends(get_session)) -> SessionDetail:
    row = await own_session(session, user, session_id)
    msgs = (await session.execute(select(ChatMessage).where(ChatMessage.session_id == row.id).order_by(ChatMessage.id))).scalars().all()
    return SessionDetail(id=row.id, title=row.title, created_at=row.created_at, updated_at=row.updated_at, message_count=len(msgs),
                         messages=[StoredMessage(role=m.role, content=m.content, reply=m.reply, at=m.created_at) for m in msgs])


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: uuid.UUID, request: Request, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                         session: AsyncSession = Depends(get_session)) -> Response:
    row = await own_session(session, user, session_id)
    n = (await session.execute(delete(ChatMessage).where(ChatMessage.session_id == row.id))).rowcount
    await session.delete(row)
    audit(session, "chat_session_deleted", user=user, request=request, detail={"session": str(row.id), "messages": n})
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


@router.post("", response_model=ChatOut)
async def chat(
    body: ChatIn,
    request: Request,
    user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    llm: LLM | None = Depends(get_llm),
    mirror: Mirror | None = Depends(get_mirror),
) -> ChatOut:
    started = time.monotonic()  # the answer time of the SOW's section 20 ("request to first useful answer"), written as `ms` in the audit event
    if llm is None or mirror is None:
        raise HTTPException(503, "Ask the Accountant is not switched on")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")

    conv: ChatSession | None = None
    prior: list[dict[str, str]] = []
    if body.session_id is not None:
        conv = await own_session(session, user, body.session_id)
        rows = (await session.execute(select(ChatMessage).where(ChatMessage.session_id == conv.id).order_by(ChatMessage.id))).scalars().all()
        if len(rows) >= MAX_MESSAGES:
            raise HTTPException(409, {"code": "conversation_full", "message": "This conversation is long. Start a new conversation."})
        prior = [{"role": m.role, "content": m.content} for m in rows]

    if await control.is_paused(session):  # the control tower's switch: no paid call starts
        raise HTTPException(503, {"code": "paused", "message": "Paused from the control tower. Asking works again when it is resumed."})
    settings = get_settings()
    room, block = await spend.headroom(session, settings, CHAT_DEPARTMENT, utcnow())
    if block is not None:  # refused before any paid call
        audit(session, "spend_cap_hit", user=user, request=request, detail={"cap": block.cap, "department": block.department})
        await session.commit()
        raise spend_refusal(block)

    model = getattr(llm, "model", settings.chat_model)
    turn = agent.ChatTurn(answer="")  # ours, so the tokens of a question that fails half-way are still counted
    try:
        await agent.ask(llm, mirror, body.message.strip(), prior,
                        today=dt.date.today().isoformat(), max_steps=settings.chat_max_steps,
                        context_note=await context_note(session, user, body.context),
                        turn=turn, over_budget=lambda usage: cost_micros(model, usage) >= room)
    except (LLMError, MirrorUnavailable) as exc:
        log.warning("chat failed: %s", exc)
        spend.record(session, user_id=user.id, department=CHAT_DEPARTMENT, purpose="chat", model=model, usage=turn.usage, calls=turn.steps,
                     ok=False, ref=f"chat_session:{conv.id}" if conv else None)
        audit(session, "question_failed", user=user, request=request,
              detail={"reason": type(exc).__name__, "session": str(conv.id) if conv else None, "steps": turn.steps,
                      "ms": elapsed_ms(started), **turn.usage})
        await session.commit()
        raise HTTPException(502, "The assistant could not answer right now. Try again in a moment.") from None

    now = utcnow()
    if conv is None:  # created only after an answer exists, so a failed first question leaves no empty conversation behind
        conv = ChatSession(user_id=user.id, title="")
        session.add(conv)
        await session.flush()
    if not conv.title:
        conv.title = title_from(body.message)
    conv.updated_at = now
    reply = jsonable_encoder({"evidence": turn.evidence, "complete": turn.complete, "stopped": turn.stopped, "department": CHAT_DEPARTMENT,
                              "calls": turn.calls, "data": {"state": fresh.state, "data_time": fresh.data_time}})
    session.add(ChatMessage(session_id=conv.id, role="user", content=body.message.strip(), created_at=now))
    session.add(ChatMessage(session_id=conv.id, role="assistant", content=turn.answer, reply=reply, created_at=now))
    spend.record(session, user_id=user.id, department=CHAT_DEPARTMENT, purpose="chat", model=model, usage=turn.usage, calls=turn.steps,
                 ok=turn.complete, ref=f"chat_session:{conv.id}")
    audit(session, "question_asked", user=user, request=request,
          detail={"chars": len(body.message), "steps": turn.steps, "tools": turn.tools, "complete": turn.complete, "stopped": turn.stopped,
                  "session": str(conv.id), "ms": elapsed_ms(started), **turn.usage})
    await session.commit()
    return ChatOut(answer=turn.answer, complete=turn.complete, stopped=turn.stopped, department=CHAT_DEPARTMENT,
                   calls=[ToolCallOut(**c) for c in turn.calls], evidence=[EvidenceOut(**e) for e in turn.evidence],
                   data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), session_id=conv.id, title=conv.title)
