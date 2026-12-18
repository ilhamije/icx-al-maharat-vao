"""POST /opens: the app says "this person has me open" (while its tab is visible, at most every 30 minutes). Every signed-in role, staff too.
Nothing is returned and nothing is read back here; the counts are on the Acceptance & KPIs page (app/kpis.py)."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import opens
from app.config import get_settings
from app.db import get_session
from app.deps import get_current_user
from app.models import User, utcnow

router = APIRouter(prefix="/opens", tags=["kpis"])


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
async def opened(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    await opens.record(session, user.id, utcnow(), get_settings().sync_tz)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
