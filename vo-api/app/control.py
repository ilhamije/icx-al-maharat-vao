"""The control tower (SOW S15: "the approvals queue, the autonomy level of every action type, spend caps per department, health indicators and a
kill switch"), on what this office really does today. Nothing here is a sample: a part that is not built says so.

The switch ("pause"): one app_settings row. While it is on, no paid model call starts (the chat answers 503 `paused`), no alert email is sent
(they wait, and expire as usual after VO_ALERTS_EXPIRE_HOURS) and no routine runs, not even one that calls no model (a slot that falls due is
recorded as skipped "paused", and Run now answers 409; plans/routines-design.md, 2026-12-18). Findings, the sync and every read keep working.

The autonomy table is fixed in code, because the levels are facts about what the code can do (for example: nothing here can write to Odoo).
Changing a level from the screen is not built.
"""

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import backups, spend
from app.config import Settings
from app.models import AlertNotice, AppSetting, AuditEvent, CostEntry, Finding, Mission, Proposal, Schedule, ScheduleRun, SyncRun, User, as_utc
from app.routines import ALIVE_WITHIN, HEARTBEAT_KEY
from app.sync.status import freshness

PAUSE_KEY = "office_paused"

# The SOW's levels (S15): shadow, suggest, draft, approve_then_act, act, locked; "off" = built but switched off here.
AUTONOMY: tuple[tuple[str, str], ...] = (
    ("answer_questions", "act"),  # reads the mirror and answers; writes nothing
    ("flag_findings", "act"),  # runs the checks and lists what looks wrong; writes nothing to Odoo
    ("propose_entries", "suggest"),  # a reviewer approves or rejects; even an approved entry is not written to Odoo (export not built)
    # 2026-12-18 (plans/chat-actions-design.md): the chat prepares a mission or a reminder and only the asker's Confirm makes it; inside the
    # office only (no Odoo write, nothing sent, no money). "off" while the chat is off, or while VO_CHAT_ACTIONS_ENABLED=false.
    ("chat_actions", "approve_then_act"),
    # 2026-12-18 (plans/routines-design.md): a routine a person set up and a manager approved runs by itself at its time (the briefing at 07:30)
    # and delivers in the app only; no model, nothing sent, no Odoo write. "off" while VO_ROUTINES_ENABLED=false or the mirror is not configured.
    ("run_routines", "act"),
    # missions a routine opens by itself (the collections follow-up, S5): "shadow" (it only reports what it would make) until a manager
    # switches an active collections routine to act; "off" like run_routines.
    ("routine_missions", "shadow"),
    ("send_alerts", "act"),  # emails staff about stale data, a silent worker or a high finding; "off" until switched on
    ("write_odoo", "locked"),  # post, change or delete anything in Odoo: the office has no write path
    ("approve_money", "locked"),  # expenses, discounts, credit, refunds: humans only (SOW S15 "Never")
)


async def pause_state(session: AsyncSession) -> dict:
    row = await session.get(AppSetting, PAUSE_KEY)
    v = row.value if row is not None and isinstance(row.value, dict) else {}
    return {"paused": bool(v.get("paused")), "by": v.get("by"), "at": v.get("at")}


async def is_paused(session: AsyncSession) -> bool:
    return (await pause_state(session))["paused"]


async def set_paused(session: AsyncSession, user: User, paused: bool, now: dt.datetime) -> dict:
    value = {"paused": paused, "by": user.full_name, "at": now.isoformat()}
    row = await session.get(AppSetting, PAUSE_KEY)
    if row is None:
        session.add(AppSetting(key=PAUSE_KEY, value=value, updated_by=user.id, updated_at=now))
    else:
        row.value, row.updated_by, row.updated_at = value, user.id, now
    return value


async def _count(session: AsyncSession, q) -> int:
    return int((await session.execute(q)).scalar_one())


