"""The sync worker: one process that starts runs on the schedule (app/sync/schedule.py), one at a time.

    python -m app.sync.worker                run forever (the `worker` service in docker compose, profile "sync")
    python -m app.sync.worker --once full    one supervised run now (kind light | full | bootstrap), then exit

It never starts a first load by itself (VO_SYNC_AUTO_BOOTSTRAP=false), idles with a visible state when the source or the mirror is not
configured, stops at once when the kill switch is off, and writes a heartbeat so the Sync status screen can show a dead worker.
A run left "running" by a crash is marked failed when the worker starts (it holds the lock then, so nobody else is running).
"""

import argparse
import asyncio
import logging
import signal
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import messenger_logic
from app.jobs import fail_orphans
from app.config import Settings, get_settings
from app.models import AppSetting, AuditEvent, SyncRun, as_utc, utcnow
from app.sync.proof import ProofConfig
from app.sync.runner import DriftConfig, RunResult, _enabled, advisory_lock, run_sync
from app.sync.schedule import Decision, RunFacts, ScheduleConfig, decide, parse_time
from app.sync.source import Json2Source, Source
from app.sync.writer import Json2Writer, Writer

log = logging.getLogger("vo.sync")

REQUEST_KEY = "sync_request"  # {"kind": "light" | "full", "by": user id, "at": iso}, written by POST /sync/now
HEARTBEAT_KEY = "sync_worker"  # {"at": iso, "state": idle | running | disabled | unconfigured}
REQUEST_MAX_AGE = timedelta(hours=6)  # a request older than this is dropped: nobody wants a surprise run days later
HEARTBEAT_SECONDS = 30
RUN_KINDS = ("light", "full", "bootstrap")


def schedule_from(settings: Settings) -> ScheduleConfig:
    return ScheduleConfig(
        light_minutes=settings.sync_light_minutes, full_at=parse_time(settings.sync_full_at), tz=settings.sync_tz,
        full_window_hours=settings.sync_full_window_hours, retry_minutes=settings.sync_retry_minutes,
        auto_bootstrap=settings.sync_auto_bootstrap)


class Heartbeat:
    """Written by a background task, so a run that takes an hour does not look like a dead worker."""

    def __init__(self, sm: async_sessionmaker[AsyncSession]):
        self.sm = sm
        self.state = "idle"

    async def beat(self) -> None:
        async with self.sm() as s:
            value = {"at": utcnow().isoformat(), "state": self.state}
            row = await s.get(AppSetting, HEARTBEAT_KEY)
            if row is None:
                s.add(AppSetting(key=HEARTBEAT_KEY, value=value))
            else:
                row.value, row.updated_at = value, utcnow()
            await s.commit()

    async def loop(self, every: float = HEARTBEAT_SECONDS) -> None:
        while True:
            try:
                await self.beat()
            except Exception:  # noqa: BLE001 - a failed beat must never stop the worker
                log.warning("heartbeat could not be written")
            await asyncio.sleep(every)


async def read_facts(sm: async_sessionmaker[AsyncSession]) -> RunFacts:
    async with sm() as s:
        runs = (await s.execute(select(SyncRun).where(SyncRun.kind.in_(RUN_KINDS)).order_by(SyncRun.id.desc()).limit(200))).scalars().all()
    if not runs:
        return RunFacts()
    full_ok = next((as_utc(r.started_at) for r in runs if r.kind in ("full", "bootstrap") and r.status in ("ok", "partial")), None)
    return RunFacts(any_run=True, last_started=as_utc(runs[0].started_at), last_failed=runs[0].status == "failed",
                    last_full_ok_started=full_ok)


async def take_request(sm: async_sessionmaker[AsyncSession], now: datetime) -> tuple[str | None, uuid.UUID | None]:
    """Reads and DELETES the pending "Sync now" request. An old or malformed one is deleted and ignored."""
    async with sm() as s:
        row = await s.get(AppSetting, REQUEST_KEY)
        if row is None:
            return None, None
        value = row.value or {}
        await s.delete(row)
        await s.commit()
    try:
        at = datetime.fromisoformat(value["at"])
        kind = value["kind"]
        by = uuid.UUID(value["by"]) if value.get("by") else None
    except (KeyError, ValueError, TypeError):
        log.warning("ignored a malformed sync request")
        return None, None
    if kind not in ("light", "full", "bootstrap") or now - as_utc(at) > REQUEST_MAX_AGE:
        log.warning("ignored a sync request (%s, from %s)", kind, at)
        return None, None
    return kind, by


async def recover_orphans(sm: async_sessionmaker[AsyncSession]) -> int:
    """Marks runs that are still "running" as failed. Only when this process holds the run lock: then no other worker is running."""
    engine = sm.kw["bind"]
    async with advisory_lock(engine) as got:
        if not got:
            return 0
        async with sm() as s:
            rows = (await s.execute(select(SyncRun).where(SyncRun.status == "running"))).scalars().all()
            for r in rows:
                r.status, r.finished_at = "failed", utcnow()
                r.counts = {**(r.counts or {}), "_failure": "the worker stopped during this run"}
            await s.commit()
        await fail_orphans(sm, process="sync")
        return len(rows)


