"""Daily opens: who opened the app on which local day (the SOW's adoption measure, section 20). One row per person per day; a second report
the same day only moves `last_at`. The day follows Settings.sync_tz, like every other day in the office."""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DailyOpen


def local_day(now: dt.datetime, tz: str) -> dt.date:
    return now.astimezone(ZoneInfo(tz)).date()


async def record(session: AsyncSession, user_id: uuid.UUID, now: dt.datetime, tz: str) -> None:
    day = local_day(now, tz)
    q = select(DailyOpen).where(DailyOpen.user_id == user_id, DailyOpen.day == day)
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        session.add(DailyOpen(user_id=user_id, day=day, first_at=now, last_at=now))
        try:
            await session.commit()
            return
        except IntegrityError:  # two tabs reported in the same instant: the other one made the row
            await session.rollback()
            row = (await session.execute(q)).scalar_one()
    row.last_at = now
    await session.commit()
