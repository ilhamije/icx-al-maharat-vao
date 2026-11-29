"""Live Dashboards, first slice: the finance summary (plans/dashboards-design.md). Read-only, no model, no cost.
Needs the mirror settings only (VO_SYNC_MIRROR_*); without them it answers 503 and the Overview page leaves the section out."""

import asyncio
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import dashboards_logic as logic
from app.chat.mirror import Json2Mirror, Mirror, MirrorUnavailable
from app.config import get_settings
from app.db import get_session
from app.deps import require
from app.models import User
from app.permissions import Capability
from app.routers.chat import DataTimeOut, EvidenceOut
from app.sync.status import freshness

log = logging.getLogger("vo.dashboards")
router = APIRouter(prefix="/dashboards", tags=["dashboards"])


class CardOut(BaseModel):
    id: str
    value: float
    previous: float | None
    change_pct: float | None
    evidence: list[EvidenceOut]
    caveat: str | None = None


class OverviewOut(BaseModel):
    period: str
    date_from: dt.date
    date_to: dt.date
    previous_from: dt.date
    previous_to: dt.date
    cards: list[CardOut]
    data: DataTimeOut


class MonthOut(BaseModel):
    month: str  # YYYY-MM
    value: float


class RankedOut(BaseModel):
    name: str
    value: float
    documents: int


class BreakdownOut(BaseModel):
    period: str
    date_from: dt.date
    date_to: dt.date
    months: list[MonthOut]
    top_customers: list[RankedOut]
    top_suppliers: list[RankedOut]
    customers_truncated: bool
    suppliers_truncated: bool
    evidence: list[EvidenceOut]
    data: DataTimeOut


def get_dashboard_mirror() -> Mirror | None:
    s = get_settings()
    if not s.mirror_ready:
        return None
    return Json2Mirror(s.sync_mirror_url, s.sync_mirror_db, s.sync_mirror_key.get_secret_value())


def today_local() -> dt.date:
    return dt.datetime.now(ZoneInfo(get_settings().sync_tz)).date()


@router.get("/overview", response_model=OverviewOut)
async def overview(
    period: str = Query("this_month"),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> OverviewOut:
    if period not in logic.PERIODS:
        raise HTTPException(422, f"period must be one of {', '.join(logic.PERIODS)}")
    if mirror is None:
        raise HTTPException(503, "The dashboards are not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        # the mirror reader is a blocking HTTP client: a thread keeps the API serving meanwhile
        data = await asyncio.to_thread(logic.overview, mirror, period, today)
    except MirrorUnavailable as exc:
        log.warning("dashboard failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return OverviewOut(
        period=data["period"], date_from=data["from"], date_to=data["to"], previous_from=data["previous_from"],
        previous_to=data["previous_to"], cards=[CardOut(**c) for c in data["cards"]],
        data=DataTimeOut(state=fresh.state, data_time=fresh.data_time))


@router.get("/overview/breakdown", response_model=BreakdownOut)
async def overview_breakdown(
    period: str = Query("this_month"),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> BreakdownOut:
    """Sales by month for the last 12 months, and the top 5 customers and suppliers of the period. Loaded after the cards so they appear first."""
    if period not in logic.PERIODS:
        raise HTTPException(422, f"period must be one of {', '.join(logic.PERIODS)}")
    if mirror is None:
        raise HTTPException(503, "The dashboards are not switched on: the mirror is not configured")
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(logic.breakdown, mirror, period, today)
    except MirrorUnavailable as exc:
        log.warning("dashboard breakdown failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return BreakdownOut(
        period=data["period"], date_from=data["from"], date_to=data["to"], months=data["months"],
        top_customers=data["top_customers"], top_suppliers=data["top_suppliers"],
        customers_truncated=data["customers_truncated"], suppliers_truncated=data["suppliers_truncated"],
        evidence=data["evidence"], data=DataTimeOut(state=fresh.state, data_time=fresh.data_time))
