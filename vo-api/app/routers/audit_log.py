"""Audit log (plan v2.1: "GET /audit-log"). Reviewer, auditor and ICX admin read the full log;
management reads only the summary (counts, no names, no addresses, no details). Read-only.
Reading the log is not itself logged (decision, plan silent)."""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require, require_any
from app.models import AuditEvent, User, as_utc, utcnow
from app.permissions import Capability, Role, capabilities_for
from app.schemas import AuditCount, AuditEventOut, AuditLogOut, AuditSummaryOut

router = APIRouter(prefix="/audit-log", tags=["audit"])


def mask_email(email: str | None) -> str | None:
    """"ann@example.com" -> "a***@example.com": the first letter and the company domain stay, so rows of the same person still look alike."""
    if not email or "@" not in email:
        return email
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


@router.get("", response_model=AuditLogOut)
async def read_log(
    event: str | None = Query(None, max_length=64),
    email: str | None = Query(None, max_length=320, description="part of the email, any case"),
    since: dt.date | None = None,
    until: dt.date | None = Query(None, description="inclusive"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(require(Capability.READ_AUDIT_LOG)),
    session: AsyncSession = Depends(get_session),
) -> AuditLogOut:
    # A reviewer sees their own address in full and everyone else's masked. The email filter must not become a way to read the masked part
    # (searching "ali" and counting hits), so for them it can only match their own events.
    see_all = Capability.READ_AUDIT_EMAILS in capabilities_for(Role(user.role))
    mine = user.email.lower()
    q = select(AuditEvent)
    if event:
        q = q.where(AuditEvent.event == event)
    if email and not see_all:
        q = q.where(func.lower(AuditEvent.email) == mine) if email.lower() in mine else q.where(false())
    elif email:
        like = email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        q = q.where(func.lower(AuditEvent.email).like(f"%{like.lower()}%", escape="\\"))
    if since:
        q = q.where(AuditEvent.at >= dt.datetime.combine(since, dt.time.min, dt.UTC))
    if until:
        q = q.where(AuditEvent.at < dt.datetime.combine(until + dt.timedelta(days=1), dt.time.min, dt.UTC))
    total = (await session.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await session.execute(q.order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(limit).offset(offset))).scalars()
    names = (await session.execute(select(AuditEvent.event).distinct().order_by(AuditEvent.event))).scalars().all()
    return AuditLogOut(
        items=[
            AuditEventOut(id=r.id, at=as_utc(r.at), event=r.event, ip=r.ip, detail=r.detail,
                          email=r.email if see_all or (r.email or "").lower() == mine else mask_email(r.email))
            for r in rows
        ],
        total=total,
        events=list(names),
    )


@router.get("/summary", response_model=AuditSummaryOut)
async def summary(
    days: int = Query(30, ge=1, le=366),
    _: User = Depends(require_any(Capability.READ_AUDIT_LOG, Capability.READ_AUDIT_SUMMARY)),
    session: AsyncSession = Depends(get_session),
) -> AuditSummaryOut:
    start = (utcnow() - dt.timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await session.execute(select(AuditEvent.event, AuditEvent.at).where(AuditEvent.at >= start))).all()
    by_event: dict[str, int] = {}
    by_day: dict[str, int] = {}
    for name, at in rows:
        by_event[name] = by_event.get(name, 0) + 1
        day = as_utc(at).date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
    # every day in the window, so a quiet day shows as 0 instead of vanishing
    all_days = [(start.date() + dt.timedelta(days=i)).isoformat() for i in range(days)]
    return AuditSummaryOut(
        days=days,
        total=len(rows),
        by_event=[AuditCount(key=k, count=v) for k, v in sorted(by_event.items(), key=lambda kv: (-kv[1], kv[0]))],
        by_day=[AuditCount(key=d, count=by_day.get(d, 0)) for d in all_days],
    )
