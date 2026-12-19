"""Routines (plans/routines-design.md, "API and data contract", 2026-12-18): set up, approve, pause, resume, cancel, switch shadow/act, Run now,
and the run history. No model, no cost; nothing is sent outside the app and nothing is written to Odoo. The logic is app/routines/service.py
and app/routines/runner.py.

Who: manage_routines (management and the ICX admin) lists, drafts, edits, pauses and cancels; approve_routines (management only) approves,
resumes, switches the mode and presses Run now, so the platform admin never starts a business routine alone. A refusal carries a `code`.
The audit log gets ids, states and counts only."""

import datetime as dt
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chat.mirror import Mirror
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import User, utcnow
from app.permissions import Capability
from app.routers.dashboards import get_dashboard_mirror
from app.routines import runner, service
from app.routines.clock import AT_LOCAL_PATTERN
from app.routines.registry import KINDS

router = APIRouter(tags=["routines"])
MANAGE, APPROVE = require(Capability.MANAGE_ROUTINES), require(Capability.APPROVE_ROUTINES)

Weekday = Annotated[int, Field(ge=0, le=6)]  # Python weekday numbers, Mon=0 ... Sun=6
AtLocal = Annotated[str, StringConstraints(pattern=AT_LOCAL_PATTERN)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ParamOut(BaseModel):
    key: str
    type: str
    default: Any
    min: float | None
    max: float | None
    unit: str | None
    source: str
    required: bool
    whole: bool  # a whole number only (days, missions)


class KindOut(BaseModel):
    kind: str
    audience: str
    default_title: str
    default_at: str
    default_weekdays: list[int]
    has_mode: bool
    params: list[ParamOut]


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class RecipientOut(PersonOut):
    ok: bool  # still active and still holding the kind's audience capability: a recipient who is not gets nothing at the next run


class RunOut(BaseModel):
    id: uuid.UUID
    slot_at: dt.datetime
    trigger: str  # scheduled | manual
    state: str  # running | done | skipped | failed
    reason: str | None  # why skipped: paused | missed | approver_not_allowed | owner_not_allowed | no_recipients
    error_class: str | None
    counts: dict[str, int]
    started_at: dt.datetime
    finished_at: dt.datetime | None


class ScheduleOut(BaseModel):
    id: int  # "R-<id>" on screen
    kind: str
    title: str
    params: dict
    weekdays: list[int]
    at_local: str
    tz: str
    recipients: list[RecipientOut]
    mode: str
    state: str
    created_by: PersonOut
    approved_by: PersonOut | None
    approved_at: dt.datetime | None
    next_run_at: dt.datetime | None  # UTC; null unless active
    last_run: RunOut | None
    created_at: dt.datetime
    updated_at: dt.datetime


class ScheduleListOut(BaseModel):
    items: list[ScheduleOut]
    limit: int  # routines that are not cancelled


class ScheduleIn(BaseModel):
    kind: str = Field(max_length=40)
    title: Title | None = None
    params: dict[str, Any] | None = None
    weekdays: list[Weekday] | None = Field(None, min_length=1, max_length=7)
    at_local: AtLocal | None = None
    recipients: list[uuid.UUID] = Field(min_length=1, max_length=service.MAX_RECIPIENTS)


class ScheduleEdit(BaseModel):
    """Send only what changes. The kind cannot change (422)."""

    kind: str | None = Field(None, max_length=40)
    title: Title | None = None
    params: dict[str, Any] | None = None
    weekdays: list[Weekday] | None = Field(None, min_length=1, max_length=7)
    at_local: AtLocal | None = None
    recipients: list[uuid.UUID] | None = Field(None, min_length=1, max_length=service.MAX_RECIPIENTS)


class ModeIn(BaseModel):
    mode: Literal["shadow", "act"]


async def _one(session: AsyncSession, sch) -> ScheduleOut:
    return ScheduleOut(**(await service.describe(session, [sch], utcnow()))[0])


@router.get("/schedules/kinds", response_model=list[KindOut])
async def kinds(_: User = Depends(MANAGE)) -> list[KindOut]:
    return [KindOut(**k.out()) for k in KINDS.values()]


@router.get("/schedules", response_model=ScheduleListOut)
async def list_schedules(_: User = Depends(MANAGE), session: AsyncSession = Depends(get_session)) -> ScheduleListOut:
    rows = await service.listed(session)
    return ScheduleListOut(items=[ScheduleOut(**d) for d in await service.describe(session, rows, utcnow())], limit=service.LIMIT)


@router.post("/schedules", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
async def create(body: ScheduleIn, request: Request, user: User = Depends(MANAGE), session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.create(session, actor=user, kind_name=body.kind, title=body.title, params=body.params, weekdays=body.weekdays,
                               at_local=body.at_local, recipients=body.recipients, tz=get_settings().sync_tz, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
async def edit(schedule_id: int, body: ScheduleEdit, request: Request, user: User = Depends(MANAGE),
               session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    await service.edit(session, sch, actor=user, fields=body.model_dump(include=body.model_fields_set), now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/approve", response_model=ScheduleOut)
async def approve(schedule_id: int, request: Request, user: User = Depends(APPROVE), session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    await service.approve(session, sch, actor=user, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/pause", response_model=ScheduleOut)
async def pause(schedule_id: int, request: Request, user: User = Depends(MANAGE), session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    service.pause(session, sch, actor=user, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/resume", response_model=ScheduleOut)
async def resume(schedule_id: int, request: Request, user: User = Depends(APPROVE), session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    await service.resume(session, sch, actor=user, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/cancel", response_model=ScheduleOut)
async def cancel(schedule_id: int, request: Request, user: User = Depends(MANAGE), session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    service.cancel(session, sch, actor=user, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/mode", response_model=ScheduleOut)
async def set_mode(schedule_id: int, body: ModeIn, request: Request, user: User = Depends(APPROVE),
                   session: AsyncSession = Depends(get_session)) -> ScheduleOut:
    sch = await service.get_schedule(session, schedule_id, lock=True)
    service.set_mode(session, sch, body.mode, actor=user, now=utcnow(), request=request)
    await session.commit()
    return await _one(session, sch)


@router.post("/schedules/{schedule_id}/run", response_model=RunOut)
async def run_now(schedule_id: int, request: Request, user: User = Depends(APPROVE), session: AsyncSession = Depends(get_session),
                  mirror: Mirror | None = Depends(get_dashboard_mirror)) -> RunOut:
    """Runs the routine now, inside this request, and answers with the finished run. Its slot is the current minute with trigger "manual", so
    it never takes a scheduled slot, even at 07:30 (Build notes, 2026-12-18)."""
    now = utcnow()
    sch = await service.get_schedule(session, schedule_id)
    await service.check_run_now(session, sch, get_settings(), mirror is not None, now)
    await session.commit()  # nothing to write: ends the read, the runner works in its own transactions
    # The runner opens its own short transactions (claim, run, finish), on the engine this request uses (in tests, the test database).
    sm = async_sessionmaker(session.bind, expire_on_commit=False)
    run = await runner.run_slot(sm, lambda: mirror, sch.id, now.replace(second=0, microsecond=0), trigger="manual", now=now, started_by=user.id)
    if run is None:  # a second click in the same minute
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {"code": "too_soon", "minutes": int(service.MANUAL_EVERY.total_seconds() // 60)})
    audit(session, "routine_run_now", user=user, request=request, detail={"schedule": sch.id, "run": str(run.id), "state": run.state})
    await session.commit()
    return RunOut(**service.run_out(run))


@router.get("/schedules/{schedule_id}/runs", response_model=list[RunOut])
async def runs(schedule_id: int, _: User = Depends(MANAGE), session: AsyncSession = Depends(get_session)) -> list[RunOut]:
    """The last 30 runs, newest first."""
    return [RunOut(**r) for r in await service.runs(session, await service.get_schedule(session, schedule_id))]
