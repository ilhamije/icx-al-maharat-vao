"""Ask the Accountant. POST /chat: one question, a complete (not streamed) answer with the metric results it used.

Conversations are stored per user (chat_sessions, chat_messages) and are private:
  * every query on a session filters by the signed-in user, and another user's session id answers 404 (so its existence does not leak);
  * the history the model sees is read from the database, never from the browser, so nobody can plant earlier turns;
  * the vendor role has no access to the content, only to counts (GET /chat/metadata);
  * the audit log keeps counts and the session id, never the question or the answer;
  * a conversation idle for VO_CHAT_RETENTION_DAYS is deleted, and its owner may delete it at any time.
Every question writes one cost_ledger row (counts and money, no content) and is refused before any paid call once a spend cap is reached
(app/spend.py). Streaming is not built yet.

Chat actions (2026-12-18, plans/chat-actions-design.md): an answer may carry missions or reminders the chat PROPOSED (app/chat/actions.py).
They are private like the conversation: only the asker may confirm or dismiss one (anybody else gets 404), and they are deleted with the
conversation. Confirming re-checks the capability, makes the mission or reminder with the code of POST /missions and POST /reminders
(app/missions_service.py), and is allowed while the office is paused: it is a person's act, not a paid call. VO_CHAT_ACTIONS_ENABLED=false
is the off switch for the actions alone: no propose tool is offered and no card can be confirmed.
Added after the review of 2026-12-18: a card is decided once even when two taps arrive together (a compare-and-set on its state, not only
the row lock, which SQLite ignores), and a due time already past is refused on confirm as well as on proposal (the contract's rule; a card
confirmed days later, or edited to an earlier time, must not make something already overdue).
"""

import datetime as dt
import logging
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from app import control, documents, missions_service, opens, spend
from app.chat import actions as chat_actions
from app.chat import agent
from app.chat.llm import LLM, AnthropicLLM, LLMError
from app.chat.metrics import offered
from app.chat.mirror import Json2Mirror, Mirror, MirrorUnavailable
from app.chat.prices import cost_micros
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import ChatAction, ChatMessage, ChatSession, Finding, User, as_utc, utcnow
from app.permissions import Capability, Role, capabilities_for
from app.routers.missions import MissionIn, ReminderIn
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
    """One tool result. Extra keys pass through (2026-12-18): the document tools add their own beside `rows` (find_invoices: total; invoice:
    header and payments; statement: partner, kind, date_from, date_to, opening, closing, debit, credit). Without this the answer dropped
    them and only the stored conversation had them."""

    model_config = ConfigDict(extra="allow")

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


class ActionOut(BaseModel):
    """A mission or a reminder the chat prepared (app/chat/actions.py). `summary` is what the card shows, in the tool's words: a mission has
    title, department, owner (full name) and owner_id (or null), due_at (UTC), details, reference, proof_needed; a reminder has text and due_at.
    `state` is read from the table each time a conversation is loaded, so a card confirmed later says "confirmed" and names `result_ref`."""

    id: int
    kind: Literal["mission", "reminder"]
    state: Literal["proposed", "confirmed", "dismissed", "expired", "failed"]
    summary: dict
    result_ref: str | None = None  # "M-12" or "R-5" once confirmed
    expires_at: dt.datetime


class ActionDecisionOut(ActionOut):
    mission_id: int | None = None
    reminder_id: int | None = None


class ActionEditsIn(BaseModel):
    """What the person changed on the card before confirming, in the names of POST /missions (the mission form sends them as they are). Send
    only what changes; null empties a field. A mission takes title, department, detail, owner_id, due_at, reference, evidence_needed; a reminder
    takes text and due_at. The final values are checked exactly like POST /missions or POST /reminders checks them."""

    title: str | None = None
    department: str | None = None
    detail: str | None = None
    owner_id: uuid.UUID | None = None
    due_at: AwareDatetime | None = None
    reference: str | None = None
    evidence_needed: str | None = None
    text: str | None = None


