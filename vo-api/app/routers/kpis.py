"""Acceptance & KPIs (SOW section 20): the scope's eleven measures and where the office stands on each. Read-only; counts and durations only.
Management and the ICX admin, the same people as the control tower (VIEW_CONTROL), decided 2026-12-18."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app import kpis
from app.config import get_settings
from app.db import get_session
from app.deps import require
from app.models import User, utcnow
from app.permissions import Capability

router = APIRouter(prefix="/kpis", tags=["kpis"])


@router.get("")
async def acceptance(_: User = Depends(require(Capability.VIEW_CONTROL)), session: AsyncSession = Depends(get_session)) -> dict:
    return await kpis.summary(session, get_settings(), utcnow())
