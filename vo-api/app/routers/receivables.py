"""Accounting & collections (app/receivables_logic.py). Read-only, no model, no cost. Needs the mirror, like the dashboards (503 without it).
GET /receivables: receivables by age, the largest overdue customers and money collected, with the proof that the mirror matched Odoo."""

import asyncio
import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import receivables_logic as logic
from app.chat.mirror import Mirror, MirrorUnavailable
from app.config import get_settings
from app.db import get_session
from app.deps import require
from app.models import User, utcnow
from app.permissions import Capability
from app.routers.boards import ProofOut
from app.routers.chat import DataTimeOut, EvidenceOut
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.sync.status import freshness, last_passed_proof

log = logging.getLogger("vo.receivables")
router = APIRouter(prefix="/receivables", tags=["receivables"])


class BucketOut(BaseModel):
    key: str  # not_due, 1_30, 31_60, 61_90, over_90, no_due_date (app/chat/metrics.py AGING_BUCKETS)
    amount: float
    documents: int


class DebtorOut(BaseModel):
    name: str
    overdue: float
    documents: int
    oldest_due: dt.date | None  # None: the mirror refused the query, or no date came back for this customer
    days: int | None


class CollectedTodayOut(BaseModel):
    value: float
    payments: int


class CollectedOut(BaseModel):
    value: float
    previous: float
    change_pct: float | None


class MonthOut(BaseModel):
    month: str
    value: float


class ReceivablesOut(BaseModel):
    date: dt.date
    tz: str
    generated_at: dt.datetime
    date_from: dt.date
    date_to: dt.date
    previous_from: dt.date
    previous_to: dt.date
    open: float
    overdue: float
    overdue_documents: int
    buckets: list[BucketOut]
    collected_today: CollectedTodayOut
    collected: CollectedOut
    collected_months: list[MonthOut]
    debtors: list[DebtorOut]
    more_debtors: bool
    top_share_pct: float | None
    dates_read: bool
    not_available: list[str]
    evidence: list[EvidenceOut]
    data: DataTimeOut
    proof: ProofOut


@router.get("", response_model=ReceivablesOut)
async def receivables_page(
    user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> ReceivablesOut:
    if mirror is None:
        raise HTTPException(503, "Accounting and collections is not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(logic.figures, mirror, today)
    except MirrorUnavailable as exc:
        log.warning("receivables failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return ReceivablesOut(
        date=today, tz=get_settings().sync_tz, generated_at=utcnow(),
        date_from=data["from"], date_to=data["to"], previous_from=data["previous_from"], previous_to=data["previous_to"],
        open=data["open"], overdue=data["overdue"], overdue_documents=data["overdue_documents"], buckets=data["buckets"],
        collected_today=data["collected_today"], collected=data["collected"], collected_months=data["collected_months"],
        debtors=data["debtors"], more_debtors=data["more_debtors"], top_share_pct=data["top_share_pct"], dates_read=data["dates_read"],
        not_available=data["not_available"], evidence=data["evidence"],
        data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), proof=ProofOut(**await last_passed_proof(session)))
