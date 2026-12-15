"""Missions and reminders (the mission engine, SOW §07). No model, no cost, nothing sent, nothing written to Odoo.

Everybody with view_missions sees every mission; work_missions may create, change and own them. Reminders are private to their owner.
The audit log gets ids and states only: titles, notes and evidence stay in the mission."""

import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.missions_logic import CLOSED, CLOSED_DAYS, SOON, Clock, Department, Status, clock, move_error
from app.models import Finding, Mission, MissionEvent, Reminder, User, as_utc, utcnow
from app.permissions import ROLE_CAPABILITIES, Capability, Role, capabilities_for

router = APIRouter(tags=["missions"])
VIEW, WORK = require(Capability.VIEW_MISSIONS), require(Capability.WORK_MISSIONS)
MAX_LISTED = 500


def _text(limit: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=limit)]


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class MissionOut(BaseModel):
    id: int
    title: str
    department: str
    status: Status
    blocked_reason: str | None
    owner: PersonOut | None
    source: Literal["manual", "chat", "finding"]
    reference: str | None
    due_at: dt.datetime | None
    clock: Clock
    created_at: dt.datetime
    closed_at: dt.datetime | None


class BoardOut(BaseModel):
    items: list[MissionOut]
    people: list[PersonOut]  # who may own a mission
    closed_days: int
    truncated: bool


class EventOut(BaseModel):
    at: dt.datetime
    by: str
    kind: str
    from_status: str | None
    to_status: str | None
    text: str | None


class MissionDetailOut(MissionOut):
    detail: str | None
    evidence_needed: str | None
    evidence: str | None
    finding_id: uuid.UUID | None
    created_by: str
    events: list[EventOut]


class MissionIn(BaseModel):
    title: _text(200)
    department: Department
    detail: str | None = Field(None, max_length=8000)
    owner_id: uuid.UUID | None = None
    due_at: AwareDatetime | None = None
    reference: str | None = Field(None, max_length=200)
    evidence_needed: str | None = Field(None, max_length=500)
    source: Literal["manual", "chat", "finding"] = "manual"
    finding_id: uuid.UUID | None = None


class MissionEdit(BaseModel):
    """Send only what changes; null empties a field (not the title or the department)."""

    title: _text(200) | None = None
    department: Department | None = None
    detail: str | None = Field(None, max_length=8000)
    owner_id: uuid.UUID | None = None
    due_at: AwareDatetime | None = None
    reference: str | None = Field(None, max_length=200)
    evidence_needed: str | None = Field(None, max_length=500)


class MoveIn(BaseModel):
    from_status: Status  # what the person saw: if someone moved it meanwhile, the move is refused (409)
    to_status: Status
    evidence: str | None = Field(None, max_length=4000)
    reason: str | None = Field(None, max_length=500)


class BlockIn(BaseModel):
    reason: _text(500) | None  # null = no longer blocked


class NoteIn(BaseModel):
    text: _text(4000)


class ReminderIn(BaseModel):
    text: _text(300)
    due_at: AwareDatetime
    mission_id: int | None = None


class ReminderOut(BaseModel):
    id: int
    text: str
    due_at: dt.datetime
    due: bool
    mission_id: int | None


