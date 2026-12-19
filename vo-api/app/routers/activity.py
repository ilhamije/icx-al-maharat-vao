"""Agent activity (the live view): what the system actually did, read from our own records. Read-only: it writes nothing,
sends nothing and calls no model. Every role that may read the audit log or its summary may open it; nobody gets an email address or a
sign-in event here. The detail of an event (counts) is for the full roles; management gets the event without it."""

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity_logic import EVENT_NODE, NODES, WINDOW_HOURS, Signals, attention_list, node_states, proof_event, process_of, run_event, audit_result
from app.config import get_settings
from app.db import get_session
from app.deps import require_any
from app.findings_logic import load_thresholds
from app.models import AppSetting, AuditEvent, Finding, ScheduleRun, SyncError, SyncRun, User, as_utc, utcnow
from app.permissions import Capability, Role, capabilities_for
from app.routines import ALIVE_WITHIN as ROUTINES_ALIVE_WITHIN, HEARTBEAT_KEY as ROUTINES_HEARTBEAT_KEY
from app.schemas import ActivityEventOut, ActivityNodeOut, ActivityOut, AttentionOut
from app.sync.runner import SETTING_KEY
from app.sync.status import freshness
from app.sync.worker import HEARTBEAT_KEY

router = APIRouter(prefix="/activity", tags=["activity"])

FEED_LIMIT = 40
ALIVE_WITHIN = dt.timedelta(minutes=3)


def _parse(value) -> dt.datetime | None:
    try:
        return as_utc(dt.datetime.fromisoformat(value))
    except (TypeError, ValueError):
        return None


