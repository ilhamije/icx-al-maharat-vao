"""The routine runner: one loop inside the api process, started by main.py only when VO_ROUTINES_ENABLED is true and the mirror is configured.
Not in the sync worker: its pass waits for sync runs of up to an hour and it has no chat settings (plans/close-owner-gap-plan.md, "Scheduler
placement").

Every 30 seconds, tick(now): write the heartbeat (app_settings "routines_heartbeat"), find each active routine's due slot
(app/routines/clock.py), claim it by INSERT (the unique key per routine, slot and trigger: an IntegrityError means it is taken, the pattern
of app/alerts/service.py), run it, and delete delivered reports older than 90 days. The api runs one uvicorn process (vo-api/Dockerfile), so
there is one loop; the unique key still guards a second one. A slot found more than 6 hours late is recorded as skipped "missed", once.

Before a claimed run does anything it is checked again, in this order:
  1. the control tower's pause: skipped "paused", and the mirror is not called (SOW: one switch pauses everything);
  2. the approver is still active and still holds approve_routines; otherwise the routine goes back to draft and the run is skipped
     "approver_not_allowed" (the critic's review, 2026-12-18): no routine keeps running on an approval that no longer holds;
  3. the kind's own check (S5: the collections owner), with the same consequence;
  4. the recipients: only those still active and holding the kind's audience capability get a report; none left: skipped "no_recipients".
Then the kind's run, inside one transaction with the reports it delivers. A failure records the error class only, never the message (it
could hold a name or an amount); so does the job row (process "routine", agent "scheduler"). Audit events hold ids and counts only.

A run reads the mirror for as long as that takes (each call may wait 60 s). So the pause, the routine's own state, the approver and the
kind's own check are read again from the database just before anything stays: before the collections routine opens its missions and before
the run commits its reports (the bug-hunter's review, 2026-12-18). A pause pressed, a routine paused or cancelled, or an approver switched off
during the run ends it as skipped with the matching reason ("paused", "not_active", "approver_not_allowed", "owner_not_allowed"), and nothing
it made is kept. While a run works, the heartbeat goes on every TICK_SECONDS (same review): a slow mirror must not make a busy runner look
dead on the control tower.
"""

import asyncio
import contextlib
import datetime as dt
import functools
import logging
import uuid
from collections.abc import Callable
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chat.mirror import Mirror
from app.control import is_paused
from app.jobs import fail_orphans, finish_job, start_job, update_job
from app.models import AppSetting, AuditEvent, InboxItem, Schedule, ScheduleRun, User, as_utc, utcnow
from app.routines import HEARTBEAT_KEY, RunSkipped
from app.routines.clock import due_slot
from app.routines.registry import KINDS, RunContext
from app.routines.service import back_to_draft, may_approve, qualified

log = logging.getLogger("vo.routines")

TICK_SECONDS = 30
BEAT_EVERY = TICK_SECONDS  # the heartbeat during a long run (a test makes it short)
KEEP_DAYS = 90  # a delivered report is deleted this many days after it was made (plans/close-owner-gap-plan.md S4, "Items are kept 90 days")
PROCESS, AGENT = "routine", "scheduler"  # the job rows: activity_logic PROCESS_OF and NODES

MirrorFactory = Callable[[], Mirror | None]


class MirrorNotConfigured(Exception):
    """The mirror settings are empty: a routine cannot read the books."""


class UnknownKind(Exception):
    """The routine's kind is not in app/routines/registry.py (a kind removed from the code)."""


def _later(now: dt.datetime) -> dt.datetime:
    """The end of a run: the real clock, never before the tick's own `now` (tests pass a fixed now)."""
    return max(now, utcnow())


def _record(session: AsyncSession, sch: Schedule, run: ScheduleRun) -> None:
    """The audit event of a run that ended: ids, technical words and counts only."""
    session.add(AuditEvent(event="routine_run", detail={
        "schedule": sch.id, "run": str(run.id), "kind": sch.kind, "trigger": run.trigger, "state": run.state, "reason": run.reason,
        "error": run.error_class, "counts": dict(run.counts or {})}))


def _end(run: ScheduleRun, state: str, at: dt.datetime, *, reason: str | None = None, error_class: str | None = None,
         counts: dict | None = None) -> None:
    run.state, run.reason, run.error_class, run.finished_at = state, reason, error_class, at
    if counts is not None:
        run.counts = counts


async def recover(sm: async_sessionmaker[AsyncSession], now: dt.datetime | None = None) -> int:
    """At start: the routine jobs and runs a stopped process left "running" are failed. Safe only because one process runs routines (the
    api's single uvicorn process) and it is starting now, so nothing else is running one. Returns the runs failed."""
    now = now or utcnow()
    await fail_orphans(sm, process=PROCESS)
    async with sm() as s:
        rows = (await s.execute(select(ScheduleRun).where(ScheduleRun.state == "running"))).scalars().all()
        for r in rows:
            _end(r, "failed", now, error_class="Interrupted")
        await s.commit()
    return len(rows)