EDITABLE = {"mission": ("title", "department", "detail", "owner_id", "due_at", "reference", "evidence_needed"), "reminder": ("text", "due_at")}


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
    actions: list[ActionOut] = []  # what the chat proposed in this answer, each waiting for the person's confirm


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
        await session.execute(delete(ChatAction).where(ChatAction.session_id.in_(ids)))  # its cards hold its words; what they made stays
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
    return ChatStatusOut(available=llm is not None, metrics=[m.title for m in offered(get_settings().chat_documents_enabled)],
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
    cards = (await session.execute(select(ChatAction).where(ChatAction.session_id == row.id, ChatAction.user_id == user.id))).scalars().all()
    now, by_id = utcnow(), {a.id: a for a in cards}

    def with_states(reply: dict | None) -> dict | None:
        """The stored reply with each card's state read from the table now (a card confirmed after the answer says so)."""
        if not reply or not reply.get("actions"):
            return reply
        ids = [a.get("id") for a in reply["actions"] if isinstance(a, dict)]
        return {**reply, "actions": jsonable_encoder([chat_actions.card(by_id[i], now) for i in ids if i in by_id])}

    return SessionDetail(id=row.id, title=row.title, created_at=row.created_at, updated_at=row.updated_at, message_count=len(msgs),
                         messages=[StoredMessage(role=m.role, content=m.content, reply=with_states(m.reply), at=m.created_at) for m in msgs])


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: uuid.UUID, request: Request, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                         session: AsyncSession = Depends(get_session)) -> Response:
    row = await own_session(session, user, session_id)
    await session.execute(delete(ChatAction).where(ChatAction.session_id == row.id))  # its cards hold its words; what they made stays
    n = (await session.execute(delete(ChatMessage).where(ChatMessage.session_id == row.id))).rowcount
    await session.delete(row)
    audit(session, "chat_session_deleted", user=user, request=request, detail={"session": str(row.id), "messages": n})
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def today_text(now: dt.datetime, tz: str) -> str:
    """Today in the office's zone, with its weekday. Decided 2026-12-18 with the chat actions: "by Sunday" and "tomorrow at 10" are read
    from this, and the server's own date (UTC) is a day behind Riyadh between midnight and 03:00 there."""
    return day_text(opens.local_day(now, tz))


def day_text(day: dt.date) -> str:
    """The prompt's date: the office day with its weekday. The chat route takes the day from documents.local_today(), the same day the
    document tools count "overdue" on (merge of the invoices and chat-actions builds, 2026-12-18)."""
    return f"{day.isoformat()} ({WEEKDAYS[day.weekday()]})"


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
    may = capabilities_for(Role(user.role)) if settings.chat_actions_enabled else frozenset()  # switched off: no propose tool is offered
    proposals = chat_actions.ActionContext(session=session, user=user, capabilities=may, tz=settings.sync_tz, session_id=conv.id if conv else None)
    try:
        # The office's date (Asia/Riyadh), the one the document tools count overdue and the statement's default period on (2026-12-18,
        # review): the server clock is UTC, so from 21:00 to 24:00 UTC the prompt said yesterday while the tools said today.
        await agent.ask(llm, mirror, body.message.strip(), prior,
                        today=day_text(documents.local_today()), max_steps=settings.chat_max_steps,
                        context_note=await context_note(session, user, body.context),
                        turn=turn, over_budget=lambda usage: cost_micros(model, usage) >= room,
                        documents=settings.chat_documents_enabled, actions=proposals)
    except (LLMError, MirrorUnavailable) as exc:
        log.warning("chat failed: %s", exc)
        for a in proposals.saved:  # no answer is stored, so no card could ever show them: they go
            await session.delete(a)
        spend.record(session, user_id=user.id, department=CHAT_DEPARTMENT, purpose="chat", model=model, usage=turn.usage, calls=turn.steps,
                     ok=False, ref=f"chat_session:{conv.id}" if conv else None)
        # the provider's own error type and message, when it refused (known-bugs/007); never the question
        provider = exc.audit_detail() if isinstance(exc, LLMError) else {}
        audit(session, "question_failed", user=user, request=request,
              detail={"reason": type(exc).__name__, "session": str(conv.id) if conv else None, "steps": turn.steps,
                      "ms": elapsed_ms(started), **turn.usage, **provider})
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
    for a in proposals.saved:
        a.session_id = conv.id
        audit(session, "chat_action_proposed", user=user, request=request, detail={"action": a.id, "kind": a.kind})  # ids only, never the words
    cards = [chat_actions.card(a, now) for a in proposals.saved]
    reply = jsonable_encoder({"evidence": turn.evidence, "complete": turn.complete, "stopped": turn.stopped, "department": CHAT_DEPARTMENT,
                              "calls": turn.calls, "data": {"state": fresh.state, "data_time": fresh.data_time}, "actions": cards})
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
                   data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), session_id=conv.id, title=conv.title,
                   actions=[ActionOut(**c) for c in cards])


# ---- chat actions: the person's confirm or dismiss ----------------------------------------------------------------------------------


async def own_action(session: AsyncSession, user: User, action_id: int) -> ChatAction:
    """The user's own proposal, locked so a double tap is decided once. Someone else's id and a missing id look the same: 404."""
    row = (await session.execute(select(ChatAction).where(ChatAction.id == action_id, ChatAction.user_id == user.id)
                                 .with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found")
    return row


async def still_open(session: AsyncSession, a: ChatAction, now: dt.datetime) -> None:
    """410 once it has expired (written down the first time it is noticed), 409 with its state once somebody decided it."""
    if chat_actions.state_now(a, now) == "expired":
        if a.state != "expired":
            a.state = "expired"
            await session.commit()
        raise HTTPException(status.HTTP_410_GONE, {"code": "expired", "action": jsonable_encoder(chat_actions.card(a, now))})
    if a.state != "proposed":
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "decided", "state": a.state, "action": jsonable_encoder(chat_actions.card(a, now))})


