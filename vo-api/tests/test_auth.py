from datetime import timedelta

import jwt
from sqlalchemy import select

from app.models import AuditEvent, RefreshToken, User, utcnow
from app.permissions import Role
from tests.conftest import PASSWORD, bearer


async def test_login_me_and_cookie(client, make_user, login):
    await make_user(Role.REVIEWER)
    r = await login("reviewer@example.com")
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/auth" in cookie
    assert "refresh" not in r.json()  # refresh token only travels in the cookie

    me = await client.get("/me", headers=bearer(r))
    assert me.status_code == 200
    body = me.json()
    assert body["role"] == "reviewer" and body["language"] == "ar"
    assert "approve_proposals" in body["capabilities"]


async def test_login_is_case_insensitive_on_email(make_user, login):
    await make_user(Role.AUDITOR)
    assert (await login("AUDITOR@Example.com")).status_code == 200


async def test_wrong_password_and_unknown_email_look_the_same(make_user, login):
    await make_user(Role.AUDITOR)
    a = await login("auditor@example.com", "wrong wrong wrong")
    b = await login("nobody@example.com", "wrong wrong wrong")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


async def test_lockout_after_repeated_failures_blocks_correct_password(make_user, login):
    await make_user(Role.AUDITOR)
    for _ in range(5):
        assert (await login("auditor@example.com", "nope nope nope")).status_code == 401
    assert (await login("auditor@example.com")).status_code == 401  # correct, but locked


async def test_lockout_expires(make_user, login, sessionmaker):
    u = await make_user(Role.AUDITOR)
    async with sessionmaker() as s:
        row = await s.get(User, u.id)
        row.locked_until = utcnow() - timedelta(seconds=1)
        await s.commit()
    assert (await login("auditor@example.com")).status_code == 200


async def test_inactive_user_cannot_login(make_user, login):
    await make_user(Role.AUDITOR, is_active=False)
    assert (await login("auditor@example.com")).status_code == 401


