"""Making a mission or a reminder, shared by the mission routes (POST /missions, POST /reminders) and the chat's confirm step
(POST /chat/actions/{id}/confirm), so a mission from the chat passes exactly the checks of one made on the board (decided 2026-12-18,
plans/chat-actions-design.md). Moved here from app/routers/missions.py without changing a check, a message or an audit event.

The callers commit: the chat's confirm makes the mission and marks its card confirmed in one transaction. A refusal is an HTTPException
with the same code and words the mission routes always answered."""

import datetime as dt
import uuid

from fastapi import HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import audit
from app.models import Finding, Mission, MissionEvent, Reminder, User, utcnow
from app.permissions import Capability, Role, capabilities_for


def clean(value):
    """An empty box is no value."""
    return (value.strip() or None) if isinstance(value, str) else value


async def get_mission(session: AsyncSession, mission_id: int, *, lock: bool = False) -> Mission:
    m = await session.get(Mission, mission_id, with_for_update=lock or None)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mission not found")
    return m


async def check_owner(session: AsyncSession, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    u = await session.get(User, owner_id)
    if u is None or not u.is_active or Capability.WORK_MISSIONS not in capabilities_for(Role(u.role)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This person cannot own a mission")


async def create_mission(session: AsyncSession, *, actor: User, title: str, detail: str | None, department: str, owner_id: uuid.UUID | None,
                         due_at: dt.datetime | None, reference: str | None, evidence_needed: str | None, source: str,
                         finding_id: uuid.UUID | None = None, request: Request | None = None) -> Mission:
    """Checks, adds the mission, its "created" event and the audit event, and flushes (so the id is known). The caller commits."""
    await check_owner(session, owner_id)
    reference = clean(reference)
    if (source == "finding") != (finding_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A mission from a finding names the finding, and only then")
    if finding_id is not None:
        f = await session.get(Finding, finding_id)
        if f is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
        reference = f.reference
    now = utcnow()
    m = Mission(title=title, department=department, detail=clean(detail), owner_id=owner_id, due_at=due_at, status="inbox",
                reference=reference, evidence_needed=clean(evidence_needed), source=source, finding_id=finding_id,
                created_by=actor.id, created_at=now, updated_at=now)
    session.add(m)
    await session.flush()
    session.add(MissionEvent(mission_id=m.id, user_id=actor.id, at=now, kind="created", to_status="inbox"))
    audit(session, "mission_created", user=actor, request=request, detail={"mission": m.id, "department": m.department, "source": m.source})
    return m


async def create_reminder(session: AsyncSession, *, user: User, text: str, due_at: dt.datetime, mission_id: int | None = None) -> Reminder:
    """The person's own reminder, optionally on a mission that must exist. Flushes (so the id is known); the caller commits."""
    if mission_id is not None:
        await get_mission(session, mission_id)
    r = Reminder(user_id=user.id, mission_id=mission_id, text=text, due_at=due_at)
    session.add(r)
    await session.flush()
    return r