@router.get("", response_model=ActivityOut)
async def read_activity(
    user: User = Depends(require_any(Capability.READ_AUDIT_LOG, Capability.READ_AUDIT_SUMMARY)),
    session: AsyncSession = Depends(get_session),
) -> ActivityOut:
    now = utcnow()
    since = now - dt.timedelta(hours=WINDOW_HOURS)
    full = Capability.READ_AUDIT_LOG in capabilities_for(Role(user.role))

    runs = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(20))).scalars().all()
    audits = (await session.execute(select(AuditEvent).where(AuditEvent.event.in_(EVENT_NODE))
                                    .order_by(AuditEvent.id.desc()).limit(FEED_LIMIT))).scalars().all()
    created = (await session.execute(select(Finding).order_by(Finding.created_at.desc()).limit(10))).scalars().all()

    events: list[dict] = []
    for r in runs:
        events.append(run_event(r))
        if (pe := proof_event(r)):
            events.append(pe)
    for a in audits:
        events.append({"id": f"audit:{a.id}", "at": a.at, "node": EVENT_NODE[a.event], "type": a.event, "result": audit_result(a.event, a.detail),
                       "detail": a.detail if isinstance(a.detail, dict) else None})
    for f in created:
        events.append({"id": f"finding:{f.id}", "at": f.created_at, "node": "review", "type": "finding_created",
                       "result": "info", "detail": {"demo": f.source == "demo", "score": f.score}})
    events.sort(key=lambda e: as_utc(e["at"]), reverse=True)
    events = events[:FEED_LIMIT]

    # counts per node in the window: from the database, not from the capped feed
    counts: dict[str, int] = {}
    n_runs = (await session.execute(select(func.count()).select_from(SyncRun).where(SyncRun.started_at >= since))).scalar_one()
    counts["worker"] = n_runs
    for event, node in EVENT_NODE.items():
        n = (await session.execute(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event == event, AuditEvent.at >= since))).scalar_one()
        counts[node] = counts.get(node, 0) + n
    counts["review"] = counts.get("review", 0) + (await session.execute(
        select(func.count()).select_from(Finding).where(Finding.created_at >= since))).scalar_one()
    counts["audit"] = (await session.execute(select(func.count()).select_from(AuditEvent).where(AuditEvent.at >= since))).scalar_one()

    beat = await session.get(AppSetting, HEARTBEAT_KEY)
    seen = _parse(beat.value.get("at")) if beat else None
    alive = bool(seen and now - seen < ALIVE_WITHIN)
    wstate = beat.value.get("state") if beat else None
    fresh = await freshness(session)
    th = await load_thresholds(session)
    open_review = (await session.execute(select(func.count()).select_from(Finding).where(
        Finding.status == "open", Finding.score >= th.medium_min))).scalar_one()
    open_errors = (await session.execute(select(func.count()).select_from(SyncError).where(SyncError.resolved_at.is_(None)))).scalar_one()
    setting = await session.get(AppSetting, SETTING_KEY)
    switch_on = not (setting and setting.value.get("enabled") is False)
    last = runs[0] if runs else None
    last_proof = next((as_utc(r.finished_at or r.started_at) for r in runs
                       if isinstance(r.proof, dict) and r.proof.get("ok") is not None), None)

    last_question = (await session.execute(select(AuditEvent.event).where(
        AuditEvent.event.in_(("question_asked", "question_failed"))).order_by(AuditEvent.id.desc()).limit(1))).scalar_one_or_none()
    last_question_failed = last_question == "question_failed"

    routines_beat = await session.get(AppSetting, ROUTINES_HEARTBEAT_KEY)
    routines_seen = _parse(routines_beat.value.get("at")) if routines_beat and isinstance(routines_beat.value, dict) else None
    last_routine = (await session.execute(select(ScheduleRun.state).order_by(ScheduleRun.started_at.desc()).limit(1))).scalar_one_or_none()

    sig = Signals(
        worker_seen=seen is not None, worker_alive=alive, worker_state=wstate,
        last_run_status=last.status if last else None,
        last_run_recent=bool(last and as_utc(last.started_at) >= since), freshness=fresh.state,
        proof_recent=bool(last_proof and last_proof >= since), open_review=open_review, counts=counts,
        chat_ready=get_settings().chat_ready, last_question_failed=last_question_failed,
        routines_ready=get_settings().routines_ready, routines_alive=bool(routines_seen and now - routines_seen < ROUTINES_ALIVE_WITHIN),
        routine_running=last_routine == "running", last_routine_failed=last_routine == "failed")
    states = node_states(sig)
    last_at: dict[str, dt.datetime] = {}
    for e in events:
        last_at.setdefault(e["node"], as_utc(e["at"]))
    last_at.setdefault("source", last_at.get("worker"))
    last_at.setdefault("mirror", last_at.get("worker"))
    # The audit log is the record of every audit event (sign-ins and admin included), so its own last event is the newest of all of them. Before
    # this it showed "Active, 4 events" with no last event, because none of the events the feed lists belongs to the audit node.
    newest_audit = (await session.execute(select(func.max(AuditEvent.at)))).scalar_one_or_none()
    if newest_audit is not None:
        last_at["audit"] = as_utc(newest_audit)

    return ActivityOut(
        generated_at=now, window_hours=WINDOW_HOURS, detail=full,
        running=bool(last and last.status == "running") or wstate == "running",  # a sync only: the screen animates the sync's edges with it
        demo=get_settings().demo_mode,
        nodes=[ActivityNodeOut(key=k, built=b, state=states[k], last_at=last_at.get(k),
                               count=counts.get(k, 0) if b else 0) for k, b in NODES],
        events=[ActivityEventOut(id=e["id"], at=as_utc(e["at"]), node=e["node"], type=e["type"], result=e["result"],
                                 process=process_of(e["type"]),
                                 detail=e["detail"] if full else None) for e in events],
        attention=[AttentionOut(**a) for a in attention_list(
            freshness=fresh.state, open_errors=open_errors, worker_seen=seen is not None, worker_alive=alive,
            worker_state=wstate, open_review=open_review, switch_on=switch_on)],
    )