async def approvals(session: AsyncSession, *, with_items: bool, limit: int = 20) -> dict:
    """Proposals waiting for a reviewer. The items (which finding) only for a person who may see findings; the ICX admin gets the count."""
    waiting = await _count(session, select(func.count(Proposal.id)).where(Proposal.state == "draft"))
    items = None
    if with_items:
        rows = (await session.execute(
            select(Proposal.id, Proposal.created_at, Finding.id, Finding.reference, Finding.title_en, Finding.title_ar, Finding.source)
            .join(Finding, Finding.id == Proposal.finding_id).where(Proposal.state == "draft")
            .order_by(Proposal.created_at).limit(limit))).all()
        items = [{"id": r[0], "created_at": as_utc(r[1]), "finding_id": r[2], "reference": r[3], "title_en": r[4], "title_ar": r[5],
                  "demo": r[6] == "demo"} for r in rows]
    return {"waiting": waiting, "items": items}


async def autonomy(session: AsyncSession, settings: Settings, now: dt.datetime) -> list[dict]:
    """Each action with its level and the evidence the office has for it (counts only; "since" is the start of the window)."""
    month_start, _ = spend.local_month(now, settings.sync_tz)
    since30 = now - dt.timedelta(days=30)
    asked = await _count(session, select(func.count(CostEntry.id)).where(CostEntry.purpose == "chat", CostEntry.at >= month_start))
    asked_ok = await _count(session, select(func.count(CostEntry.id)).where(CostEntry.purpose == "chat", CostEntry.at >= month_start, CostEntry.ok.is_(True)))
    engine = select(func.count(Finding.id)).where(Finding.source != "demo")
    flagged = await _count(session, engine.where(Finding.created_at >= since30))
    decided = await _count(session, engine.where(Finding.decided_at >= since30))
    demo = await _count(session, select(func.count(Finding.id)).where(Finding.source == "demo"))
    by_state = dict((await session.execute(select(Proposal.state, func.count(Proposal.id)).group_by(Proposal.state))).all())
    sent = await _count(session, select(func.count(AlertNotice.id)).where(AlertNotice.state == "sent", AlertNotice.sent_at >= since30))
    # Counted from the audit log, not from chat_actions: a card is deleted with its conversation, the record that it was confirmed is not.
    chat_acts = dict((await session.execute(
        select(AuditEvent.event, func.count(AuditEvent.id))
        .where(AuditEvent.event.in_(("chat_action_proposed", "chat_action_confirmed", "chat_action_dismissed")), AuditEvent.at >= since30)
        .group_by(AuditEvent.event))).all())
    since7 = now - dt.timedelta(days=7)
    runs = dict((await session.execute(
        select(ScheduleRun.state, func.count(ScheduleRun.id)).where(ScheduleRun.started_at >= since7).group_by(ScheduleRun.state))).all())
    made = await _count(session, select(func.count(Mission.id)).where(Mission.source == "routine", Mission.created_at >= since7))
    acting = await _count(session, select(func.count(Schedule.id)).where(
        Schedule.kind == "collections_followup", Schedule.state == "active", Schedule.mode == "act"))
    evidence = {
        "answer_questions": {"asked": asked, "answered": asked_ok, "since": month_start},
        "flag_findings": {"flagged": flagged, "decided": decided, "demo": demo, "since": since30},
        "propose_entries": {"approved": by_state.get("approved", 0), "rejected": by_state.get("rejected", 0), "waiting": by_state.get("draft", 0)},
        "chat_actions": {"confirmed": chat_acts.get("chat_action_confirmed", 0), "dismissed": chat_acts.get("chat_action_dismissed", 0),
                         "proposed": chat_acts.get("chat_action_proposed", 0), "since": since30},
        "run_routines": {"done": runs.get("done", 0), "skipped": runs.get("skipped", 0), "failed": runs.get("failed", 0), "since": since7},
        "routine_missions": {"made": made, "since": since7},
        "send_alerts": {"sent": sent, "since": since30},
        "write_odoo": {},
        "approve_money": {},
    }
    out = []
    for action, level in AUTONOMY:
        if action in ("answer_questions", "chat_actions") and not settings.chat_ready:
            level = "off"
        if action == "chat_actions" and not settings.chat_actions_enabled:
            level = "off"
        if action == "routine_missions" and acting:
            level = "act"
        if action in ("run_routines", "routine_missions") and not settings.routines_ready:
            level = "off"
        if action == "send_alerts" and not settings.alerts_ready:
            level = "off"
        out.append({"action": action, "level": level, "evidence": evidence[action]})
    return out


