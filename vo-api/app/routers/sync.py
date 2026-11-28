"""Sync status for the app (design section 6, step S4). Read-only: nothing here starts or changes a sync.
/sync/freshness is for every signed-in user (the stale banner); /sync/status is the Admin screen (manage_users = ICX admin)."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import get_current_user, require
from app.models import AppSetting, SyncCursor, SyncError, SyncRun, User, as_utc
from app.permissions import Capability
from app.schemas import FreshnessOut, SyncCursorOut, SyncErrorOut, SyncRunOut, SyncStatusOut
from app.sync.runner import SETTING_KEY
from app.sync.status import freshness

router = APIRouter(prefix="/sync", tags=["sync"])


def _freshness_out(f) -> FreshnessOut:
    return FreshnessOut(state=f.state, data_time=f.data_time, stale_since=f.stale_since, last_run_at=f.last_run_at,
                        last_run_status=f.last_run_status)


@router.get("/freshness", response_model=FreshnessOut)
async def read_freshness(_: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> FreshnessOut:
    return _freshness_out(await freshness(session))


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
    last_proof = next((r.proof for r in runs if isinstance(r.proof, dict) and r.proof.get("ok") is not None), None)
    return SyncStatusOut(
        freshness=_freshness_out(await freshness(session)),
        enabled=not (setting and setting.value.get("enabled") is False),
        runs=[_run_out(r) for r in runs],
        open_errors=len(errors),
        errors=[SyncErrorOut(id=e.id, model=e.model, source_id=e.source_id, reason=e.reason, at=as_utc(e.at))
                for e in errors[:50]],
        cursors=[SyncCursorOut(model=c.model, write_date=c.write_date, updated_at=as_utc(c.updated_at)) for c in cursors],
        proof=last_proof)
