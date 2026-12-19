"""What the routine routes check and change (app/routers/schedules.py), apart from the HTTP layer as in app/missions_service.py; the runner
uses the same people checks. A refusal is an HTTPException whose detail carries a `code` the screen translates; the callers commit.

The life of a routine (plans/routines-design.md, 2026-12-18):
  draft --approve--> active --pause--> paused --resume--> active;  any state but cancelled --cancel--> cancelled (final).
  Editing an active or paused routine sends it back to draft: a manager approves what will really run, never an older version of it.
  Approve and resume set approved_by to the manager who did it and active_since to now (a slot before it never runs). A manager may approve
  a routine they drafted themselves (decided 2026-12-18: management is the client's own authority).
"""

import datetime as dt
import uuid

from fastapi import HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.control import is_paused
from app.deps import audit
from app.models import Schedule, ScheduleRun, User, as_utc
from app.permissions import Capability, Role, capabilities_for
from app.routines.clock import next_slot
from app.routines.registry import KINDS, Kind, clean_params

STATES = ("draft", "active", "paused", "cancelled")
LIMIT = 20  # routines that are not cancelled (plans/close-owner-gap-plan.md S4, "At most 20 schedules")
MAX_RECIPIENTS = 50  # office default (2026-12-18): a report for the whole office, not a mailing list
MANUAL_EVERY = dt.timedelta(minutes=10)  # Run now: at most once per routine in this time (the contract, 2026-12-18)
RUNS_LISTED = 30
CANCELLED_LISTED = 20
UNPROCESSABLE = 422  # the number itself: Starlette renamed the constant and warns about the old name


def _refuse(code: int, detail: dict | str) -> HTTPException:
    return HTTPException(code, detail)


def holds(user: User | None, capability: Capability) -> bool:
    return user is not None and user.is_active and capability in capabilities_for(Role(user.role))


def may_approve(user: User | None) -> bool:
    """The approval of a routine holds only while its approver is active and still holds approve_routines (checked at every run)."""
    return holds(user, Capability.APPROVE_ROUTINES)


def kind_of(name: str) -> Kind:
    k = KINDS.get(name)
    if k is None:
        raise _refuse(UNPROCESSABLE, {"code": "unknown_kind", "kinds": sorted(KINDS)})
    return k


async def users_by_id(session: AsyncSession, ids) -> dict[uuid.UUID, User]:
    wanted = set()
    for i in ids:
        try:
            wanted.add(i if isinstance(i, uuid.UUID) else uuid.UUID(str(i)))
        except ValueError:
            continue
    if not wanted:
        return {}
    return {u.id: u for u in (await session.execute(select(User).where(User.id.in_(wanted)))).scalars()}


async def qualified(session: AsyncSession, kind: Kind, ids: list) -> list[User]:
    """The recipients who may get this kind's report now (active, holding its audience capability), in the routine's order."""
    users = await users_by_id(session, ids)
    out = []
    for i in ids:
        try:
            u = users.get(uuid.UUID(str(i)))
        except ValueError:
            continue
        if holds(u, kind.audience):
            out.append(u)
    return out


async def check_recipients(session: AsyncSession, kind: Kind, ids: list) -> list[str]:
    """The recipients as stored (ids as strings, each once, in the given order). 422 naming everyone who does not qualify."""
    clean = list(dict.fromkeys(str(uuid.UUID(str(i))) for i in ids))
    if not clean:
        raise _refuse(UNPROCESSABLE, {"code": "no_recipients"})
    if len(clean) > MAX_RECIPIENTS:
        raise _refuse(UNPROCESSABLE, {"code": "too_many_recipients", "limit": MAX_RECIPIENTS})
    users = await users_by_id(session, clean)
    bad = [users[uuid.UUID(i)].full_name if uuid.UUID(i) in users else "unknown" for i in clean if not holds(users.get(uuid.UUID(i)), kind.audience)]
    if bad:
        raise _refuse(UNPROCESSABLE, {"code": "recipients_not_allowed", "names": bad})
    return clean


