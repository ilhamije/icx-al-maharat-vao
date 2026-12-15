"""GET /permissions: who may see and do what (the design handoff's S21, SOW §09). It reads app.permissions, the same table every request is
checked against, so the page cannot drift from what the office enforces. Read-only: a role changes in code, with a release, never from a
screen. Besides the table, only the number of active people in each role: no names, no addresses."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require
from app.models import User
from app.permissions import ROLE_CAPABILITIES, Capability, Role

router = APIRouter(prefix="/permissions", tags=["permissions"])


class RoleOut(BaseModel):
    role: str
    people: int  # active accounts in this role
    capabilities: list[str]  # in the order they are declared


class PermissionsOut(BaseModel):
    roles: list[RoleOut]
    capabilities: list[str]  # every capability, in the order they are declared


@router.get("", response_model=PermissionsOut)
async def permissions(_: User = Depends(require(Capability.VIEW_PERMISSIONS)), session: AsyncSession = Depends(get_session)) -> PermissionsOut:
    rows = (await session.execute(select(User.role, func.count()).where(User.is_active.is_(True)).group_by(User.role))).all()
    people = {role: count for role, count in rows}
    return PermissionsOut(
        roles=[
            RoleOut(role=r.value, people=people.get(r.value, 0), capabilities=[c.value for c in Capability if c in ROLE_CAPABILITIES[r]])
            for r in Role
        ],
        capabilities=[c.value for c in Capability],
    )
