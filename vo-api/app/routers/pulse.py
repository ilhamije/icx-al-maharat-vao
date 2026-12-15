"""GET /dashboards/today: the pulse of the day on the Dashboard (app/pulse_logic.py). Read-only, no model, no cost. Needs the mirror, like the
other dashboards (503 without it, 409 before the first sync, 502 when the copy cannot be read)."""

import asyncio
import datetime as dt
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import pulse_logic
from app.chat.mirror import Mirror, MirrorUnavailable
from app.db import get_session
from app.deps import require
from app.models import User
from app.permissions import Capability
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.sync.status import freshness

log = logging.getLogger("vo.pulse")
router = APIRouter(prefix="/dashboards", tags=["dashboards"])


class DayOut(BaseModel):
    value: float
    count: int  # invoices and credit notes for sales, payments for collected
    yesterday: float
    yesterday_count: int


class TodayOut(BaseModel):
    date: dt.date
    yesterday: dt.date
    sales: DayOut
    collected: DayOut


@router.get("/today", response_model=TodayOut)
async def today_pulse(
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> TodayOut:
    if mirror is None:
        raise HTTPException(503, "The dashboards are not switched on: the mirror is not configured")
    if (await freshness(session)).state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    try:
        data = await asyncio.to_thread(pulse_logic.figures, mirror, today)
    except MirrorUnavailable as exc:
        log.warning("pulse of the day failed: %s", exc)
        raise HTTPException(502, "The figures could not be read right now. Try again in a moment.") from None
    return TodayOut(**data)