async def check_kind(session: AsyncSession, kind: Kind, sch: Schedule) -> None:
    """The kind's own condition (S5: the collections owner), at set-up (create, and an edit of the params), at approve and at resume."""
    if kind.check is not None and (reason := await kind.check(session, sch)):
        raise _refuse(UNPROCESSABLE, {"code": reason})


def back_to_draft(sch: Schedule, now: dt.datetime) -> None:
    sch.state, sch.approved_by, sch.approved_at, sch.active_since, sch.updated_at = "draft", None, None, None, now


def _params(kind: Kind, given: dict | None) -> dict:
    try:
        return clean_params(kind, given)
    except ValueError as exc:
        raise _refuse(UNPROCESSABLE, {"code": "bad_params", "message": str(exc)}) from None


def _weekdays(values) -> list[int]:
    """Stored each once, in Python order (Mon=0 ... Sun=6), whatever order they came in."""
    return sorted(set(values))


async def get_schedule(session: AsyncSession, schedule_id: int, *, lock: bool = False) -> Schedule:
    sch = await session.get(Schedule, schedule_id, with_for_update=lock or None)
    if sch is None:
        raise _refuse(status.HTTP_404_NOT_FOUND, "Routine not found")
    return sch


async def create(session: AsyncSession, *, actor: User, kind_name: str, title: str | None, params: dict | None, weekdays: list[int] | None,
                 at_local: str | None, recipients: list, tz: str, now: dt.datetime, request: Request | None = None) -> Schedule:
    """A new routine, always a draft. Flushes (so the id is known); the caller commits."""
    kind = kind_of(kind_name)
    open_count = int((await session.execute(select(func.count(Schedule.id)).where(Schedule.state != "cancelled"))).scalar_one())
    if open_count >= LIMIT:
        raise _refuse(status.HTTP_409_CONFLICT, {"code": "limit", "limit": LIMIT})
    clean = await check_recipients(session, kind, recipients)
    sch = Schedule(kind=kind.kind, title=title or kind.default_title, params=_params(kind, params),
                   weekdays=_weekdays(weekdays or kind.default_weekdays), at_local=at_local or kind.default_at, tz=tz,
                   recipients=clean, mode="shadow" if kind.has_mode else "act", state="draft", created_by=actor.id, created_at=now,
                   updated_at=now)
    await check_kind(session, kind, sch)  # S5: an owner who may not own missions is refused now, not at the first run
    session.add(sch)
    await session.flush()
    audit(session, "routine_created", user=actor, request=request, detail={"schedule": sch.id, "kind": sch.kind, "recipients": len(clean)})
    return sch


EDITABLE = ("title", "params", "weekdays", "at_local", "recipients")


def _same(field: str, new, old) -> bool:
    """Whether an edited field really changed. Recipients are a set: the form appends a person unticked and ticked again at the end, and the
    same people in another order must not send an active routine back to draft (the bug-hunter's review, 2026-12-18); the stored order is
    then kept. Weekdays are stored sorted already."""
    if field == "recipients":
        return set(new or []) == {str(i) for i in old or []}
    return new == old