async def claim(session: AsyncSession, a: ChatAction, state: str, now: dt.datetime) -> None:
    """Decide the card once: change its state only where it is still "proposed" in the database. Of two taps that arrive together, the
    second changes no row and gets what still_open() says now (409 with the state the first gave it). The row lock of own_action() does
    the same on Postgres; this also holds where there is no lock, and a test can prove it. The caller commits; a refusal after this
    (a check of create_mission) rolls it back with the rest."""
    won = (await session.execute(update(ChatAction).where(ChatAction.id == a.id, ChatAction.state == "proposed")
                                 .values(state=state, decided_at=now).execution_options(synchronize_session=False))).rowcount
    if won == 1:
        a.state, a.decided_at = state, now
        return
    try:
        await session.refresh(a)
    except InvalidRequestError:  # deleted with its conversation in the meantime
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found") from None
    await still_open(session, a, now)
    raise HTTPException(status.HTTP_409_CONFLICT, {"code": "decided", "state": a.state, "action": jsonable_encoder(chat_actions.card(a, now))})


def final_values(a: ChatAction, edits: ActionEditsIn | None) -> dict:
    """The proposal with the person's edits on top, in the names of POST /missions or POST /reminders."""
    p = a.payload
    if a.kind == "mission":
        values = {"title": p.get("title"), "department": p.get("department"), "detail": p.get("details"), "owner_id": p.get("owner_id"),
                  "due_at": p.get("due_at"), "reference": p.get("reference"), "evidence_needed": p.get("proof_needed")}
    else:
        values = {"text": p.get("text"), "due_at": p.get("due_at")}
    sent = edits.model_fields_set if edits is not None else set()
    wrong = sorted(sent - set(EDITABLE[a.kind]))
    if wrong:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Not a field of a {a.kind}: {', '.join(wrong)}")
    values.update({k: getattr(edits, k) for k in sent})
    return values


@router.post("/actions/{action_id}/confirm", response_model=ActionDecisionOut)
async def confirm_action(action_id: int, request: Request, edits: ActionEditsIn | None = Body(None),
                         user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                         session: AsyncSession = Depends(get_session)) -> ActionDecisionOut:
    """Make the mission or reminder, once. The capability is checked again now (a role may have changed since the proposal)."""
    a = await own_action(session, user, action_id)
    now = utcnow()
    await still_open(session, a, now)
    if not get_settings().chat_actions_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "actions_off", "message": "Chat actions are switched off"})
    if chat_actions.NEEDS[a.kind] not in capabilities_for(Role(user.role)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")
    values = final_values(a, edits)
    mission_id = reminder_id = None
    try:
        checked = MissionIn(**values, source="chat") if a.kind == "mission" else ReminderIn(**values)
    except ValidationError as exc:  # the same 422 as a bad POST /missions or POST /reminders body
        raise RequestValidationError(exc.errors()) from None
    if checked.due_at is not None and checked.due_at <= now:  # the contract's "a time in the past is refused" (module docstring)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "past", "message": "That time has already passed. Choose a later one."})
    await claim(session, a, "confirmed", now)
    if a.kind == "mission":
        m = await missions_service.create_mission(
            session, actor=user, title=checked.title, detail=checked.detail, department=checked.department, owner_id=checked.owner_id,
            due_at=checked.due_at, reference=checked.reference, evidence_needed=checked.evidence_needed, source="chat", request=request)
        owner = await session.get(User, m.owner_id) if m.owner_id else None
        a.payload = chat_actions.mission_summary(title=m.title, department=m.department, owner=owner, due_at=m.due_at, detail=m.detail,
                                                 reference=m.reference, evidence_needed=m.evidence_needed)  # what was really saved
        mission_id, a.result_ref = m.id, f"M-{m.id}"
    else:
        r = await missions_service.create_reminder(session, user=user, text=checked.text, due_at=checked.due_at)
        a.payload = {"text": r.text, "due_at": as_utc(r.due_at).isoformat()}
        reminder_id, a.result_ref = r.id, f"R-{r.id}"
    made = {"mission": mission_id} if a.kind == "mission" else {"reminder": reminder_id}
    audit(session, "chat_action_confirmed", user=user, request=request, detail={"action": a.id, "kind": a.kind, **made})  # ids only
    await session.commit()
    return ActionDecisionOut(**chat_actions.card(a, now), mission_id=mission_id, reminder_id=reminder_id)


@router.post("/actions/{action_id}/dismiss", response_model=ActionOut)
async def dismiss_action(action_id: int, request: Request, user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
                         session: AsyncSession = Depends(get_session)) -> ActionOut:
    a = await own_action(session, user, action_id)
    now = utcnow()
    await still_open(session, a, now)
    await claim(session, a, "dismissed", now)  # allowed while chat actions are switched off: it makes nothing
    audit(session, "chat_action_dismissed", user=user, request=request, detail={"action": a.id, "kind": a.kind})
    await session.commit()
    return ActionOut(**chat_actions.card(a, now))