async def health(session: AsyncSession, settings: Settings, now: dt.datetime) -> list[dict]:
    """state: ok | warn | bad | off (switched off here) | none (not built) | unknown (not read by the app, or nothing recorded yet)."""
    out: list[dict] = []
    last_run = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))).scalar_one_or_none()
    if last_run is None:
        out.append({"key": "source", "state": "bad" if settings.sync_configured else "off", "at": None, "value": None})
    else:
        st = {"ok": "ok", "running": "ok", "partial": "warn"}.get(last_run.status, "bad")
        out.append({"key": "source", "state": st, "at": as_utc(last_run.finished_at or last_run.started_at), "value": None})

    fresh = await freshness(session)
    behind = None if fresh.data_time is None else max(0, int((now - fresh.data_time).total_seconds() // 60))
    out.append({"key": "mirror", "state": {"ok": "ok", "unproven": "warn"}.get(fresh.state, "bad"), "at": fresh.data_time, "value": behind})

    if not settings.chat_ready:
        out.append({"key": "model", "state": "off", "at": None, "value": None})
    else:
        last = (await session.execute(select(AuditEvent.event, AuditEvent.at).where(AuditEvent.event.in_(("question_asked", "question_failed")))
                                      .order_by(AuditEvent.id.desc()).limit(1))).first()
        failed = await _count(session, select(func.count(AuditEvent.id)).where(AuditEvent.event == "question_failed",
                                                                                 AuditEvent.at >= now - dt.timedelta(hours=24)))
        state = "ok" if last is None or last[0] == "question_asked" else "bad"
        out.append({"key": "model", "state": state, "at": as_utc(last[1]) if last else None, "value": failed})
    out.append({"key": "fallback", "state": "none", "at": None, "value": None})  # SOW: "a second provider, auto-switch": not built
    out.append({"key": "credit", "state": "unknown", "at": None, "value": None})  # the provider's balance is not read by the app

    backup = await backups.read(session, now, settings.alerts_backup_hours)  # the nightly dump of this office's own database (deploy/scripts/backup.sh)
    out.append({"key": "backup", "state": backup.state, "at": backup.at, "value": None})

    if not settings.alerts_ready:
        out.append({"key": "alerts", "state": "off", "at": None, "value": None})
    else:
        failed = await _count(session, select(func.count(AlertNotice.id)).where(AlertNotice.state == "failed"))
        pending = await _count(session, select(func.count(AlertNotice.id)).where(AlertNotice.state == "pending"))
        out.append({"key": "alerts", "state": "bad" if failed else "ok", "at": None, "value": pending})

    out.append(await _routines_health(session, settings, now))
    return out


async def _routines_health(session: AsyncSession, settings: Settings, now: dt.datetime) -> dict:
    """The routine runner (app/routines/runner.py): off while switched off; bad when its heartbeat is missing or older than 2 minutes (it beats
    every 30 s); warn when it is alive but a run failed in the last 24 hours (`at` is then that failure); else ok (`at` the last beat).
    `value`: runs failed in the last 24 hours."""
    if not settings.routines_ready:
        return {"key": "routines", "state": "off", "at": None, "value": None}
    row = await session.get(AppSetting, HEARTBEAT_KEY)
    try:
        beat = as_utc(dt.datetime.fromisoformat(row.value.get("at"))) if row is not None else None
    except (AttributeError, TypeError, ValueError):
        beat = None
    since = now - dt.timedelta(hours=24)
    failed = await _count(session, select(func.count(ScheduleRun.id)).where(ScheduleRun.state == "failed", ScheduleRun.started_at >= since))
    if beat is None or now - beat > ALIVE_WITHIN:
        return {"key": "routines", "state": "bad", "at": beat, "value": failed}
    if failed:
        last = (await session.execute(select(func.max(ScheduleRun.started_at)).where(
            ScheduleRun.state == "failed", ScheduleRun.started_at >= since))).scalar_one()
        return {"key": "routines", "state": "warn", "at": as_utc(last), "value": failed}
    return {"key": "routines", "state": "ok", "at": beat, "value": 0}
