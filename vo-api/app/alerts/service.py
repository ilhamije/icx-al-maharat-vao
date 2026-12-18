"""The alert path: look at the facts, queue one notice per person and episode, send what is queued.

Runs inside the API process (started by main.py when VO_ALERTS_ENABLED and SMTP are set), NOT inside the sync worker: a worker that has died
cannot report its own death. Two runs at once are harmless: the unique key (user, key, channel) stops a double notice.
Delivery is best effort and never raises into the API: a failed send is retried a few times, then stays failed (visible in the table).
"""

import asyncio
import datetime as dt
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import backups
from app.alerts.logic import AUDIENCE, Condition, conditions, render
from app.alerts.mail import Mailer
from app.config import Settings
from app.control import is_paused
from app.findings_logic import load_thresholds
from app.models import AlertNotice, AppSetting, AuditEvent, Finding, User, as_utc, utcnow
from app.sync.status import freshness
from app.sync.worker import HEARTBEAT_KEY

log = logging.getLogger("vo.alerts")


async def gather(session: AsyncSession, settings: Settings, now: dt.datetime) -> list[Condition]:
    fresh = await freshness(session)
    beat = await session.get(AppSetting, HEARTBEAT_KEY)
    beat_at = None
    if beat:
        try:
            beat_at = as_utc(dt.datetime.fromisoformat(beat.value.get("at")))
        except (TypeError, ValueError):
            beat_at = None
    th = await load_thresholds(session)
    since = now - dt.timedelta(hours=24)
    ids = (await session.execute(select(Finding.id).where(
        Finding.status == "open", Finding.source != "demo", Finding.score >= th.high_min, Finding.created_at >= since))).scalars().all()
    backup = await backups.read(session, now, settings.alerts_backup_hours)
    return conditions(stale=fresh.state == "stale", stale_since=fresh.stale_since, heartbeat_at=beat_at, now=now,
                      silent_minutes=settings.alerts_worker_silent_minutes, high_finding_ids=[str(i) for i in ids],
                      backup_episode=backup.episode)


async def queue(sm: async_sessionmaker[AsyncSession], settings: Settings, *, now: dt.datetime | None = None) -> int:
    """Creates the notices that do not exist yet. Returns how many were created."""
    now = now or utcnow()
    created = 0
    async with sm() as s:
        conds = await gather(s, settings, now)
        users = (await s.execute(select(User).where(User.is_active.is_(True)))).scalars().all()
    for c in conds:
        for u in users:
            if u.role not in {r.value for r in AUDIENCE[c.kind]}:
                continue
            try:
                async with sm() as s:
                    s.add(AlertNotice(user_id=u.id, key=c.key, kind=c.kind, channel="email", created_at=now, updated_at=now))
                    await s.commit()
                created += 1
            except IntegrityError:
                pass  # told already
    return created


async def deliver(sm: async_sessionmaker[AsyncSession], settings: Settings, mailer: Mailer, *, now: dt.datetime | None = None) -> int:
    """Sends what is due, ONE email per person per call (their notices grouped). Returns the number of emails sent. Nothing is sent while the
    control tower's switch is on: the notices wait, and expire as usual."""
    now = now or utcnow()
    async with sm() as s:
        if await is_paused(s):
            return 0
    expire = now - dt.timedelta(hours=settings.alerts_expire_hours)
    retry = now - dt.timedelta(minutes=settings.alerts_retry_minutes)
    async with sm() as s:
        rows = (await s.execute(select(AlertNotice).where(AlertNotice.state.in_(("pending", "failed"))).order_by(AlertNotice.id))).scalars().all()
        users = {u.id: u for u in (await s.execute(select(User))).scalars().all()}
        due: dict = {}
        for n in rows:
            u = users.get(n.user_id)
            if as_utc(n.created_at) < expire:
                n.state, n.error, n.updated_at = "skipped", "expired", now  # old news is never sent
            elif u is None or not u.is_active:
                n.state, n.error, n.updated_at = "skipped", "inactive", now
            elif n.state == "failed" and (n.attempts >= settings.alerts_max_attempts or as_utc(n.updated_at) > retry):
                continue
            else:
                due.setdefault(n.user_id, []).append(n)
        await s.commit()
    sent = 0
    for uid, notices in due.items():
        u = users[uid]
        subject, body = render([n.kind for n in notices], u.language, settings.app_url)
        error = None
        try:
            await asyncio.to_thread(mailer.send, u.email, subject, body)
        except Exception as exc:  # noqa: BLE001 - one bad address must not stop the others
            error = type(exc).__name__[:60]
            log.warning("alert email could not be sent (%s)", error)
        async with sm() as s:
            for n in notices:
                row = await s.get(AlertNotice, n.id)
                row.attempts += 1
                row.updated_at = now
                if error is None:
                    row.state, row.sent_at, row.error = "sent", now, None
                else:
                    row.state, row.error = "failed", error
            if error is None:  # counts only, like every audit event about content
                s.add(AuditEvent(event="alert_sent", user_id=u.id, email=u.email, detail={"count": len(notices), "kinds": sorted({n.kind for n in notices})}))
            await s.commit()
        sent += error is None
    return sent


async def cycle(sm: async_sessionmaker[AsyncSession], settings: Settings, mailer: Mailer) -> tuple[int, int]:
    return await queue(sm, settings), await deliver(sm, settings, mailer)


async def run_forever(sm: async_sessionmaker[AsyncSession], settings: Settings, mailer: Mailer, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await cycle(sm, settings, mailer)
        except Exception:  # noqa: BLE001 - the loop outlives any one bad cycle
            log.exception("alert cycle failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.alerts_poll_seconds)
        except TimeoutError:
            pass
