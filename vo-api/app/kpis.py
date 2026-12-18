"""Acceptance & KPIs (SOW section 20, "How we will know it works"): the eleven measures in the scope's order, each with what the office can
measure today. Nothing is estimated and nothing is a sample: a measure the office cannot read yet says why (state "not_built"), and a measure
that is built but has nothing to count yet says so (state "no_data").

States: measured | partial (some of it is measured, the rest is not built) | no_data | off (built, switched off here) | not_built.
Counts, durations and dates only: never a question, an answer, a record, a name or an amount.

Windows: answer time, missions, audit trail and alerts look back WINDOW_DAYS; the sync and the daily opens look back 7 local days (Settings.sync_tz).
The scope's targets are for "month 3" or "week 6" of real use: this page shows where the office stands, it does not say a target is met.
"""

import datetime as dt
import math
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import opens
from app.config import Settings
from app.models import AlertNotice, AuditEvent, DailyOpen, Mission, MissionEvent, SyncError, SyncRun, User, as_utc
from app.permissions import Role

WINDOW_DAYS = 30
SYNC_DAYS = 7
ADOPTION_DAYS = 7
BLOCKED_TOO_LONG = dt.timedelta(hours=48)  # the scope: "blocked > 48 h reviewed daily"
MAX_TIMED = 5000  # questions read for the answer-time percentiles; far more than this office asks in 30 days
CLOSED = ("done", "cancelled")

KEYS = ("latency", "accuracy", "permissions", "customer_desk", "missions", "drafts", "adoption", "audit", "voice", "availability", "silent_failures")


def percentile(values: list[int], p: float) -> int | None:
    """Nearest-rank percentile (no interpolation): the value at or below which p percent of the answers fall. None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def is_green(run: SyncRun) -> bool:
    """A green run: finished ok and its proof passed (the same proof the Sync status page shows)."""
    return run.status == "ok" and isinstance(run.proof, dict) and run.proof.get("ok") is True


def blocked_since(events: list[MissionEvent]) -> dt.datetime | None:
    """When the current blocked streak began: the first "blocked" after the last "unblocked". A new reason while blocked keeps the start."""
    start = None
    for e in sorted(events, key=lambda e: (as_utc(e.at), e.id)):
        if e.kind == "unblocked":
            start = None
        elif e.kind == "blocked" and start is None:
            start = as_utc(e.at)
    return start


async def _count(session: AsyncSession, q) -> int:
    return int((await session.execute(q)).scalar_one())


async def latency(session: AsyncSession, settings: Settings, since: dt.datetime) -> dict:
    """Request to answer, in milliseconds, from the `ms` the chat writes into its audit event (since 2026-12-18; older questions have none)."""
    rows = (await session.execute(select(AuditEvent.event, AuditEvent.detail).where(
        AuditEvent.event.in_(("question_asked", "question_failed")), AuditEvent.at >= since).order_by(AuditEvent.id.desc()).limit(MAX_TIMED))).all()
    answered = [d for e, d in rows if e == "question_asked"]
    ms = [int(d["ms"]) for d in answered if isinstance(d, dict) and isinstance(d.get("ms"), (int, float))]
    data = {"asked": len(rows), "answered": len(answered), "failed": len(rows) - len(answered), "timed": len(ms),
            "p50_ms": percentile(ms, 50), "p95_ms": percentile(ms, 95),
            "within_10s": sum(1 for v in ms if v <= 10_000), "within_60s": sum(1 for v in ms if v <= 60_000)}
    state = "measured" if ms else ("no_data" if settings.chat_ready or rows else "off")
    return {"state": state, "data": data}


async def accuracy(session: AsyncSession, settings: Settings, now: dt.datetime) -> dict:
    """Green sync runs per local day: every run compares counts, trial balance, open balances and payments with the live Odoo."""
    zone = ZoneInfo(settings.sync_tz)
    today = now.astimezone(zone).date()
    first = today - dt.timedelta(days=SYNC_DAYS - 1)
    start = dt.datetime.combine(first, dt.time(), zone).astimezone(dt.UTC)
    runs = (await session.execute(select(SyncRun).where(SyncRun.started_at >= start, SyncRun.status != "running"))).scalars().all()
    days = {first + dt.timedelta(days=i): {"runs": 0, "green": 0} for i in range(SYNC_DAYS)}
    for r in runs:
        day = as_utc(r.started_at).astimezone(zone).date()
        if day in days:
            days[day]["runs"] += 1
            days[day]["green"] += int(is_green(r))
    total = sum(d["runs"] for d in days.values())
    green = sum(d["green"] for d in days.values())
    open_errors = await _count(session, select(func.count(SyncError.id)).where(SyncError.resolved_at.is_(None)))
    data = {"runs": total, "green": green, "percent": round(100 * green / total, 1) if total else None, "open_errors": open_errors,
            "days": [{"date": d.isoformat(), **v} for d, v in days.items()]}
    state = "measured" if total else ("no_data" if settings.sync_configured else "off")
    return {"state": state, "data": data}


async def missions(session: AsyncSession, since: dt.datetime, now: dt.datetime) -> dict:
    """On time = done on or before its due date. Missions without a due date, and cancelled ones, are not counted for on-time."""
    closed = (await session.execute(select(Mission.closed_at, Mission.due_at).where(
        Mission.status == "done", Mission.closed_at >= since, Mission.due_at.is_not(None)))).all()
    on_time = sum(1 for c, d in closed if as_utc(c) <= as_utc(d))
    open_rows = (await session.execute(select(Mission.id, Mission.due_at, Mission.blocked_reason, Mission.updated_at)
                                       .where(Mission.status.not_in(CLOSED)))).all()
    overdue = sum(1 for _, d, _, _ in open_rows if d is not None and as_utc(d) < now)
    blocked = {i: as_utc(u) for i, _, b, u in open_rows if b}
    long_blocked = 0
    if blocked:
        events = (await session.execute(select(MissionEvent).where(MissionEvent.mission_id.in_(blocked),
                                                                   MissionEvent.kind.in_(("blocked", "unblocked"))))).scalars().all()
        by_mission: dict[int, list[MissionEvent]] = {}
        for e in events:
            by_mission.setdefault(e.mission_id, []).append(e)
        for mid, fallback in blocked.items():
            start = blocked_since(by_mission.get(mid, [])) or fallback
            long_blocked += int(now - start >= BLOCKED_TOO_LONG)
    data = {"closed_with_due": len(closed), "on_time": on_time, "percent": round(100 * on_time / len(closed), 1) if closed else None,
            "open": len(open_rows), "overdue": overdue, "blocked": len(blocked), "blocked_48h": long_blocked}
    return {"state": "measured" if closed else "no_data", "data": data}


async def adoption(session: AsyncSession, settings: Settings, now: dt.datetime) -> dict:
    """People who opened the app per local day, out of the people who can sign in today (the ICX admin is the platform, not a user, and is left
    out of both). Days before the first recorded open have no figure (None), so the days before tracking began do not count as days nobody came.
    The scope's other half, "internal WhatsApp groups retired", is not something the office can see: the state stays "partial"."""
    people = (User.is_active.is_(True)) & (User.role != Role.ICX_ADMIN.value)
    rows = (await session.execute(select(User.role, func.count(User.id)).where(people).group_by(User.role))).all()
    accounts = {r: n for r, n in rows}
    of = sum(accounts.values())
    today = opens.local_day(now, settings.sync_tz)
    first = today - dt.timedelta(days=ADOPTION_DAYS - 1)
    began = (await session.execute(select(func.min(DailyOpen.day)))).scalar_one_or_none()
    counted = dict((await session.execute(
        select(DailyOpen.day, func.count(func.distinct(DailyOpen.user_id))).join(User, User.id == DailyOpen.user_id)
        .where(DailyOpen.day >= first, people).group_by(DailyOpen.day))).all())
    days = []
    for i in range(ADOPTION_DAYS):
        d = first + dt.timedelta(days=i)
        tracked = began is not None and d >= began
        days.append({"date": d.isoformat(), "opened": counted.get(d, 0) if tracked else None, "of": of})
    tracked_days = [x for x in days if x["opened"] is not None]
    possible = of * len(tracked_days)
    percent = round(100 * sum(x["opened"] for x in tracked_days) / possible, 1) if possible else None
    data = {"accounts": accounts, "of": of, "today": counted.get(today, 0), "percent": percent, "days": days}
    return {"state": "partial" if counted else "no_data", "data": data}


