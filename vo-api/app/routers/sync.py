"""Sync status and "Sync now" for the app (design sections 2 and 6).
/sync/freshness is for every signed-in user (the stale banner); /sync/status and POST /sync/now are the Admin screen (manage_users =
ICX admin). The API never runs a sync itself: "Sync now" leaves a request that the worker picks up (app/sync/worker.py)."""

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, get_current_user, require
from app.models import AppSetting, SyncCursor, SyncError, SyncRun, User, as_utc, utcnow
from app.permissions import Capability
from app.schemas import (FreshnessOut, SyncCursorOut, SyncErrorOut, SyncRequestIn, SyncRequestOut, SyncRunOut,
                         SyncStatusOut, WorkerOut)
from app.sync.runner import SETTING_KEY
from app.sync.status import freshness
from app.sync.worker import HEARTBEAT_KEY, REQUEST_KEY

router = APIRouter(prefix="/sync", tags=["sync"])

WORKER_ALIVE_WITHIN = dt.timedelta(minutes=3)  # the worker beats every 30 s
RUNNING_STALE_AFTER = dt.timedelta(hours=6)  # a "running" row older than this is a crash, not a run


def _freshness_out(f) -> FreshnessOut:
    return FreshnessOut(state=f.state, data_time=f.data_time, stale_since=f.stale_since, last_run_at=f.last_run_at,
                        last_run_status=f.last_run_status)


@router.get("/freshness", response_model=FreshnessOut)
async def read_freshness(_: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> FreshnessOut:
    return _freshness_out(await freshness(session))


def _parse(value) -> dt.datetime | None:
    try:
        return as_utc(dt.datetime.fromisoformat(value))
    except (TypeError, ValueError):
        return None


def _run_out(r: SyncRun) -> SyncRunOut:
    counts = {k: v for k, v in (r.counts or {}).items() if isinstance(v, dict)}
    proof = r.proof if isinstance(r.proof, dict) else None
    return SyncRunOut(
        id=r.id, kind=r.kind, status=r.status, started_at=as_utc(r.started_at), finished_at=as_utc(r.finished_at),
        created=sum(c.get("created", 0) for c in counts.values()), updated=sum(c.get("updated", 0) for c in counts.values()),
        errors=sum(c.get("errors", 0) for c in counts.values()), failure=(r.counts or {}).get("_failure"),
        proof_ok=proof.get("ok") if proof else None, proof_level=proof.get("level") if proof else None)


@router.get("/status", response_model=SyncStatusOut)
async def read_status(_: User = Depends(require(Capability.MANAGE_USERS)),
                      session: AsyncSession = Depends(get_session)) -> SyncStatusOut:
    runs = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(20))).scalars().all()
    errors = (await session.execute(select(SyncError).where(SyncError.resolved_at.is_(None))
                                    .order_by(SyncError.id.desc()))).scalars().all()
    cursors = (await session.execute(select(SyncCursor).order_by(SyncCursor.model))).scalars().all()
    setting = await session.get(AppSetting, SETTING_KEY)
    beat = await session.get(AppSetting, HEARTBEAT_KEY)
    seen = _parse(beat.value.get("at")) if beat else None
    pending = await session.get(AppSetting, REQUEST_KEY)
    request = None
    if pending and _parse(pending.value.get("at")):
        request = SyncRequestOut(kind=pending.value.get("kind", "light"), at=_parse(pending.value["at"]))
    last_proof = next((r.proof for r in runs if isinstance(r.proof, dict) and r.proof.get("ok") is not None), None)
    return SyncStatusOut(
        freshness=_freshness_out(await freshness(session)),
        worker=WorkerOut(seen_at=seen, state=beat.value.get("state") if beat else None,
                         alive=bool(seen and utcnow() - seen < WORKER_ALIVE_WITHIN)),
        request=request,
        enabled=not (setting and setting.value.get("enabled") is False),
        runs=[_run_out(r) for r in runs],
        open_errors=len(errors),
        errors=[SyncErrorOut(id=e.id, model=e.model, source_id=e.source_id, reason=e.reason, at=as_utc(e.at))
                for e in errors[:50]],
        cursors=[SyncCursorOut(model=c.model, write_date=c.write_date, updated_at=as_utc(c.updated_at)) for c in cursors],
        proof=last_proof)


@router.post("/now", response_model=SyncRequestOut, status_code=status.HTTP_202_ACCEPTED)
async def sync_now(
    body: SyncRequestIn,
    request: Request,
    user: User = Depends(require(Capability.MANAGE_USERS)),
    session: AsyncSession = Depends(get_session),
) -> SyncRequestOut:
    """Leaves a request for the worker. One request at a time: asking again while one waits returns the waiting one."""
    setting = await session.get(AppSetting, SETTING_KEY)
    if setting and setting.value.get("enabled") is False:
        raise HTTPException(status.HTTP_409_CONFLICT, "Sync is switched off.")
    latest = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))).scalar_one_or_none()
    if latest and latest.status == "running" and utcnow() - as_utc(latest.started_at) < RUNNING_STALE_AFTER:
        raise HTTPException(status.HTTP_409_CONFLICT, "A sync is running now.")
    pending = await session.get(AppSetting, REQUEST_KEY)
    if pending and _parse(pending.value.get("at")):
        return SyncRequestOut(kind=pending.value.get("kind", "light"), at=_parse(pending.value["at"]))
    if body.kind == "light":  # a light run builds on a loaded mirror: the first load must be a full one
        loaded = (await session.execute(select(SyncRun.id).where(
            SyncRun.kind.in_(("full", "bootstrap")), SyncRun.status.in_(("ok", "partial"))).limit(1))).first()
        if loaded is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "No full sync has finished yet. Ask for a full sync first.")
    now = utcnow()
    session.add(AppSetting(key=REQUEST_KEY, value={"kind": body.kind, "by": str(user.id), "at": now.isoformat()}))
    audit(session, "sync_requested", user=user, request=request, detail={"kind": body.kind})
    await session.commit()
    return SyncRequestOut(kind=body.kind, at=now)
