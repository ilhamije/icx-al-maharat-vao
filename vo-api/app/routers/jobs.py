"""The job queue for the Office floor: what is waiting, running, failed or just done. Read-only. Same readers as Agent activity (the
rows hold technical words and counts only, see models.Job). A percent is returned only when the job knows its total."""

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_any
from app.jobs import percent
from app.models import Job, User, as_utc, utcnow
from app.permissions import Capability
from app.schemas import JobOut, JobsOut

router = APIRouter(prefix="/jobs", tags=["jobs"])

RECENT_HOURS = 24
LIMIT = 30


def _out(j: Job) -> JobOut:
    return JobOut(id=str(j.id), process=j.process, agent=j.agent, tool=j.tool, state=j.state, step=j.step, done=j.done, total=j.total,
                  percent=percent(j.done, j.total) if j.state == "running" else None, created_at=as_utc(j.created_at),
                  started_at=as_utc(j.started_at), finished_at=as_utc(j.finished_at), error=j.error)


@router.get("", response_model=JobsOut)
async def read_jobs(user: User = Depends(require_any(Capability.READ_AUDIT_LOG, Capability.READ_AUDIT_SUMMARY)),
                    session: AsyncSession = Depends(get_session)) -> JobsOut:
    since = utcnow() - dt.timedelta(hours=RECENT_HOURS)
    live = (await session.execute(select(Job).where(Job.state.in_(("queued", "running"))).order_by(Job.created_at))).scalars().all()
    ended = (await session.execute(select(Job).where(Job.state.in_(("done", "failed")), Job.finished_at >= since)
                                   .order_by(Job.finished_at.desc()).limit(LIMIT))).scalars().all()
    return JobsOut(
        queued=[_out(j) for j in live if j.state == "queued"],
        running=[_out(j) for j in live if j.state == "running"],
        failed=[_out(j) for j in ended if j.state == "failed"],
        done=[_out(j) for j in ended if j.state == "done"],
        window_hours=RECENT_HOURS)