async def edit(session: AsyncSession, sch: Schedule, *, actor: User, fields: dict, now: dt.datetime, request: Request | None = None) -> Schedule:
    """Changes what was sent. An active or paused routine that really changed goes back to draft (approval cleared)."""
    if sch.state == "cancelled":
        raise _refuse(status.HTTP_409_CONFLICT, {"code": "cancelled"})
    kind = kind_of(sch.kind)
    if fields.get("kind") not in (None, sch.kind):
        raise _refuse(UNPROCESSABLE, {"code": "kind_fixed"})
    new: dict = {}
    if fields.get("title") is not None:
        new["title"] = fields["title"]
    if "params" in fields and fields["params"] is not None:
        new["params"] = _params(kind, {**(sch.params or {}), **fields["params"]})
    if fields.get("weekdays") is not None:
        new["weekdays"] = _weekdays(fields["weekdays"])
    if fields.get("at_local") is not None:
        new["at_local"] = fields["at_local"]
    if fields.get("recipients") is not None:
        new["recipients"] = await check_recipients(session, kind, fields["recipients"])
    changed = [k for k in EDITABLE if k in new and not _same(k, new[k], getattr(sch, k))]
    if not changed:
        return sch
    for k in changed:
        setattr(sch, k, new[k])
    if "params" in changed:
        await check_kind(session, kind, sch)  # a new owner is checked now (the route does not commit a refusal)
    was = sch.state
    if was in ("active", "paused"):
        back_to_draft(sch, now)
    sch.updated_at = now
    audit(session, "routine_updated", user=actor, request=request,
          detail={"schedule": sch.id, "fields": changed, "from": was, "to": sch.state})
    return sch


def _wrong_state(sch: Schedule) -> HTTPException:
    return _refuse(status.HTTP_409_CONFLICT, {"code": "state", "state": sch.state})


async def _activate(session: AsyncSession, sch: Schedule, actor: User, now: dt.datetime) -> None:
    """Approve and resume: the recipients and the kind's own condition are checked again, then the routine runs from now on in this manager's name."""
    kind = kind_of(sch.kind)
    await check_recipients(session, kind, sch.recipients or [])
    await check_kind(session, kind, sch)
    sch.state, sch.approved_by, sch.approved_at, sch.active_since, sch.updated_at = "active", actor.id, now, now, now


async def approve(session: AsyncSession, sch: Schedule, *, actor: User, now: dt.datetime, request: Request | None = None) -> Schedule:
    if sch.state != "draft":
        raise _wrong_state(sch)
    await _activate(session, sch, actor, now)
    audit(session, "routine_approved", user=actor, request=request, detail={"schedule": sch.id, "self_approved": sch.created_by == actor.id})
    return sch


async def resume(session: AsyncSession, sch: Schedule, *, actor: User, now: dt.datetime, request: Request | None = None) -> Schedule:
    if sch.state != "paused":
        raise _wrong_state(sch)
    await _activate(session, sch, actor, now)
    audit(session, "routine_resumed", user=actor, request=request, detail={"schedule": sch.id})
    return sch


def pause(session: AsyncSession, sch: Schedule, *, actor: User, now: dt.datetime, request: Request | None = None) -> Schedule:
    if sch.state != "active":
        raise _wrong_state(sch)
    sch.state, sch.updated_at = "paused", now
    audit(session, "routine_paused", user=actor, request=request, detail={"schedule": sch.id})
    return sch


def cancel(session: AsyncSession, sch: Schedule, *, actor: User, now: dt.datetime, request: Request | None = None) -> Schedule:
    if sch.state == "cancelled":
        raise _wrong_state(sch)
    was = sch.state
    sch.state, sch.updated_at = "cancelled", now
    audit(session, "routine_cancelled", user=actor, request=request, detail={"schedule": sch.id, "from": was})
    return sch


def set_mode(session: AsyncSession, sch: Schedule, mode: str, *, actor: User, now: dt.datetime, request: Request | None = None) -> Schedule:
    if not kind_of(sch.kind).has_mode:
        raise _refuse(status.HTTP_400_BAD_REQUEST, {"code": "no_mode"})
    if sch.state == "cancelled":
        raise _wrong_state(sch)
    if sch.mode != mode:
        was = sch.mode
        sch.mode, sch.updated_at = mode, now
        audit(session, "routine_mode_changed", user=actor, request=request, detail={"schedule": sch.id, "from": was, "to": mode})
    return sch