async def beat(sm: async_sessionmaker[AsyncSession], now: dt.datetime) -> None:
    async with sm() as s:
        value = {"at": now.isoformat()}
        row = await s.get(AppSetting, HEARTBEAT_KEY)
        if row is None:
            s.add(AppSetting(key=HEARTBEAT_KEY, value=value, updated_at=now))
        else:
            row.value, row.updated_at = value, now
        await s.commit()


async def _keep_beating(sm: async_sessionmaker[AsyncSession]) -> None:
    """Beats every BEAT_EVERY seconds while a run works (started and cancelled by _run). A failed beat is logged; the run goes on."""
    while True:
        await asyncio.sleep(BEAT_EVERY)
        try:
            await beat(sm, utcnow())
        except Exception:  # noqa: BLE001 - a missed beat must not stop the run
            log.exception("routine heartbeat could not be written")


async def cleanup(sm: async_sessionmaker[AsyncSession], now: dt.datetime) -> int:
    """Deletes delivered reports older than KEEP_DAYS. Returns how many."""
    async with sm() as s:
        res = await s.execute(delete(InboxItem).where(InboxItem.created_at < now - dt.timedelta(days=KEEP_DAYS)))
        await s.commit()
        return res.rowcount or 0


async def _taken(sm: async_sessionmaker[AsyncSession], schedule_id: int, slot_at: dt.datetime) -> bool:
    """A cheap look before the INSERT, so a slot already run is not tried again every 30 seconds (the INSERT stays the real guard)."""
    async with sm() as s:
        return (await s.execute(select(ScheduleRun.id).where(
            ScheduleRun.schedule_id == schedule_id, ScheduleRun.slot_at == slot_at, ScheduleRun.trigger == "scheduled").limit(1))).first() is not None


async def _skip_missed(sm: async_sessionmaker[AsyncSession], sch: Schedule, slot_at: dt.datetime, now: dt.datetime) -> ScheduleRun | None:
    run = ScheduleRun(id=uuid.uuid4(), schedule_id=sch.id, slot_at=slot_at, trigger="scheduled", state="skipped", reason="missed", counts={},
                      started_at=now, finished_at=now)
    try:
        async with sm() as s:
            s.add(run)
            _record(s, sch, run)
            await s.commit()
    except IntegrityError:
        return None  # recorded already
    return run


async def tick(sm: async_sessionmaker[AsyncSession], mirror_factory: MirrorFactory, now: dt.datetime) -> int:
    """One pass of the loop. Returns the number of slots it ran or recorded (done, skipped or failed)."""
    await beat(sm, now)
    async with sm() as s:
        active = (await s.execute(select(Schedule).where(Schedule.state == "active").order_by(Schedule.id))).scalars().all()
    handled = 0
    for sch in active:
        try:
            slot = due_slot(now, weekdays=sch.weekdays, at_local=sch.at_local, tz=sch.tz, active_since=as_utc(sch.active_since))
            if slot is None or await _taken(sm, sch.id, slot.at):
                continue
            if slot.missed:
                run = await _skip_missed(sm, sch, slot.at, now)
            else:
                run = await run_slot(sm, mirror_factory, sch.id, slot.at, trigger="scheduled", now=now)
            handled += run is not None
        except Exception:  # noqa: BLE001 - one routine must not stop the others
            log.exception("routine R-%s could not be handled", sch.id)
    await cleanup(sm, now)
    return handled


async def run_slot(sm: async_sessionmaker[AsyncSession], mirror_factory: MirrorFactory, schedule_id: int, slot_at: dt.datetime, *,
                   trigger: str, now: dt.datetime, started_by: uuid.UUID | None = None) -> ScheduleRun | None:
    """Claims the slot and runs it; returns the finished run. None when the routine is no longer active or the slot is taken already (another
    tick, another process, a second click)."""
    async with sm() as s:
        sch = await s.get(Schedule, schedule_id)
        if sch is None or sch.state != "active":
            return None
    run_id = uuid.uuid4()
    try:
        async with sm() as s:
            s.add(ScheduleRun(id=run_id, schedule_id=schedule_id, slot_at=slot_at, trigger=trigger, state="running", counts={},
                              started_by=started_by, started_at=now))
            await s.commit()
    except IntegrityError:
        return None
    try:
        await _run(sm, mirror_factory, run_id, now)
    except Exception as exc:  # noqa: BLE001 - the last net: a run never stays "running"
        log.exception("routine run could not be finished")
        async with sm() as s:
            run = await s.get(ScheduleRun, run_id)
            if run is not None and run.state == "running":
                _end(run, "failed", _later(now), error_class=type(exc).__name__[:80])
                await s.commit()
    async with sm() as s:
        return await s.get(ScheduleRun, run_id)


async def _checks(s: AsyncSession, sch: Schedule, now: dt.datetime) -> tuple[str | None, list[User]]:
    """The four checks before a run (module docstring). Returns (skip reason, recipients). Sends the routine back to draft where its approval
    or the kind's own condition no longer holds (the caller commits)."""
    if await is_paused(s):
        return "paused", []
    approver = await s.get(User, sch.approved_by) if sch.approved_by else None
    if not may_approve(approver):
        back_to_draft(sch, now)
        return "approver_not_allowed", []
    kind = KINDS.get(sch.kind)
    if kind is None:
        return None, []  # failed below, with the class name
    if kind.check is not None and (reason := await kind.check(s, sch)):
        back_to_draft(sch, now)
        return reason, []
    recipients = await qualified(s, kind, sch.recipients or [])
    if not recipients:
        return "no_recipients", []
    return None, recipients


