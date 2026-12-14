"""The control tower (SOW S15). GET: approvals waiting, autonomy by action, health, spend against the caps. POST /pause: the one switch.
Counts, states and money only; the waiting items name their finding only for a person who may see findings."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import control, spend
from app.config import get_settings
from app.db import get_session
from app.deps import audit, require
from app.models import User, utcnow
from app.permissions import Capability, Role, capabilities_for

router = APIRouter(prefix="/control-tower", tags=["control"])


class PauseIn(BaseModel):
    paused: bool


@router.get("")
async def control_tower(user: User = Depends(require(Capability.VIEW_CONTROL)), session: AsyncSession = Depends(get_session)) -> dict:
    s, now = get_settings(), utcnow()
    may_see_findings = Capability.VIEW_FINDINGS in capabilities_for(Role(user.role))
    return {
        "generated_at": now,
        "paused": await control.pause_state(session),
        "approvals": await control.approvals(session, with_items=may_see_findings),
        "autonomy": await control.autonomy(session, s, now),
        "health": await control.health(session, s, now),
        "spend": await spend.summary(session, s, now),
    }


@router.post("/pause")
async def pause(body: PauseIn, request: Request, user: User = Depends(require(Capability.PAUSE_OFFICE)),
                session: AsyncSession = Depends(get_session)) -> dict:
    was = (await control.pause_state(session))["paused"]
    value = await control.set_paused(session, user, body.paused, utcnow())
    if was != body.paused:
        audit(session, "office_paused" if body.paused else "office_resumed", user=user, request=request)
    await session.commit()
    return {"paused": value["paused"], "by": value["by"], "at": value["at"]}