async def audit_trail(session: AsyncSession, since: dt.datetime) -> dict:
    """The scope's measure is about writes; the office has no write path to Odoo, so what exists is the trail of what people did here."""
    events = await _count(session, select(func.count(AuditEvent.id)).where(AuditEvent.at >= since))
    moves = await _count(session, select(func.count(MissionEvent.id)).where(MissionEvent.at >= since))
    return {"state": "partial", "data": {"odoo_writes": 0, "events": events, "mission_events": moves}}


async def silent_failures(session: AsyncSession, settings: Settings, since: dt.datetime) -> dict:
    """The alert path: one episode is one trouble (stale copy, silent worker, high finding), told once per person."""
    rows = (await session.execute(select(AlertNotice.kind, func.count(func.distinct(AlertNotice.key)))
                                  .where(AlertNotice.created_at >= since).group_by(AlertNotice.kind))).all()
    failed = await _count(session, select(func.count(AlertNotice.id)).where(AlertNotice.state == "failed", AlertNotice.created_at >= since))
    data = {"alerts_on": settings.alerts_ready, "episodes": {k: n for k, n in rows}, "failed_sends": failed}
    return {"state": "partial" if settings.alerts_ready else "off", "data": data}


async def summary(session: AsyncSession, settings: Settings, now: dt.datetime) -> dict:
    since = now - dt.timedelta(days=WINDOW_DAYS)
    parts = {
        "latency": await latency(session, settings, since),
        "accuracy": await accuracy(session, settings, now),
        "permissions": {"state": "not_built", "data": {}},  # role refusal tests run with every build; the adversarial prompt suite is not built
        "customer_desk": {"state": "not_built", "data": {}},  # waits on the WhatsApp desk decision
        "missions": await missions(session, since, now),
        "drafts": {"state": "not_built", "data": {}},  # no draft reaches Odoo and no autonomy level is promoted
        "adoption": await adoption(session, settings, now),
        "audit": await audit_trail(session, since),
        "voice": {"state": "not_built", "data": {}},
        "availability": {"state": "partial", "data": {"uptime": None, "fallback": False}},  # health checks exist; no outside monitor, no second provider
        "silent_failures": await silent_failures(session, settings, since),
    }
    return {"generated_at": now, "window_days": WINDOW_DAYS, "sync_days": SYNC_DAYS, "tz": settings.sync_tz,
            "measures": [{"key": k, **parts[k]} for k in KEYS]}
