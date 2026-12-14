"""GET /spend: what the paid model calls cost this month against the caps (SOW S15, the control tower). Management and ICX admin only
(Capability.VIEW_CONTROL). Money and counts only: no question, no answer."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app import spend
from app.config import get_settings
from app.db import get_session
from app.deps import require
from app.models import User, utcnow
from app.permissions import Capability

router = APIRouter(prefix="/spend", tags=["spend"])


@router.get("")
async def spend_summary(_: User = Depends(require(Capability.VIEW_CONTROL)), session: AsyncSession = Depends(get_session)) -> dict:
    return await spend.summary(session, get_settings(), utcnow())
