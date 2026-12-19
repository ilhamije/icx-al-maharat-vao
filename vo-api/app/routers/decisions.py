"""The decision log (SOW S06, "who decided what, when"; 2026-12-19). No model, no cost, nothing sent, nothing written to Odoo.

Everybody with view_missions reads the log; work_missions records a decision and withdraws one. A decision is never edited: one that no longer
holds is withdrawn with a reason, and both stay readable. It may link to the mission it concerns and to the messenger message it came from
(only a message the person can read: app/missions_service.readable_message). The audit log gets ids only, never the text."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.documents import local_today
from app.missions_service import clean, get_mission, readable_message
from app.models import Decision, Message, Mission, User, as_utc, utcnow
from app.permissions import Capability

router = APIRouter(tags=["decisions"])
VIEW, WORK = require(Capability.VIEW_MISSIONS), require(Capability.WORK_MISSIONS)
MAX_LISTED = 500


def _text(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)]


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class MissionRefOut(BaseModel):
    id: int
    title: str  # missions are read by the same people as decisions (view_missions)


class MessageRefOut(BaseModel):
    """Ids only: a conversation is for its members, the log for everyone who sees missions (the messenger answers others 404)."""

    id: int
    conversation_id: int
    parent_id: int | None


class WithdrawnOut(BaseModel):
    at: dt.datetime
    by: str
    reason: str


class DecisionOut(BaseModel):
    id: int
    text: str
    decided_by: PersonOut
    decided_on: dt.date
    standing: bool
    context: str | None
    mission: MissionRefOut | None  # null when it names none, or once that mission is gone
    message: MessageRefOut | None  # null when it came from no message, or once the retention purge deleted it
    recorded_by: str
    recorded_at: dt.datetime
    withdrawn: WithdrawnOut | None


class LogOut(BaseModel):
    items: list[DecisionOut]
    people: list[PersonOut]  # who can be named as the one who decided: every active account
    today: dt.date  # the office's day (Riyadh): the latest date a decision may carry
    truncated: bool


class DecisionIn(BaseModel):
    text: _text(500)
    decided_by: uuid.UUID | None = None  # left out: the person recording it
    decided_on: dt.date | None = None  # left out: today (Riyadh)
    standing: bool = False
    context: str | None = Field(None, max_length=120)
    mission_id: int | None = None
    message_id: int | None = None


class WithdrawIn(BaseModel):
    reason: _text(500)


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {i: n for i, n in (await session.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()}


async def _out(session: AsyncSession, rows: list[Decision]) -> list[DecisionOut]:
    names = await _names(session, {x for d in rows for x in (d.decided_by, d.recorded_by, d.withdrawn_by)})
    mission_ids = {d.mission_id for d in rows if d.mission_id is not None}
    message_ids = {d.message_id for d in rows if d.message_id is not None}
    # looked up, not trusted: SQLite (the tests) does not enforce the foreign keys, so a purged message can leave its id behind there
    missions = {m.id: m.title for m in (await session.execute(select(Mission).where(Mission.id.in_(mission_ids)))).scalars()} if mission_ids else {}
    messages = {m.id: m for m in (await session.execute(select(Message).where(Message.id.in_(message_ids)))).scalars()} if message_ids else {}
    out = []
    for d in rows:
        msg = messages.get(d.message_id) if d.message_id is not None else None
        out.append(DecisionOut(
            id=d.id, text=d.text, decided_by=PersonOut(id=d.decided_by, name=names.get(d.decided_by, "")), decided_on=d.decided_on,
            standing=d.standing, context=d.context,
            mission=MissionRefOut(id=d.mission_id, title=missions[d.mission_id]) if d.mission_id in missions else None,
            message=MessageRefOut(id=msg.id, conversation_id=msg.conversation_id, parent_id=msg.parent_id) if msg is not None else None,
            recorded_by=names.get(d.recorded_by, ""), recorded_at=as_utc(d.recorded_at),
            withdrawn=WithdrawnOut(at=as_utc(d.withdrawn_at), by=names.get(d.withdrawn_by, ""), reason=d.withdrawn_reason or "")
            if d.withdrawn_at is not None else None,
        ))
    return out


@router.get("/decisions", response_model=LogOut)
async def decision_log(
    mission_id: int | None = Query(None, description="only the decisions about this mission"),
    _: User = Depends(VIEW), session: AsyncSession = Depends(get_session),
) -> LogOut:
    """The whole log, newest decision first, withdrawn ones included (the screen filters: a log is small)."""
    q = select(Decision).order_by(Decision.decided_on.desc(), Decision.id.desc()).limit(MAX_LISTED + 1)
    if mission_id is not None:
        q = q.where(Decision.mission_id == mission_id)
    rows = list((await session.execute(q)).scalars())
    people = (await session.execute(select(User.id, User.full_name).where(User.is_active.is_(True)).order_by(User.full_name))).all()
    return LogOut(items=await _out(session, rows[:MAX_LISTED]), people=[PersonOut(id=i, name=n) for i, n in people], today=local_today(),
                  truncated=len(rows) > MAX_LISTED)


@router.post("/decisions", response_model=DecisionOut, status_code=status.HTTP_201_CREATED)
async def record(body: DecisionIn, request: Request, user: User = Depends(WORK), session: AsyncSession = Depends(get_session)) -> DecisionOut:
    decided_by = body.decided_by or user.id
    who = await session.get(User, decided_by)
    if who is None or not who.is_active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This person cannot be named as the one who decided")
    today = local_today()
    decided_on = body.decided_on or today
    if decided_on > today:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A decision cannot be dated in the future")
    if body.mission_id is not None:
        await get_mission(session, body.mission_id)  # 404 when there is no such mission
    if body.message_id is not None:
        await readable_message(session, user, body.message_id)  # 404 unless the person can read it
    d = Decision(text=body.text, decided_by=decided_by, decided_on=decided_on, standing=body.standing, context=clean(body.context),
                 mission_id=body.mission_id, message_id=body.message_id, recorded_by=user.id, recorded_at=utcnow())
    session.add(d)
    await session.flush()
    detail: dict = {"decision": d.id}  # ids only, never the text
    if d.mission_id is not None:
        detail["mission"] = d.mission_id
    if d.message_id is not None:
        detail["message"] = d.message_id
    audit(session, "decision_recorded", user=user, request=request, detail=detail)
    await session.commit()
    return (await _out(session, [d]))[0]


@router.post("/decisions/{decision_id}/withdraw", response_model=DecisionOut)
async def withdraw(decision_id: int, body: WithdrawIn, request: Request, user: User = Depends(WORK),
                   session: AsyncSession = Depends(get_session)) -> DecisionOut:
    """A decision that no longer holds. It stays in the log, marked, with who withdrew it, when and why. Once only (409 after)."""
    d = await session.get(Decision, decision_id, with_for_update=True)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Decision not found")
    if d.withdrawn_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This decision was already withdrawn")
    d.withdrawn_at, d.withdrawn_by, d.withdrawn_reason = utcnow(), user.id, body.reason
    audit(session, "decision_withdrawn", user=user, request=request, detail={"decision": d.id})
    await session.commit()
    return (await _out(session, [d]))[0]