async def check_run_now(session: AsyncSession, sch: Schedule, settings: Settings, mirror_ready: bool, now: dt.datetime) -> None:
    """Run now: only an active routine (409), only while routines are switched on and the mirror is configured (503), not while the office
    is paused (409), and once per routine in 10 minutes (429)."""
    if sch.state != "active":
        raise _wrong_state(sch)
    if not settings.routines_enabled or not mirror_ready:
        raise _refuse(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "routines_off"})
    if await is_paused(session):
        raise _refuse(status.HTTP_409_CONFLICT, {"code": "paused"})
    recent = (await session.execute(select(ScheduleRun.id).where(
        ScheduleRun.schedule_id == sch.id, ScheduleRun.trigger == "manual", ScheduleRun.started_at >= now - MANUAL_EVERY).limit(1))).first()
    if recent is not None:
        raise _refuse(status.HTTP_429_TOO_MANY_REQUESTS, {"code": "too_soon", "minutes": int(MANUAL_EVERY.total_seconds() // 60)})


# ---- what the screens get --------------------------------------------------------------------------------------------------


def run_out(r: ScheduleRun) -> dict:
    return {"id": r.id, "slot_at": as_utc(r.slot_at), "trigger": r.trigger, "state": r.state, "reason": r.reason, "error_class": r.error_class,
            "counts": dict(r.counts or {}), "started_at": as_utc(r.started_at), "finished_at": as_utc(r.finished_at)}


async def listed(session: AsyncSession) -> list[Schedule]:
    """Every routine that is not cancelled (at most LIMIT), then the newest cancelled ones."""
    live = (await session.execute(select(Schedule).where(Schedule.state != "cancelled").order_by(Schedule.id))).scalars().all()
    gone = (await session.execute(select(Schedule).where(Schedule.state == "cancelled")
                                  .order_by(Schedule.updated_at.desc(), Schedule.id.desc()).limit(CANCELLED_LISTED))).scalars().all()
    return [*live, *gone]


async def describe(session: AsyncSession, rows: list[Schedule], now: dt.datetime) -> list[dict]:
    """The fields of ScheduleOut for each routine: names instead of ids, whether each recipient still qualifies, the next run, the last run."""
    ids: set = set()
    for s in rows:
        ids.update({s.created_by, s.approved_by, *(s.recipients or [])})
    users = await users_by_id(session, [i for i in ids if i is not None])
    out = []
    for s in rows:
        kind = KINDS.get(s.kind)
        last = (await session.execute(select(ScheduleRun).where(ScheduleRun.schedule_id == s.id)
                                      .order_by(ScheduleRun.started_at.desc()).limit(1))).scalar_one_or_none()
        recipients = []
        for i in s.recipients or []:
            u = users.get(uuid.UUID(str(i)))
            recipients.append({"id": i, "name": u.full_name if u else "", "ok": kind is not None and holds(u, kind.audience)})
        person = lambda uid: {"id": uid, "name": users[uid].full_name if uid in users else ""} if uid else None  # noqa: E731
        active_since = as_utc(s.active_since)
        out.append({
            "id": s.id, "kind": s.kind, "title": s.title, "params": dict(s.params or {}), "weekdays": list(s.weekdays or []),
            "at_local": s.at_local, "tz": s.tz, "recipients": recipients, "mode": s.mode, "state": s.state,
            "created_by": person(s.created_by), "approved_by": person(s.approved_by), "approved_at": as_utc(s.approved_at),
            "next_run_at": next_slot(now, weekdays=s.weekdays, at_local=s.at_local, tz=s.tz, active_since=active_since)
            if s.state == "active" else None,
            "last_run": run_out(last) if last else None, "created_at": as_utc(s.created_at), "updated_at": as_utc(s.updated_at),
        })
    return out


async def runs(session: AsyncSession, sch: Schedule) -> list[dict]:
    rows = (await session.execute(select(ScheduleRun).where(ScheduleRun.schedule_id == sch.id)
                                  .order_by(ScheduleRun.started_at.desc()).limit(RUNS_LISTED))).scalars().all()
    return [run_out(r) for r in rows]