class NeedsOut(BaseModel):
    missions: list[MissionOut]
    reminders: list[ReminderOut]


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {i: n for i, n in (await session.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()}


def _fields(m: Mission, names: dict[uuid.UUID, str], now: dt.datetime) -> dict:
    created, due = as_utc(m.created_at), as_utc(m.due_at)
    return dict(
        id=m.id, title=m.title, department=m.department, status=m.status, blocked_reason=m.blocked_reason,
        owner=PersonOut(id=m.owner_id, name=names.get(m.owner_id, "")) if m.owner_id else None,
        source=m.source, reference=m.reference, due_at=due, clock=clock(m.status, created, due, now), created_at=created, closed_at=as_utc(m.closed_at),
    )


async def _detail(session: AsyncSession, m: Mission) -> MissionDetailOut:
    events = (await session.execute(select(MissionEvent).where(MissionEvent.mission_id == m.id).order_by(MissionEvent.id))).scalars().all()
    names = await _names(session, {m.owner_id, m.created_by, *(e.user_id for e in events)})
    return MissionDetailOut(
        **_fields(m, names, utcnow()), detail=m.detail, evidence_needed=m.evidence_needed, evidence=m.evidence, finding_id=m.finding_id,
        created_by=names.get(m.created_by, ""),
        events=[EventOut(at=as_utc(e.at), by=names.get(e.user_id, ""), kind=e.kind, from_status=e.from_status, to_status=e.to_status, text=e.text)
                for e in events],
    )


async def _get(session: AsyncSession, mission_id: int, *, lock: bool = False) -> Mission:
    m = await session.get(Mission, mission_id, with_for_update=lock or None)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mission not found")
    return m


async def _check_owner(session: AsyncSession, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    u = await session.get(User, owner_id)
    if u is None or not u.is_active or Capability.WORK_MISSIONS not in capabilities_for(Role(u.role)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This person cannot own a mission")


def _clean(value):
    """An empty box is no value."""
    return (value.strip() or None) if isinstance(value, str) else value


@router.get("/missions", response_model=BoardOut)
async def board(_: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> BoardOut:
    """Every open mission, and those closed in the last 14 days. The screen filters: a board is small."""
    now = utcnow()
    q = (
        select(Mission)
        .where(or_(Mission.status.not_in(CLOSED), Mission.closed_at >= now - dt.timedelta(days=CLOSED_DAYS)))
        .order_by(Mission.closed_at.is_not(None), Mission.due_at.is_(None), Mission.due_at, Mission.id)
        .limit(MAX_LISTED + 1)
    )
    rows = (await session.execute(q)).scalars().all()
    names = await _names(session, {m.owner_id for m in rows})
    workers = [r.value for r in Role if Capability.WORK_MISSIONS in ROLE_CAPABILITIES[r]]
    people = (await session.execute(
        select(User.id, User.full_name).where(User.is_active.is_(True), User.role.in_(workers)).order_by(User.full_name))).all()
    return BoardOut(items=[MissionOut(**_fields(m, names, now)) for m in rows[:MAX_LISTED]], people=[PersonOut(id=i, name=n) for i, n in people],
                    closed_days=CLOSED_DAYS, truncated=len(rows) > MAX_LISTED)


@router.get("/missions/needs", response_model=NeedsOut)
async def needs(user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> NeedsOut:
    """What waits for this person: their own missions that are waiting on a human, overdue or due within a day; for management also every
    mission at twice its time (the scope's 200 percent step); and their own reminders that are due."""
    now = utcnow()
    rows = (await session.execute(
        select(Mission).where(Mission.status.not_in(CLOSED), or_(Mission.owner_id == user.id, Mission.due_at < now))
        .order_by(Mission.due_at.is_(None), Mission.due_at, Mission.id))).scalars().all()
    names = await _names(session, {m.owner_id for m in rows})
    items = [MissionOut(**_fields(m, names, now)) for m in rows]
    boss = Role(user.role) == Role.MANAGEMENT

    def mine(x: MissionOut) -> bool:
        return x.owner is not None and x.owner.id == user.id and (x.status == "waiting" or (x.due_at is not None and x.due_at <= now + SOON))

    return NeedsOut(missions=[x for x in items if mine(x) or (boss and x.clock == "escalated")],
                    reminders=[r for r in await _reminders(session, user, now) if r.due])


@router.post("/missions", response_model=MissionDetailOut, status_code=status.HTTP_201_CREATED)
async def create(body: MissionIn, request: Request, user: User = Depends(WORK), session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    await _check_owner(session, body.owner_id)
    reference = _clean(body.reference)
    if (body.source == "finding") != (body.finding_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A mission from a finding names the finding, and only then")
    if body.finding_id is not None:
        f = await session.get(Finding, body.finding_id)
        if f is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
        reference = f.reference
    now = utcnow()
    m = Mission(title=body.title, department=body.department, detail=_clean(body.detail), owner_id=body.owner_id, due_at=body.due_at, status="inbox",
                reference=reference, evidence_needed=_clean(body.evidence_needed), source=body.source, finding_id=body.finding_id,
                created_by=user.id, created_at=now, updated_at=now)
    session.add(m)
    await session.flush()
    session.add(MissionEvent(mission_id=m.id, user_id=user.id, at=now, kind="created", to_status="inbox"))
    audit(session, "mission_created", user=user, request=request, detail={"mission": m.id, "department": m.department, "source": m.source})
    await session.commit()
    return await _detail(session, m)


@router.get("/missions/{mission_id}", response_model=MissionDetailOut)
async def read(mission_id: int, _: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    return await _detail(session, await _get(session, mission_id))


@router.patch("/missions/{mission_id}", response_model=MissionDetailOut)
async def edit(mission_id: int, body: MissionEdit, request: Request, user: User = Depends(WORK),
               session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    m = await _get(session, mission_id, lock=True)
    if m.status in CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "A closed mission is not changed: move it back first")
    changed = []
    for key in MissionEdit.model_fields:
        if key not in body.model_fields_set:
            continue
        value = _clean(getattr(body, key))
        if value is None and key in ("title", "department"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{key} cannot be empty")
        if key == "reference" and m.source == "finding":
            continue  # it is the finding's own
        old = getattr(m, key)
        if (as_utc(old) if key == "due_at" else old) == value:
            continue
        if key == "owner_id":
            await _check_owner(session, value)
        setattr(m, key, value)
        changed.append(key)
    if changed:
        m.updated_at = utcnow()
        session.add(MissionEvent(mission_id=m.id, user_id=user.id, at=m.updated_at, kind="edited", text=",".join(changed)))
        audit(session, "mission_edited", user=user, request=request, detail={"mission": m.id, "fields": changed})
        await session.commit()
    return await _detail(session, m)


@router.post("/missions/{mission_id}/move", response_model=MissionDetailOut)
async def move(mission_id: int, body: MoveIn, request: Request, user: User = Depends(WORK),
               session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    m = await _get(session, mission_id, lock=True)
    if m.status != body.from_status:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone moved this mission meanwhile")
    if m.status == body.to_status:
        return await _detail(session, m)
    missing = move_error(body.to_status, body.evidence, body.reason)
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"code": missing})
    now = utcnow()
    text = _clean(body.evidence) if body.to_status == "done" else _clean(body.reason)
    session.add(MissionEvent(mission_id=m.id, user_id=user.id, at=now, kind="moved", from_status=m.status, to_status=body.to_status, text=text))
    audit(session, "mission_moved", user=user, request=request, detail={"mission": m.id, "from": m.status, "to": body.to_status})
    m.status = body.to_status
    m.evidence = text if body.to_status == "done" else None  # reopened: the old evidence stays in the trail
    m.closed_at = now if body.to_status in CLOSED else None
    if m.closed_at:
        m.blocked_reason = None
    m.updated_at = now
    await session.commit()
    return await _detail(session, m)


@router.post("/missions/{mission_id}/block", response_model=MissionDetailOut)
async def block(mission_id: int, body: BlockIn, request: Request, user: User = Depends(WORK),
                session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    m = await _get(session, mission_id, lock=True)
    if m.status in CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "A closed mission cannot be blocked")
    if m.blocked_reason != body.reason:
        kind = "blocked" if body.reason else "unblocked"
        m.blocked_reason, m.updated_at = body.reason, utcnow()
        session.add(MissionEvent(mission_id=m.id, user_id=user.id, at=m.updated_at, kind=kind, text=body.reason))
        audit(session, f"mission_{kind}", user=user, request=request, detail={"mission": m.id})
        await session.commit()
    return await _detail(session, m)


@router.post("/missions/{mission_id}/notes", response_model=MissionDetailOut, status_code=status.HTTP_201_CREATED)
async def note(mission_id: int, body: NoteIn, user: User = Depends(WORK), session: AsyncSession = Depends(get_session)) -> MissionDetailOut:
    m = await _get(session, mission_id)
    session.add(MissionEvent(mission_id=m.id, user_id=user.id, at=utcnow(), kind="note", text=body.text))
    await session.commit()
    return await _detail(session, m)


# ---- reminders: each person's own ------------------------------------------------------------


def _reminder(r: Reminder, now: dt.datetime) -> ReminderOut:
    due = as_utc(r.due_at)
    return ReminderOut(id=r.id, text=r.text, due_at=due, due=due <= now, mission_id=r.mission_id)


async def _reminders(session: AsyncSession, user: User, now: dt.datetime) -> list[ReminderOut]:
    q = select(Reminder).where(Reminder.user_id == user.id, Reminder.done_at.is_(None)).order_by(Reminder.due_at, Reminder.id).limit(200)
    return [_reminder(r, now) for r in (await session.execute(q)).scalars()]


@router.get("/reminders", response_model=list[ReminderOut])
async def my_reminders(user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> list[ReminderOut]:
    return await _reminders(session, user, utcnow())


@router.post("/reminders", response_model=ReminderOut, status_code=status.HTTP_201_CREATED)
async def add_reminder(body: ReminderIn, user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> ReminderOut:
    if body.mission_id is not None:
        await _get(session, body.mission_id)
    r = Reminder(user_id=user.id, mission_id=body.mission_id, text=body.text, due_at=body.due_at)
    session.add(r)
    await session.commit()
    return _reminder(r, utcnow())


@router.post("/reminders/{reminder_id}/done", status_code=status.HTTP_204_NO_CONTENT)
async def finish_reminder(reminder_id: int, user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> None:
    r = await session.get(Reminder, reminder_id)
    if r is None or r.user_id != user.id:  # someone else's reminder does not exist for you
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reminder not found")
    if r.done_at is None:
        r.done_at = utcnow()
        await session.commit()
