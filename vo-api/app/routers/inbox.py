"""The reports routines delivered to the person asking (Reports > Delivered, and "Needs you" for the unread ones; plans/routines-design.md,
2026-12-18). Each report is frozen as it was at run time. Own items only: somebody else's item answers 404, as if it did not exist.
Who: view_dashboards, the audience of today's routines (not staff). Reports are deleted by the routine runner after 90 days."""

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require
from app.models import InboxItem, User, as_utc, utcnow
from app.permissions import Capability

router = APIRouter(prefix="/inbox", tags=["routines"])
VIEW = require(Capability.VIEW_DASHBOARDS)


class InboxItemOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    schedule_id: int
    kind: str
    title: str
    created_at: dt.datetime
    read_at: dt.datetime | None


class InboxOut(BaseModel):
    items: list[InboxItemOut]
    unread: int  # all of the person's unread items, not only those listed


class InboxDetailOut(InboxItemOut):
    payload: dict


class ReadOut(BaseModel):
    read_at: dt.datetime


def _fields(i: InboxItem) -> dict:
    return dict(id=i.id, run_id=i.run_id, schedule_id=i.schedule_id, kind=i.kind, title=i.title, created_at=as_utc(i.created_at),
                read_at=as_utc(i.read_at))


async def _own(session: AsyncSession, user: User, item_id: uuid.UUID) -> InboxItem:
    item = await session.get(InboxItem, item_id)
    if item is None or item.user_id != user.id:  # someone else's report does not exist for you
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return item


@router.get("", response_model=InboxOut)
async def my_inbox(unread: bool = Query(False), limit: int = Query(50, ge=1, le=100), user: User = Depends(VIEW),
                   session: AsyncSession = Depends(get_session)) -> InboxOut:
    """Newest first. unread=1: only those not opened yet."""
    q = select(InboxItem).where(InboxItem.user_id == user.id)
    if unread:
        q = q.where(InboxItem.read_at.is_(None))
    rows = (await session.execute(q.order_by(InboxItem.created_at.desc()).limit(limit))).scalars().all()
    count = (await session.execute(select(func.count(InboxItem.id)).where(InboxItem.user_id == user.id, InboxItem.read_at.is_(None)))).scalar_one()
    return InboxOut(items=[InboxItemOut(**_fields(i)) for i in rows], unread=int(count))


@router.get("/{item_id}", response_model=InboxDetailOut)
async def read_item(item_id: uuid.UUID, user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> InboxDetailOut:
    """The report with its frozen payload. Opening it does not mark it read: the screen does that (POST .../read)."""
    item = await _own(session, user, item_id)
    return InboxDetailOut(**_fields(item), payload=item.payload)


@router.post("/{item_id}/read", response_model=ReadOut)
async def mark_read(item_id: uuid.UUID, user: User = Depends(VIEW), session: AsyncSession = Depends(get_session)) -> ReadOut:
    item = await _own(session, user, item_id)
    if item.read_at is None:
        item.read_at = utcnow()
        await session.commit()
    return ReadOut(read_at=as_utc(item.read_at))
