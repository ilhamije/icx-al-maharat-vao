"""Making a mission or a reminder, shared by the mission routes (POST /missions, POST /reminders) and the chat's confirm step
(POST /chat/actions/{id}/confirm), so a mission from the chat passes exactly the checks of one made on the board (decided 2026-12-18,
plans/chat-actions-design.md). Moved here from app/routers/missions.py without changing a check, a message or an audit event.

The callers commit: the chat's confirm makes the mission and marks its card confirmed in one transaction. A refusal is an HTTPException
with the same code and words the mission routes always answered.

The collections routine (app/routines/collections.py, plans/routines-design.md S5, 2026-12-18) makes its missions here too, with no request:
source "routine", the routine's id and its `routine_key`, created_by = the manager whose approval of the routine still holds."""

import datetime as dt
import uuid

from fastapi import HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import audit
from app.models import ConversationMember, Finding, Message, Mission, MissionEvent, Reminder, User, utcnow
from app.permissions import Capability, Role, capabilities_for


def clean(value):
    """An empty box is no value."""
    return (value.strip() or None) if isinstance(value, str) else value


async def readable_message(session: AsyncSession, actor: User, message_id: int) -> Message:
    """A messenger message the person can read: a member of its conversation, and not deleted. To anybody else it does not exist (404), as in
    the messenger itself, so a mission or a decision cannot be used to learn that a message is there. Shared by missions and decisions."""
    msg = await session.get(Message, message_id)
    member = await session.get(ConversationMember, (msg.conversation_id, actor.id)) if msg is not None else None
    if msg is None or member is None or msg.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return msg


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
                         finding_id: uuid.UUID | None = None, schedule_id: int | None = None, routine_key: str | None = None,
                         message_id: int | None = None, request: Request | None = None) -> Mission:
    """Checks, adds the mission, its "created" event and the audit event, and flushes (so the id is known). The caller commits.
    A mission whose routine_key is already on an open mission fails at that flush with an IntegrityError (the unique index of migration
    0018); the routine runs this inside a savepoint and counts the customer as already followed."""
    await check_owner(session, owner_id)
    reference = clean(reference)
    if (source == "finding") != (finding_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A mission from a finding names the finding, and only then")
    if (source == "routine") != (schedule_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A mission from a routine names the routine, and only then")
    if (source == "message") != (message_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A mission from a message names the message, and only then")
    if message_id is not None:
        await readable_message(session, actor, message_id)
    if finding_id is not None:
        f = await session.get(Finding, finding_id)
        if f is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
        reference = f.reference
    now = utcnow()
    m = Mission(title=title, department=department, detail=clean(detail), owner_id=owner_id, due_at=due_at, status="inbox",
                reference=reference, evidence_needed=clean(evidence_needed), source=source, finding_id=finding_id, schedule_id=schedule_id,
                routine_key=routine_key, message_id=message_id, created_by=actor.id, created_at=now, updated_at=now)
    session.add(m)
    await session.flush()
    session.add(MissionEvent(mission_id=m.id, user_id=actor.id, at=now, kind="created", to_status="inbox"))
    detail = {"mission": m.id, "department": m.department, "source": m.source}
    if schedule_id is not None:
        detail["schedule"] = schedule_id  # ids only, as for every mission event
    if message_id is not None:
        detail["message"] = message_id
    audit(session, "mission_created", user=actor, request=request, detail=detail)
    return m


async def create_reminder(session: AsyncSession, *, user: User, text: str, due_at: dt.datetime, mission_id: int | None = None) -> Reminder:
    """The person's own reminder, optionally on a mission that must exist. Flushes (so the id is known); the caller commits."""
    if mission_id is not None:
        await get_mission(session, mission_id)
    r = Reminder(user_id=user.id, mission_id=mission_id, text=text, due_at=due_at)
    session.add(r)
    await session.flush()
    return r