async def _still_holds(s: AsyncSession, sch: Schedule) -> None:
    """The checks read again inside the run's own transaction, just before something stays (module docstring). Raises RunSkipped. Each read
    goes to the database (refresh, populate_existing), never to what the run loaded at its start."""
    if await is_paused(s):
        raise RunSkipped("paused")
    await s.refresh(sch)
    if sch.state != "active":
        raise RunSkipped("not_active")  # paused, cancelled or edited back to draft by a person during the run
    approver = await s.get(User, sch.approved_by, populate_existing=True) if sch.approved_by else None
    if not may_approve(approver):
        raise RunSkipped("approver_not_allowed", to_draft=True)
    kind = KINDS.get(sch.kind)
    if kind is not None and kind.check is not None and (reason := await kind.check(s, sch)):
        raise RunSkipped(reason, to_draft=True)


async def _run(sm: async_sessionmaker[AsyncSession], mirror_factory: MirrorFactory, run_id: uuid.UUID, now: dt.datetime) -> None:
    async with sm() as s:
        run = await s.get(ScheduleRun, run_id)
        sch = await s.get(Schedule, run.schedule_id)
        reason, recipients = await _checks(s, sch, now)
        if reason is not None:
            _end(run, "skipped", _later(now), reason=reason)
            _record(s, sch, run)
            await s.commit()
            return
        recipient_ids = [u.id for u in recipients]
        schedule_id, started_by = sch.id, run.started_by
    job_id = await start_job(sm, process=PROCESS, agent=AGENT, ref=f"schedule:{schedule_id}", requested_by=started_by)
    error = None
    beating = asyncio.create_task(_keep_beating(sm))
    try:
        async with sm() as s:
            run = await s.get(ScheduleRun, run_id)
            sch = await s.get(Schedule, schedule_id)
            kind = KINDS.get(sch.kind)
            if kind is None:
                raise UnknownKind()
            mirror = mirror_factory()
            if mirror is None:
                raise MirrorNotConfigured()
            await update_job(sm, job_id, step=sch.kind, tool="mirror_read")
            users = {u.id: u for u in (await s.execute(select(User).where(User.id.in_(recipient_ids)))).scalars()}
            recheck = functools.partial(_still_holds, s, sch)
            ctx = RunContext(session=s, schedule=sch, recipients=[users[i] for i in recipient_ids if i in users],
                             approver=await s.get(User, sch.approved_by), mirror=mirror,
                             today=as_utc(run.slot_at).astimezone(ZoneInfo(sch.tz)).date(), now=now, recheck=recheck)
            outcome = await kind.run(ctx)
            await recheck()  # the last look before the reports (and any missions) are committed
            for d in outcome.deliveries:
                s.add(InboxItem(user_id=d.user_id, run_id=run.id, schedule_id=sch.id, kind=sch.kind, title=d.title[:200], payload=d.payload,
                                created_at=now))
            run.job_id = job_id
            _end(run, "done", _later(now), counts={**outcome.counts, "delivered": len(outcome.deliveries)})
            _record(s, sch, run)
            await s.commit()
    except RunSkipped as skip:  # the run's transaction was rolled back when its block was left: nothing it made stays
        async with sm() as s:
            run = await s.get(ScheduleRun, run_id)
            sch = await s.get(Schedule, schedule_id)
            if skip.to_draft and sch.state == "active":
                back_to_draft(sch, _later(now))
            run.job_id = job_id
            _end(run, "skipped", _later(now), reason=skip.reason)
            _record(s, sch, run)
            await s.commit()
    except Exception as exc:  # noqa: BLE001 - recorded on the run and the job, by class name only
        error = type(exc).__name__[:80]
        log.warning("routine run failed (%s)", error)
        async with sm() as s:
            run = await s.get(ScheduleRun, run_id)
            sch = await s.get(Schedule, schedule_id)
            run.job_id = job_id
            _end(run, "failed", _later(now), error_class=error)
            _record(s, sch, run)
            await s.commit()
    finally:
        beating.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beating
    await finish_job(sm, job_id, ok=error is None, error=error)


async def run_forever(sm: async_sessionmaker[AsyncSession], mirror_factory: MirrorFactory, stop: asyncio.Event) -> None:
    try:
        failed = await recover(sm)
        if failed:
            log.warning("%s routine run(s) left running by a stopped process were marked failed", failed)
    except Exception:  # noqa: BLE001 - the loop still starts
        log.exception("routine recovery failed")
    while not stop.is_set():
        try:
            await tick(sm, mirror_factory, utcnow())
        except Exception:  # noqa: BLE001 - the loop outlives any one bad tick
            log.exception("routine tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=TICK_SECONDS)
        except TimeoutError:
            pass
