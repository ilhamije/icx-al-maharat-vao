"""Insight boards (SOW S13). Read-only, no model, no cost. Needs the mirror settings, like the dashboards (503 without them).
GET /boards/sales: the sales and customers board (app/boards_logic.py), with the proof that the mirror matched Odoo."""

import asyncio
import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import boards_logic as logic
from app.chat.mirror import Mirror, MirrorUnavailable
from app.dashboards_logic import PERIODS
from app.db import get_session
from app.deps import require
from app.models import User, utcnow
from app.permissions import Capability
from app.routers.chat import DataTimeOut, EvidenceOut
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.sync.status import freshness, last_passed_proof

log = logging.getLogger("vo.boards")
router = APIRouter(prefix="/boards", tags=["boards"])


class TotalOut(BaseModel):
    value: float
    previous: float
    change_pct: float | None
    documents: int


class CustomerOut(BaseModel):
    name: str
    value: float
    previous: float | None  # None: a row without a customer, nothing to compare
    change_pct: float | None
    documents: int


class StoppedCustomerOut(BaseModel):
    name: str
    previous_value: float
    last_invoice: dt.date | None
    days: int | None


class StoppedOut(BaseModel):
    checked: int  # how many of the comparison period's largest customers were looked at
    customers: list[StoppedCustomerOut]
    dates_read: bool  # False: the mirror refused the last-invoice query, so no days are shown


class BoardMonthOut(BaseModel):
    month: str
    value: float
    in_period: bool


class ProofOut(BaseModel):
    """The newest sync proof that passed: when, at which level, and which checks (app/sync/proof.py). None of it is set when no proof passed."""
    checked_at: dt.datetime | None = None
    level: str | None = None
    checks: list[str] = []
    models: int | None = None
    tb_cells: int | None = None


class BoardOut(BaseModel):
    board: str
    period: str
    date_from: dt.date
    date_to: dt.date
    previous_from: dt.date
    previous_to: dt.date
    department: str
    generated_at: dt.datetime
    build_ms: int
    total: TotalOut
    top_customers: list[CustomerOut]
    customers_truncated: bool
    top_share_pct: float | None
    months: list[BoardMonthOut]
    stopped: StoppedOut
    checks: dict[str, bool]
    not_available: list[str]
    evidence: list[EvidenceOut]
    data: DataTimeOut
    proof: ProofOut


@router.get("/sales", response_model=BoardOut)
async def sales_board(
    period: str = Query("this_quarter"),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> BoardOut:
    if period not in PERIODS:
        raise HTTPException(422, f"period must be one of {', '.join(PERIODS)}")
    if mirror is None:
        raise HTTPException(503, "The boards are not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(logic.sales_board, mirror, period, today)
    except MirrorUnavailable as exc:
        log.warning("sales board failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return BoardOut(
        board=data["board"], period=data["period"], date_from=data["from"], date_to=data["to"], previous_from=data["previous_from"],
        previous_to=data["previous_to"], department=data["department"], generated_at=utcnow(), build_ms=data["build_ms"],
        total=data["total"], top_customers=data["top_customers"], customers_truncated=data["customers_truncated"],
        top_share_pct=data["top_share_pct"], months=data["months"], stopped=data["stopped"], checks=data["checks"],
        not_available=data["not_available"], evidence=data["evidence"],
        data=DataTimeOut(state=fresh.state, data_time=fresh.data_time), proof=ProofOut(**await last_passed_proof(session)))
