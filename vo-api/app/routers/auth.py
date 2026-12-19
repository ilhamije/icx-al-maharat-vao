import uuid
from datetime import timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.deps import audit, get_current_user
from app.logins import find_for_login
from app.models import RefreshToken, User, as_utc, utcnow
from app.permissions import Role, capabilities_for
from app.schemas import LoginIn, MeOut, MeUpdateIn, PasswordChangeIn, TokenOut
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_problem,
    verify_password,
)

router = APIRouter(tags=["auth"])

REFRESH_COOKIE = "vo_refresh"
REFRESH_COOKIE_PATH = "/auth"


def _bad_login() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email, username or password")


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
    )


async def _issue(user: User, response: Response, session: AsyncSession) -> TokenOut:
    refresh, jti, expires = create_refresh_token(user.id)
    session.add(RefreshToken(jti=jti, user_id=user.id, expires_at=expires))
    _set_refresh_cookie(response, refresh)
    return TokenOut(
        access_token=create_access_token(user.id, user.role),
        expires_in=get_settings().access_token_minutes * 60,
    )


async def _revoke_all(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id)
        .values(revoked_at=func.coalesce(RefreshToken.revoked_at, utcnow()), rotated_at=None)
    )


def me_out(user: User) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=Role(user.role),
        language=user.language,
        theme=user.theme,
        capabilities=sorted(c.value for c in capabilities_for(Role(user.role))),
    )


@router.post("/auth/login", response_model=TokenOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenOut:
    s = get_settings()
    typed = body.email.strip().lower()  # a full email or a handle (app/logins.py)
    user, why = await find_for_login(session, typed)

    password_ok = verify_password(body.password, user.password_hash if user else None)

    if user is None:
        audit(session, "login_failed", email=typed, request=request, detail={"why": why})
        await session.commit()
        raise _bad_login()

    locked_until = as_utc(user.locked_until)
    if locked_until and locked_until > utcnow():
        # Same answer as a wrong password, and the attempt does not extend the lock.
        audit(session, "login_blocked", user=user, request=request)
        await session.commit()
        raise _bad_login()

    if not password_ok or not user.is_active:
        if not password_ok:
            user.failed_logins += 1
            if user.failed_logins >= s.max_failed_logins:
                user.locked_until = utcnow() + timedelta(minutes=s.lockout_minutes)
                user.failed_logins = 0
        audit(
            session,
            "login_failed",
            user=user,
            request=request,
            detail={"why": "password" if not password_ok else "inactive"},
        )
        await session.commit()
        raise _bad_login()

    user.failed_logins = 0
    user.locked_until = None
    token = await _issue(user, response, session)
    audit(session, "login", user=user, request=request)
    await session.commit()
    return token


@router.post("/auth/refresh", response_model=TokenOut)
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenOut:
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = decode_token(raw, "refresh")
        user_id = uuid.UUID(payload["sub"])
        jti = payload["jti"]
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated") from None

    row = await session.get(RefreshToken, jti)
    user = await session.get(User, user_id)
    if row is None or user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")

    rotated_at = as_utc(row.rotated_at)
    if (
        row.revoked_at is not None
        and rotated_at is not None
        and utcnow() - rotated_at <= timedelta(seconds=get_settings().refresh_grace_seconds)
    ):
        # Two tabs refreshed together: the browser already holds the newer cookie from the
        # first call, so this one only needs an access token.
        return TokenOut(
            access_token=create_access_token(user.id, user.role),
            expires_in=get_settings().access_token_minutes * 60,
        )

    if row.revoked_at is not None:
        # A used token came back: assume it was stolen and end every session of this user.
        await _revoke_all(session, user.id)
        audit(session, "refresh_reuse_detected", user=user, request=request)
        await session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")

    row.revoked_at = row.rotated_at = utcnow()
    token = await _issue(user, response, session)
    await session.commit()
    return token


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> Response:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        try:
            payload = decode_token(raw, "refresh")
            row = await session.get(RefreshToken, payload["jti"])
            if row is not None and row.revoked_at is None:
                row.revoked_at = utcnow()
                await session.commit()
        except (jwt.PyJWTError, KeyError):
            pass
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=MeOut)
async def me(user: User = Depends(get_current_user)) -> MeOut:
    return me_out(user)


@router.patch("/me", response_model=MeOut)
async def update_me(
    body: MeUpdateIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    if body.language is not None:
        user.language = body.language
    if body.theme is not None:
        user.theme = body.theme
    await session.commit()
    return me_out(user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChangeIn,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is wrong")
    problem = password_problem(body.new_password)
    if problem:
        raise HTTPException(422, problem)
    user.password_hash = hash_password(body.new_password)
    await _revoke_all(session, user.id)
    audit(session, "password_changed", user=user, request=request)
    await session.commit()