async def tick(sm: async_sessionmaker[AsyncSession], source: Source | None, writer: Writer | None, cfg: ScheduleConfig,
               heartbeat: Heartbeat, *, now: datetime | None = None, activities: bool = False) -> RunResult | str:
    """One look at the clock. Returns the run's result, or why nothing ran: "unconfigured", "disabled", "nothing due"."""
    now = now or datetime.now(UTC)
    if source is None or writer is None:
        heartbeat.state = "unconfigured"
        return "unconfigured"
    if not await _enabled(sm):
        heartbeat.state = "disabled"
        return "disabled"
    heartbeat.state = "idle"
    kind, by = await take_request(sm, now)
    decision: Decision | None = decide(now, await read_facts(sm), cfg, kind)
    if decision is None:
        return "nothing due"
    log.info("sync run starting: %s (%s)", decision.kind, decision.reason)
    heartbeat.state = "running"
    try:
        result = await run_sync(sm, source, writer, kind=decision.kind, triggered_by=by,
                                proof=ProofConfig(), drift=DriftConfig(), activities=activities)
    finally:
        heartbeat.state = "idle"
    log.info("sync run %s ended %s, %s open error(s)", result.run_id, result.status, result.open_errors)
    return result


def build_clients(settings: Settings) -> tuple[Source | None, Writer | None]:
    if not settings.sync_configured:
        return None, None
    return (
        Json2Source(settings.sync_source_url, settings.sync_source_db, settings.sync_source_key.get_secret_value()),
        Json2Writer(settings.sync_mirror_url, settings.sync_mirror_db, settings.sync_mirror_key.get_secret_value()),
    )


async def housekeeping(sm: async_sessionmaker[AsyncSession], settings: Settings, last: datetime | None, *, now: datetime | None = None) -> datetime:
    """Once a day (and at the start): delete messenger messages past their retention. Runs whether or not the sync is switched on."""
    now = now or utcnow()
    if last is not None and now - last < timedelta(days=1):
        return last
    async with sm() as s:
        n = await messenger_logic.purge_expired(s, now, settings.messenger_retention_days)
        if n:
            s.add(AuditEvent(event="messages_purged", detail={"count": n, "days": settings.messenger_retention_days}))
        await s.commit()
    return now


HOUSEKEEPING_SECONDS = 60  # the daily clean-up gets this long; it must never hold up the sync


async def one_pass(settings: Settings, sm: async_sessionmaker[AsyncSession], source: Source | None, writer: Writer | None,
                   cfg: ScheduleConfig, heartbeat: Heartbeat, cleaned: datetime | None) -> datetime | None:
    """One turn of the loop: the daily clean-up, then one look at the sync clock. Returns when the clean-up last ran."""
    try:
        cleaned = await asyncio.wait_for(housekeeping(sm, settings, cleaned), timeout=HOUSEKEEPING_SECONDS)
    except Exception:  # noqa: BLE001 - a timeout too: tried again at the next tick
        log.exception("housekeeping failed")
    try:
        outcome = await tick(sm, source, writer, cfg, heartbeat, activities=settings.sync_activities)
        if isinstance(outcome, str):
            log.debug("sync tick: %s", outcome)
    except Exception:  # noqa: BLE001 - one bad tick must not end the worker; the next one tries again
        log.exception("sync tick failed")
    return cleaned


async def run_forever(settings: Settings, sm: async_sessionmaker[AsyncSession], stop: asyncio.Event) -> None:
    cfg = schedule_from(settings)
    source, writer = build_clients(settings)
    heartbeat = Heartbeat(sm)
    n = await recover_orphans(sm)
    if n:
        log.warning("marked %s run(s) left running by a crash as failed", n)
    if source is None:
        log.warning("the sync source or mirror is not configured (VO_SYNC_*): the worker only reports that it is alive")
    beat = asyncio.create_task(heartbeat.loop())
    cleaned: datetime | None = None
    try:
        while not stop.is_set():
            cleaned = await one_pass(settings, sm, source, writer, cfg, heartbeat, cleaned)
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.sync_poll_seconds)
            except TimeoutError:
                pass
    finally:
        beat.cancel()


async def run_once(settings: Settings, sm: async_sessionmaker[AsyncSession], kind: str) -> RunResult:
    source, writer = build_clients(settings)
    if source is None or writer is None:
        raise SystemExit("VO_SYNC_SOURCE_* and VO_SYNC_MIRROR_* are not all set")
    await recover_orphans(sm)
    return await run_sync(sm, source, writer, kind=kind, proof=ProofConfig(), drift=DriftConfig(),
                          activities=settings.sync_activities)


def main() -> None:
    from app.db import get_sessionmaker

    p = argparse.ArgumentParser(prog="python -m app.sync.worker")
    p.add_argument("--once", choices=RUN_KINDS, help="run one sync of this kind now, then exit")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    settings, sm = get_settings(), get_sessionmaker()
    if args.once:
        res = asyncio.run(run_once(settings, sm, args.once))
        print(f"run {res.run_id}: {res.status}, {res.open_errors} open error(s)")
        raise SystemExit(0 if res.status == "ok" else 1)

    async def _main() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        await run_forever(settings, sm, stop)

    asyncio.run(_main())


if __name__ == "__main__":
    main()
