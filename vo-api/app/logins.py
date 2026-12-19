"""Signing in with the full email or with the part before the @, the handle (Ilham, 2026-12-19: "ilhamije" is enough for
ilhamije@gmail.com, and the full email still works).

A handle is a sign-in name only if one account has it, so a new account whose handle another account already has is refused
(create_user and `cli create-user`, both through handle_owner). Accounts made before that rule may share a handle: the handle then
signs in the active one, and if several are active, nobody (they use their full email). Emails are stored lower-case."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


def handle_of(email: str) -> str:
    return email.rsplit("@", 1)[0].strip().lower()


def _has_handle(handle: str):
    """email LIKE '<handle>@%', with the handle's own % and _ taken literally (so "a_" never matches "ab@...")."""
    escaped = handle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return func.lower(User.email).like(f"{escaped}@%", escape="\\")


async def find_for_login(session: AsyncSession, typed: str) -> tuple[User | None, str]:
    """The account a sign-in names, and when there is none, why: "unknown" or "ambiguous" (for the audit log only; the person sees the
    same answer as for a wrong password)."""
    typed = typed.strip().lower()
    if "@" in typed:
        user = (await session.execute(select(User).where(User.email == typed))).scalar_one_or_none()
        return user, "" if user else "unknown"
    if not typed:
        return None, "unknown"
    rows = list((await session.execute(select(User).where(_has_handle(typed)))).scalars())
    if len(rows) > 1:
        rows = [u for u in rows if u.is_active]
    if len(rows) == 1:
        return rows[0], ""
    return None, "ambiguous" if rows else "unknown"


async def handle_owner(session: AsyncSession, email: str) -> User | None:
    """Another account that already signs in with this email's handle, active or not (a deactivated account can come back).
    None when the only match is the same email: the unique email index answers that case."""
    email = email.strip().lower()
    rows = (await session.execute(select(User).where(_has_handle(handle_of(email))))).scalars()
    return next((u for u in rows if u.email != email), None)
