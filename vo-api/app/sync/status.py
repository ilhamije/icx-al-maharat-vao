"""What the rest of the app may know about the sync: is the mirror proven to match the source, and since when it is not.

Derived from the sync_runs rows (the newest run that has a taken proof), never stored separately.
  no_data   no run yet
  unproven  runs exist, no proof was ever taken
  ok        the latest proof passed
  stale     the latest proof failed: a banner shows the data time and agent writes must pause (`ensure_fresh`)
"""

import datetime as dt
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SyncRun, as_utc

_LOOKBACK = 100  # proofs scanned to find when the current stale streak began


@dataclass
class Freshness:
    state: str
    data_time: dt.datetime | None = None  # when the mirror was last proven equal to the source
    stale_since: dt.datetime | None = None  # first failing proof of the current streak
    last_run_at: dt.datetime | None = None
    last_run_status: str | None = None


async def freshness(session: AsyncSession) -> Freshness:
    last = (await session.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))).scalar_one_or_none()
    if last is None:
        return Freshness("no_data")
    out = Freshness("unproven", last_run_at=as_utc(last.finished_at or last.started_at), last_run_status=last.status)
    recent = (await session.execute(
        select(SyncRun).where(SyncRun.proof.is_not(None)).order_by(SyncRun.id.desc()).limit(_LOOKBACK))).scalars().all()
    taken = [r for r in recent if isinstance(r.proof, dict) and r.proof.get("ok") is not None]
    if not taken:
        return out
    newest = taken[0]
    if newest.proof["ok"]:
        out.state, out.data_time = "ok", as_utc(newest.finished_at or newest.started_at)
        return out
    out.state = "stale"
    streak_start = newest
    for r in taken:
        if r.proof["ok"]:
            out.data_time = as_utc(r.finished_at or r.started_at)
            break
        streak_start = r
    out.stale_since = as_utc(streak_start.finished_at or streak_start.started_at)
    return out


async def is_stale(session: AsyncSession) -> bool:
    return (await freshness(session)).state == "stale"


async def ensure_fresh(session: AsyncSession) -> None:
    """For any endpoint that lets an agent write proposals: refuse while the copy is not proven equal to the source.
    (No such endpoint exists yet; the first one must call this.)"""
    f = await freshness(session)
    if f.state == "stale":
        raise HTTPException(status.HTTP_409_CONFLICT, "The accounting data is out of date. Writes are paused until the "
                            "next successful sync check.")

