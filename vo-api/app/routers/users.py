import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import audit, require
from app.logins import handle_of, handle_owner
from app.models import User
from app.permissions import Capability, Role
from app.routers.auth import _revoke_all
from app.schemas import UserCreateIn, UserOut, UserUpdateIn
from app.security import hash_password, password_problem

router = APIRouter(prefix="/admin/users", tags=["admin"])


def _out(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=Role(u.role),
        language=u.language,
        is_active=u.is_active,
    )


@router.get("", response_model=list[UserOut])
async def list_users(
    _: User = Depends(require(Capability.MANAGE_USERS)),
    session: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    rows = (await session.execute(select(User).order_by(User.email))).scalars().all()
    return [_out(u) for u in rows]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreateIn,
    request: Request,
    admin: User = Depends(require(Capability.MANAGE_USERS)),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(422, problem)
    owner = await handle_owner(session, body.email)
    if owner is not None:  # the handle is a sign-in name, so it must be unique (app/logins.py)
        raise HTTPException(status.HTTP_409_CONFLICT, f"Another account already signs in as {handle_of(body.email)!r} (the part before the @)")
    user = User(
        email=body.email.lower(),
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role.value,
        language=body.language,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already exists") from None
    audit(
        session,
        "user_created",
        user=admin,
        request=request,
        detail={"target": str(user.id), "email": user.email, "role": user.role},
    )
    await session.commit()
    return _out(user)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdateIn,
    request: Request,
    admin: User = Depends(require(Capability.MANAGE_USERS)),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    if user.id == admin.id and (
        body.is_active is False or (body.role is not None and body.role != Role(admin.role))
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "You cannot deactivate yourself or change your own role"
        )

    changes: dict = {}
    if body.full_name is not None:
        user.full_name = body.full_name
        changes["full_name"] = True
    if body.language is not None:
        user.language = body.language
        changes["language"] = body.language
    if body.role is not None and body.role.value != user.role:
        changes["role"] = {"from": user.role, "to": body.role.value}
        user.role = body.role.value
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        changes["is_active"] = body.is_active
        if not body.is_active:
            await _revoke_all(session, user.id)
    if body.new_password is not None:
        problem = password_problem(body.new_password)
        if problem:
            raise HTTPException(422, problem)
        user.password_hash = hash_password(body.new_password)
        user.failed_logins = 0
        user.locked_until = None
        await _revoke_all(session, user.id)
        changes["password_reset"] = True

    audit(
        session,
        "user_updated",
        user=admin,
        request=request,
        detail={"target": str(user.id), "changes": changes},
    )
    await session.commit()
    return _out(user)
