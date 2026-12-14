"""The daily executive briefing (SOW S17), figures only (app/briefing.py). Read-only, no model, no cost. Needs the mirror, like the dashboards.
GET /briefing: today's briefing for the person asking. The "decisions needed" (open high-risk findings) only for a role that may see findings."""

import asyncio
import datetime as dt
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import briefing as logic
from app.chat.mirror import Mirror, MirrorUnavailable
from app.config import get_settings
from app.control import approvals
from app.db import get_session
from app.deps import require
from app.findings_logic import load_thresholds, score_range
from app.models import Finding, User, as_utc, utcnow
from app.permissions import Capability, capabilities_for
from app.routers.boards import ProofOut
from app.routers.chat import DataTimeOut, EvidenceOut
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.routers.findings import open_counts
from app.sync.status import freshness, last_passed_proof

log = logging.getLogger("vo.briefing")
router = APIRouter(prefix="/briefing", tags=["briefing"])
DECISIONS = 5


class MoneyOut(BaseModel):
    value: float
    previous: float
    change_pct: float | None


class SalesOut(MoneyOut):
    with_tax: float


class CollectedOut(MoneyOut):
    of_invoiced_pct: float | None


class ReceivablesOut(BaseModel):
    open: float
    overdue: float
    top_debtors: int
    top_debtors_share_pct: float | None
    more_debtors: bool


class DecisionOut(BaseModel):
    finding_id: uuid.UUID
    title_en: str
    title_ar: str
    reference: str
    score: int
    created_at: dt.datetime
    demo: bool


class FindingsOut(BaseModel):
    high: int
    medium: int
    low: int
    proposals_waiting: int
    decisions: list[DecisionOut] | None  # None: the role may not see findings (the ICX admin)


class BriefingOut(BaseModel):
    number: str
    date: dt.date
    tz: str
    generated_at: dt.datetime
    date_from: dt.date
    date_to: dt.date
    previous_from: dt.date
    previous_to: dt.date
    sales: SalesOut
    collected: CollectedOut
    receivables: ReceivablesOut
    findings: FindingsOut
    evidence: list[EvidenceOut]
    data: DataTimeOut
    proof: ProofOut


async def _findings(session: AsyncSession, may_see: bool) -> FindingsOut:
    th = await load_thresholds(session)
    counts = await open_counts(session, th)
    waiting = (await approvals(session, with_items=False))["waiting"]
    decisions = None
    if may_see:
        lo, _ = score_range("high", th)
        rows = (await session.execute(
            select(Finding).where(Finding.status == "open", Finding.score >= lo)
            .order_by(Finding.score.desc(), Finding.created_at).limit(DECISIONS))).scalars().all()
        decisions = [DecisionOut(finding_id=f.id, title_en=f.title_en, title_ar=f.title_ar, reference=f.reference, score=f.score,
                                 created_at=as_utc(f.created_at), demo=f.source == "demo") for f in rows]
    return FindingsOut(high=counts.high, medium=counts.medium, low=counts.low, proposals_waiting=waiting, decisions=decisions)


@router.get("", response_model=BriefingOut)
async def daily_briefing(
    user: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> BriefingOut:
    if mirror is None:
        raise HTTPException(503, "The briefing is not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(logic.figures, mirror, today)
    except MirrorUnavailable as exc:
        log.warning("briefing failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    may_see = Capability.VIEW_FINDINGS in capabilities_for(user.role)
    return BriefingOut(
        number=logic.number(today), date=today, tz=get_settings().sync_tz, generated_at=utcnow(),
        date_from=data["from"], date_to=data["to"], previous_from=data["previous_from"], previous_to=data["previous_to"],
        sales=data["sales"], collected=data["collected"], receivables=data["receivables"],
        findings=await _findings(session, may_see), evidence=data["evidence"],
        data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), proof=ProofOut(**await last_passed_proof(session)))
