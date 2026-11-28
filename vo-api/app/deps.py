import uuid

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import AuditEvent, User
from app.permissions import Capability, Role, capabilities_for
from app.security import decode_token

_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    if creds is None:
        raise _unauthorized()
    try:
        payload = decode_token(creds.credentials, "access")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError):
        raise _unauthorized() from None
    user = await session.get(User, user_id)
    # The role is read from the database, not the token, so a role change or a
    # deactivation takes effect at once instead of when the access token expires.
    if user is None or not user.is_active:
        raise _unauthorized()
    return user


def require(capability: Capability):
    async def _check(user: User = Depends(get_current_user)) -> User:
        if capability not in capabilities_for(Role(user.role)):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")
        return user

    return _check


def require_any(*capabilities: Capability):
    """Like require, but one of several capabilities is enough."""

    async def _check(user: User = Depends(get_current_user)) -> User:
        have = capabilities_for(Role(user.role))
        if not any(c in have for c in capabilities):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")
        return user

    return _check


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def audit(
    session: AsyncSession,
    event: str,
    *,
    user: User | None = None,
    email: str | None = None,
    request: Request | None = None,
    detail: dict | None = None,
) -> None:
    session.add(
        AuditEvent(
            event=event,
            user_id=user.id if user else None,
            email=email or (user.email if user else None),
            ip=client_ip(request) if request else None,
            detail=detail,
        )
    )