async def test_no_token_and_garbage_token(client):
    assert (await client.get("/me")).status_code == 401
    r = await client.get("/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


async def test_token_signed_with_other_secret_rejected(client, make_user):
    u = await make_user(Role.ICX_ADMIN)
    now = utcnow()
    forged = jwt.encode(
        {"sub": str(u.id), "type": "access", "iat": now, "exp": now + timedelta(minutes=5)},
        "x" * 40,
        algorithm="HS256",
    )
    r = await client.get("/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


async def test_expired_access_token_rejected(client, make_user):
    u = await make_user(Role.ICX_ADMIN)
    past = utcnow() - timedelta(hours=1)
    token = jwt.encode(
        {"sub": str(u.id), "type": "access", "iat": past, "exp": past + timedelta(minutes=1)},
        "test-secret-test-secret-test-secret-0123456789",
        algorithm="HS256",
    )
    r = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


async def test_refresh_token_cannot_be_used_as_access_token(client, make_user, login):
    await make_user(Role.AUDITOR)
    r = await login("auditor@example.com")
    refresh = r.cookies.get("vo_refresh")
    assert refresh
    bad = await client.get("/me", headers={"Authorization": f"Bearer {refresh}"})
    assert bad.status_code == 401


async def test_refresh_rotates_and_reuse_kills_the_session(
    client, make_user, login, sessionmaker
):
    await make_user(Role.AUDITOR)
    r = await login("auditor@example.com")
    old = r.cookies.get("vo_refresh")

    r2 = await client.post("/auth/refresh")
    assert r2.status_code == 200
    new = client.cookies.get("vo_refresh")
    assert new and new != old

    # Time passes beyond the grace window, then an attacker replays the old, used token.
    async with sessionmaker() as sess:
        for row in (await sess.execute(select(RefreshToken))).scalars():
            if row.rotated_at is not None:
                row.rotated_at = utcnow() - timedelta(minutes=5)
        await sess.commit()
    client.cookies.clear()
    client.cookies.set("vo_refresh", old, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401

    # The legitimate newer token is dead too: every session of that user was ended.
    client.cookies.clear()
    client.cookies.set("vo_refresh", new, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_refresh_without_cookie(client):
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_logout_revokes_refresh_token(client, make_user, login, sessionmaker):
    await make_user(Role.AUDITOR)
    await login("auditor@example.com")
    saved = client.cookies.get("vo_refresh")
    assert (await client.post("/auth/logout")).status_code == 204
    client.cookies.set("vo_refresh", saved, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_password_change_ends_other_sessions(client, make_user, login):
    await make_user(Role.AUDITOR)
    r = await login("auditor@example.com")
    saved = client.cookies.get("vo_refresh")

    bad = await client.post(
        "/me/password",
        headers=bearer(r),
        json={"current_password": "wrong wrong wrong", "new_password": "a brand new password"},
    )
    assert bad.status_code == 400
    short = await client.post(
        "/me/password",
        headers=bearer(r),
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert short.status_code == 422
    ok = await client.post(
        "/me/password",
        headers=bearer(r),
        json={"current_password": PASSWORD, "new_password": "a brand new password"},
    )
    assert ok.status_code == 204

    client.cookies.set("vo_refresh", saved, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401
    assert (await login("auditor@example.com", "a brand new password")).status_code == 200


async def test_auth_events_are_audited(make_user, login, sessionmaker):
    await make_user(Role.AUDITOR)
    await login("auditor@example.com", "nope nope nope")
    await login("auditor@example.com")
    async with sessionmaker() as s:
        events = (await s.execute(select(AuditEvent.event))).scalars().all()
        assert "login_failed" in events and "login" in events
        # no password or token ever lands in the log
        details = (await s.execute(select(AuditEvent.detail))).scalars().all()
        assert PASSWORD not in str(details)
        assert (await s.execute(select(RefreshToken))).scalars().all()


async def test_two_tabs_refreshing_together_do_not_log_the_user_out(client, make_user, login):
    await make_user(Role.AUDITOR)
    await login("auditor@example.com")
    first_cookie = client.cookies.get("vo_refresh")

    assert (await client.post("/auth/refresh")).status_code == 200
    newer_cookie = client.cookies.get("vo_refresh")

    # The second tab still sends the cookie it read before the first refresh finished.
    client.cookies.clear()
    client.cookies.set("vo_refresh", first_cookie, path="/auth")
    second = await client.post("/auth/refresh")
    assert second.status_code == 200 and second.json()["access_token"]
    assert "set-cookie" not in second.headers  # no second rotation

    # and the newer token still works: nobody was logged out
    client.cookies.clear()
    client.cookies.set("vo_refresh", newer_cookie, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 200


async def test_grace_window_does_not_apply_after_logout_or_password_change(
    client, make_user, login
):
    await make_user(Role.AUDITOR)
    r = await login("auditor@example.com")
    old = client.cookies.get("vo_refresh")
    await client.post("/auth/refresh")  # rotates `old` just now
    # the user changes their password right after: every earlier token must be dead, grace or not
    r2 = await client.post("/auth/refresh")
    token = r2.json()["access_token"]
    ok = await client.post(
        "/me/password",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": PASSWORD, "new_password": "a brand new password"},
    )
    assert ok.status_code == 204
    client.cookies.clear()
    client.cookies.set("vo_refresh", old, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401
    del r


async def test_user_can_save_language(client, make_user, login):
    await make_user(Role.AUDITOR)
    r = await login("auditor@example.com")
    p = await client.patch("/me", headers=bearer(r), json={"language": "en"})
    assert p.status_code == 200 and p.json()["language"] == "en"
    assert (await client.patch("/me", headers=bearer(r), json={"language": "fr"})).status_code == 422
    assert (await client.get("/me", headers=bearer(r))).json()["language"] == "en"


# ---- signing in with the part before the @ (app/logins.py; Ilham 2026-12-19) --------------------------------------------------------

async def test_the_handle_or_the_full_email_signs_in(client, make_user, login):
    await make_user(Role.MANAGEMENT, email="naeem@al-muharat.com")
    for typed in ("naeem", "Naeem", " naeem ", "naeem@al-muharat.com", "NAEEM@Al-Muharat.com"):
        r = await login(typed)
        assert r.status_code == 200, typed
        assert (await client.get("/me", headers=bearer(r))).json()["email"] == "naeem@al-muharat.com"
    for typed in ("nae", "naeem@", "naeem@gmail.com", "al-muharat.com", "@al-muharat.com", " "):
        assert (await login(typed)).status_code in (401, 422), typed


async def test_a_handle_is_matched_literally(client, make_user, login):
    # LIKE's own wildcards in what is typed must not widen the match
    await make_user(Role.AUDITOR, email="ab_c@x.com")
    await make_user(Role.REVIEWER, email="abxc@x.com")
    for typed in ("ab%", "a_", "ab_", "%", "_", "ab\\_c"):
        assert (await login(typed)).status_code == 401, typed
    r = await login("ab_c")
    assert r.status_code == 200 and (await client.get("/me", headers=bearer(r))).json()["email"] == "ab_c@x.com"
    r = await login("abxc")
    assert r.status_code == 200 and (await client.get("/me", headers=bearer(r))).json()["email"] == "abxc@x.com"


async def test_a_shared_handle_signs_in_the_active_one_or_nobody(client, make_user, login, sessionmaker):
    # accounts made before handles had to be unique (or straight in the database)
    await make_user(Role.AUDITOR, email="mohamed@a.com")
    await make_user(Role.REVIEWER, email="mohamed@b.com", is_active=False)
    r = await login("mohamed")
    assert r.status_code == 200 and (await client.get("/me", headers=bearer(r))).json()["email"] == "mohamed@a.com"

    await make_user(Role.MANAGEMENT, email="mohamed@c.com")  # now two active: the handle names nobody
    wrong = await login("mohamed@a.com", "wrong wrong wrong")
    shared = await login("mohamed")
    assert shared.status_code == wrong.status_code == 401 and shared.json() == wrong.json()
    assert (await login("mohamed@a.com")).status_code == 200 and (await login("mohamed@c.com")).status_code == 200
    async with sessionmaker() as s:
        whys = [e.detail.get("why") for e in (await s.execute(select(AuditEvent).where(AuditEvent.event == "login_failed"))).scalars()]
    assert "ambiguous" in whys


async def test_wrong_passwords_through_the_handle_lock_the_account(make_user, login):
    await make_user(Role.AUDITOR)
    for _ in range(5):  # max_failed_logins
        assert (await login("auditor", "wrong wrong wrong")).status_code == 401
    assert (await login("auditor@example.com")).status_code == 401  # locked, also by the full email


async def test_inactive_account_cannot_sign_in_with_its_handle(make_user, login):
    await make_user(Role.AUDITOR, is_active=False)
    assert (await login("auditor")).status_code == 401
