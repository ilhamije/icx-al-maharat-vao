"""The executive dashboard (app/executive_logic.py; the design handoff's S20). Read-only, no model, no cost. Needs the mirror, like the other
dashboards (503 without it). GET /dashboards/executive?period=this_month|this_quarter|this_year."""

import asyncio
import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import executive_logic
from app.chat.mirror import Mirror, MirrorUnavailable
from app.db import get_session
from app.deps import require
from app.models import User, utcnow
from app.permissions import Capability
from app.routers.boards import ProofOut
from app.routers.chat import DataTimeOut, EvidenceOut
from app.routers.dashboards import RankedOut, get_dashboard_mirror, today_local
from app.sync.status import freshness, last_passed_proof

log = logging.getLogger("vo.executive")
router = APIRouter(prefix="/dashboards", tags=["dashboards"])


class ExecMoneyOut(BaseModel):
    value: float
    previous: float
    change_pct: float | None
    count: int  # documents for sales and purchases, payments for collected
    previous_count: int


class ExecOverdueOut(BaseModel):
    value: float
    count: int


class ExecMonthOut(BaseModel):
    month: str  # YYYY-MM
    sales: float
    purchases: float
    collected: float
    in_period: bool


class ExecutiveOut(BaseModel):
    period: str
    date_from: dt.date
    date_to: dt.date
    previous_from: dt.date
    previous_to: dt.date
    generated_at: dt.datetime
    sales: ExecMoneyOut
    purchases: ExecMoneyOut
    collected: ExecMoneyOut
    overdue: ExecOverdueOut
    months: list[ExecMonthOut]
    top_customers: list[RankedOut]
    customers_truncated: bool
    not_available: list[str]
    evidence: list[EvidenceOut]
    data: DataTimeOut
    proof: ProofOut


@router.get("/executive", response_model=ExecutiveOut)
async def executive(
    period: str = Query("this_month"),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> ExecutiveOut:
    """Read-only, no model, no cost: the period's sales, purchases and money collected with their last 12 months, what is overdue now, and
    the largest customers, with the proof that the mirror matched Odoo."""
    if period not in executive_logic.PERIODS:
        raise HTTPException(422, f"period must be one of {', '.join(executive_logic.PERIODS)}")
    if mirror is None:
        raise HTTPException(503, "The dashboards are not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(executive_logic.figures, mirror, period, today)
    except MirrorUnavailable as exc:
        log.warning("executive dashboard failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return ExecutiveOut(
        period=data["period"], date_from=data["from"], date_to=data["to"], previous_from=data["previous_from"], previous_to=data["previous_to"],
        generated_at=utcnow(), sales=data["sales"], purchases=data["purchases"], collected=data["collected"], overdue=data["overdue"],
        months=data["months"], top_customers=data["top_customers"], customers_truncated=data["customers_truncated"],
        not_available=data["not_available"], evidence=data["evidence"],
        data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), proof=ProofOut(**await last_passed_proof(session)))

