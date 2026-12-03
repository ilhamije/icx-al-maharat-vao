"""The job table's writer. Reporting is best effort: a job row that cannot be written must never stop the work it describes
(a sync run matters more than its progress bar), so every call here logs and swallows its own failure.

What goes in a row is limited on purpose (see models.Job): technical step names and short error classes only."""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Job, utcnow

log = logging.getLogger("vo.jobs")

STATES = ("queued", "running", "done", "failed")


def percent(done: int, total: int | None) -> int | None:
    """A percent only where the job knows its total. No total, or a total of 0, is None: the screen then shows the step name."""
    if not total or total <= 0:
        return None
    return max(0, min(100, round(100 * done / total)))


async def start_job(sm: async_sessionmaker[AsyncSession], *, process: str, agent: str, tool: str | None = None,
                    total: int | None = None, ref: str | None = None, requested_by: uuid.UUID | None = None) -> uuid.UUID | None:
    try:
        async with sm() as s:
            now = utcnow()
            job = Job(process=process, agent=agent, tool=tool, state="running", total=total, ref=ref,
                      requested_by=requested_by, created_at=now, started_at=now, updated_at=now)
            s.add(job)
            await s.commit()
            return job.id
    except Exception:  # noqa: BLE001
        log.warning("job row could not be written (start)", exc_info=True)
        return None


async def update_job(sm: async_sessionmaker[AsyncSession], job_id: uuid.UUID | None, *, step: str | None = None,
                     tool: str | None = None, done: int | None = None) -> None:
    if job_id is None:
        return
    try:
        async with sm() as s:
            job = await s.get(Job, job_id)
            if job is None or job.state != "running":
                return
            if step is not None:
                job.step = step[:64]
            if tool is not None:
                job.tool = tool[:32]
            if done is not None:
                job.done = done
            job.updated_at = utcnow()
            await s.commit()
    except Exception:  # noqa: BLE001
        log.warning("job row could not be written (update)", exc_info=True)


async def finish_job(sm: async_sessionmaker[AsyncSession], job_id: uuid.UUID | None, *, ok: bool, error: str | None = None) -> None:
    if job_id is None:
        return
    try:
        async with sm() as s:
            job = await s.get(Job, job_id)
            if job is None or job.state in ("done", "failed"):
                return
            job.state = "done" if ok else "failed"
            job.finished_at = job.updated_at = utcnow()
            job.tool = None  # nothing is in use any more
            if ok and job.total:
                job.done = job.total
            job.error = None if ok else (error or "failed")[:120]
            await s.commit()
    except Exception:  # noqa: BLE001
        log.warning("job row could not be written (finish)", exc_info=True)


async def fail_orphans(sm: async_sessionmaker[AsyncSession], *, process: str) -> int:
    """Jobs still "running" after a crash. Call it only where the matching work is known to be dead (the worker holds its lock)."""
    async with sm() as s:
        rows = (await s.execute(select(Job).where(Job.state == "running", Job.process == process))).scalars().all()
        now: datetime = utcnow()
        for j in rows:
            j.state, j.finished_at, j.updated_at, j.tool = "failed", now, now, None
            j.error = "the worker stopped during this job"
        await s.commit()
        return len(rows)
