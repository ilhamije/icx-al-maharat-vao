"""The team messenger's rules that need no request: the superadmin's switch and the retention purge."""

import datetime as dt

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import AppSetting, Message, User

SWITCH_KEY = "messenger"


async def switch_state(session: AsyncSession) -> dict:
    """On until somebody switches it off."""
    row = await session.get(AppSetting, SWITCH_KEY)
    v = row.value if row is not None and isinstance(row.value, dict) else {}
    return {"enabled": v.get("enabled") is not False, "by": v.get("by"), "at": v.get("at")}


async def set_enabled(session: AsyncSession, user: User, enabled: bool, now: dt.datetime) -> dict:
    value = {"enabled": enabled, "by": user.full_name, "at": now.isoformat()}
    row = await session.get(AppSetting, SWITCH_KEY)
    if row is None:
        session.add(AppSetting(key=SWITCH_KEY, value=value, updated_by=user.id, updated_at=now))
    else:
        row.value, row.updated_by, row.updated_at = value, user.id, now
    return value


async def purge_expired(session: AsyncSession, now: dt.datetime, days: int) -> int:
    """Delete every message sent more than `days` ago; returns how many lost their text. A message whose thread still has younger replies
    keeps an empty row ("message deleted") until those are gone too, so no reply loses its place."""
    cutoff = now - dt.timedelta(days=days)
    n = (await session.execute(select(func.count(Message.id)).where(Message.created_at < cutoff, Message.deleted_at.is_(None)))).scalar_one()
    # replies first, then the messages nobody's reply points at any more
    await session.execute(delete(Message).where(Message.created_at < cutoff, Message.parent_id.is_not(None)).execution_options(synchronize_session=False))
    reply = aliased(Message)
    threads = select(reply.parent_id).where(reply.parent_id.is_not(None))
    await session.execute(delete(Message).where(Message.created_at < cutoff, Message.id.not_in(threads)).execution_options(synchronize_session=False))
    await session.execute(update(Message).where(Message.created_at < cutoff, Message.deleted_at.is_(None))
                          .values(body="", mentions=None, pinned_at=None, pinned_by=None, deleted_at=now).execution_options(synchronize_session=False))
    return int(n)
