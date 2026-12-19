import pytest

from app.models import User
from app.permissions import ROLE_CAPABILITIES, Capability, Role
from tests.conftest import PASSWORD, bearer

C = Capability


@pytest.mark.parametrize(
    "role,cap,allowed",
    [
        # straight from the table in plan v2.1
        (Role.MANAGEMENT, C.VIEW_DASHBOARDS, True),
        (Role.MANAGEMENT, C.VIEW_FINDINGS, True),
        (Role.MANAGEMENT, C.DECIDE_FINDINGS, False),
        (Role.MANAGEMENT, C.DRAFT_ENTRIES, True),
        (Role.MANAGEMENT, C.APPROVE_PROPOSALS, False),
        (Role.MANAGEMENT, C.CHANGE_RULES, False),
        (Role.MANAGEMENT, C.VIEW_RULES, False),
        (Role.MANAGEMENT, C.READ_AUDIT_LOG, False),
        (Role.MANAGEMENT, C.READ_AUDIT_EMAILS, False),
        (Role.MANAGEMENT, C.READ_AUDIT_SUMMARY, True),
        (Role.MANAGEMENT, C.MANAGE_USERS, False),
        (Role.REVIEWER, C.DECIDE_FINDINGS, True),
        (Role.REVIEWER, C.APPROVE_PROPOSALS, True),
        (Role.REVIEWER, C.CHANGE_RULES, False),
        (Role.REVIEWER, C.VIEW_RULES, True),
        (Role.REVIEWER, C.DRAFT_ENTRIES, True),
        (Role.REVIEWER, C.READ_AUDIT_LOG, True),
        (Role.REVIEWER, C.READ_AUDIT_EMAILS, False),  # others' addresses are masked for the reviewer (2026-12-05)
        (Role.REVIEWER, C.MANAGE_USERS, False),
        (Role.AUDITOR, C.VIEW_DASHBOARDS, True),
        (Role.AUDITOR, C.VIEW_FINDINGS, True),
        (Role.AUDITOR, C.READ_AUDIT_LOG, True),
        (Role.AUDITOR, C.READ_AUDIT_EMAILS, True),
        (Role.AUDITOR, C.DECIDE_FINDINGS, False),
        (Role.AUDITOR, C.DRAFT_ENTRIES, False),
        (Role.AUDITOR, C.APPROVE_PROPOSALS, False),
        (Role.AUDITOR, C.CHANGE_RULES, False),
        (Role.AUDITOR, C.VIEW_RULES, True),
        (Role.AUDITOR, C.MANAGE_USERS, False),
        (Role.ICX_ADMIN, C.MANAGE_USERS, True),
        (Role.ICX_ADMIN, C.CHANGE_RULES, True),
        (Role.ICX_ADMIN, C.VIEW_RULES, True),
        (Role.ICX_ADMIN, C.READ_AUDIT_LOG, True),
        (Role.ICX_ADMIN, C.READ_AUDIT_EMAILS, True),
        (Role.ICX_ADMIN, C.VIEW_AUTOMATION, True),  # the Automation menu group is for operators only (2026-12-06)
        (Role.REVIEWER, C.VIEW_AUTOMATION, False),
        (Role.MANAGEMENT, C.VIEW_AUTOMATION, False),
        (Role.AUDITOR, C.VIEW_AUTOMATION, False),
        (Role.ICX_ADMIN, C.VIEW_DASHBOARDS, True),  # decided 2026-12-06: Dashboard and Ask the Accountant (plan: "limited", support-access grant not built)
        (Role.ICX_ADMIN, C.VIEW_FINDINGS, False),
        (Role.ICX_ADMIN, C.APPROVE_PROPOSALS, False),
        (Role.MANAGEMENT, C.VIEW_CONTROL, True),  # the control tower (SOW S15), decided 2026-12-14
        (Role.ICX_ADMIN, C.VIEW_CONTROL, True),
        (Role.REVIEWER, C.VIEW_CONTROL, False),
        (Role.AUDITOR, C.VIEW_CONTROL, False),
        (Role.MANAGEMENT, C.PAUSE_OFFICE, True),  # the one switch (SOW S15: "anything can be paused from one switch")
        (Role.ICX_ADMIN, C.PAUSE_OFFICE, True),
        (Role.REVIEWER, C.PAUSE_OFFICE, False),
        (Role.AUDITOR, C.PAUSE_OFFICE, False),
        (Role.MANAGEMENT, C.VIEW_PERMISSIONS, True),  # the permissions page (design handoff S21), decided 2026-12-14
        (Role.AUDITOR, C.VIEW_PERMISSIONS, True),
        (Role.ICX_ADMIN, C.VIEW_PERMISSIONS, True),
        (Role.REVIEWER, C.VIEW_PERMISSIONS, False),
        (Role.MANAGEMENT, C.WORK_MISSIONS, True),  # the mission board (SOW S05), decided 2026-12-16
        (Role.REVIEWER, C.WORK_MISSIONS, True),
        (Role.AUDITOR, C.VIEW_MISSIONS, True),
        (Role.AUDITOR, C.WORK_MISSIONS, False),
        (Role.ICX_ADMIN, C.VIEW_MISSIONS, True),
        (Role.ICX_ADMIN, C.WORK_MISSIONS, True),
        (Role.MANAGEMENT, C.SWITCH_MESSENGER, False),  # the messenger's off switch is the ICX admin's alone (2026-12-17)
        (Role.ICX_ADMIN, C.SWITCH_MESSENGER, True),
        (Role.MANAGEMENT, C.MANAGE_ROUTINES, True),  # routines (plans/routines-design.md, 2026-12-18): drafted by management or the ICX admin,
        (Role.ICX_ADMIN, C.MANAGE_ROUTINES, True),
        (Role.REVIEWER, C.MANAGE_ROUTINES, False),
        (Role.AUDITOR, C.MANAGE_ROUTINES, False),
        (Role.STAFF, C.MANAGE_ROUTINES, False),
        (Role.MANAGEMENT, C.APPROVE_ROUTINES, True),  # ... approved, resumed, switched to act and run now by management only
        (Role.ICX_ADMIN, C.APPROVE_ROUTINES, False),
        (Role.REVIEWER, C.APPROVE_ROUTINES, False),
        (Role.AUDITOR, C.APPROVE_ROUTINES, False),
        (Role.STAFF, C.APPROVE_ROUTINES, False),
    ],
)
def test_role_matrix(role, cap, allowed):
    assert (cap in ROLE_CAPABILITIES[role]) is allowed


def test_every_role_is_mapped():
    assert set(ROLE_CAPABILITIES) == set(Role)


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR])
async def test_non_admin_cannot_use_admin_endpoints(client, make_user, login, role):
    await make_user(role)
    r = await login(f"{role.value}@example.com")
    assert (await client.get("/admin/users", headers=bearer(r))).status_code == 403
    body = {
        "email": "x@example.com",
        "full_name": "X",
        "password": PASSWORD,
        "role": "icx_admin",
    }
    assert (await client.post("/admin/users", headers=bearer(r), json=body)).status_code == 403


async def test_admin_endpoints_need_a_token(client):
    assert (await client.get("/admin/users")).status_code == 401


async def test_admin_creates_user_who_can_login(client, make_user, login):
    await make_user(Role.ICX_ADMIN)
    a = await login("icx_admin@example.com")
    body = {
        "email": "New.Person@Example.com",
        "full_name": "New Person",
        "password": "twelve chars plus",
        "role": "management",
        "language": "en",
    }
    r = await client.post("/admin/users", headers=bearer(a), json=body)
    assert r.status_code == 201
    assert r.json()["email"] == "new.person@example.com"
    assert "password" not in r.text

    dup = await client.post("/admin/users", headers=bearer(a), json=body)
    assert dup.status_code == 409

    n = await login("new.person@example.com", "twelve chars plus")
    assert n.status_code == 200
    me = await client.get("/me", headers=bearer(n))
    assert me.json()["role"] == "management" and me.json()["language"] == "en"


async def test_short_password_and_bad_role_rejected(client, make_user, login):
    await make_user(Role.ICX_ADMIN)
    a = await login("icx_admin@example.com")
    base = {"email": "y@example.com", "full_name": "Y", "password": "short", "role": "auditor"}
    assert (await client.post("/admin/users", headers=bearer(a), json=base)).status_code == 422
    bad = {**base, "password": "long enough password", "role": "superuser"}
    assert (await client.post("/admin/users", headers=bearer(a), json=bad)).status_code == 422


async def test_role_change_applies_immediately_to_existing_token(client, make_user, login):
    await make_user(Role.ICX_ADMIN)
    target = await make_user(Role.ICX_ADMIN, email="second@example.com")
    t = await login("second@example.com")
    assert (await client.get("/admin/users", headers=bearer(t))).status_code == 200

    a = await login("icx_admin@example.com")
    r = await client.patch(
        f"/admin/users/{target.id}", headers=bearer(a), json={"role": "auditor"}
    )
    assert r.status_code == 200
    # same access token as before, but the database role now decides
    assert (await client.get("/admin/users", headers=bearer(t))).status_code == 403


async def test_deactivated_user_loses_access_at_once(client, make_user, login):
    await make_user(Role.ICX_ADMIN)
    target = await make_user(Role.AUDITOR)
    t = await login("auditor@example.com")
    saved = client.cookies.get("vo_refresh")
    a = await login("icx_admin@example.com")

    r = await client.patch(
        f"/admin/users/{target.id}", headers=bearer(a), json={"is_active": False}
    )
    assert r.status_code == 200
    assert (await client.get("/me", headers=bearer(t))).status_code == 401
    client.cookies.clear()
    client.cookies.set("vo_refresh", saved, path="/auth")
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_admin_cannot_lock_themselves_out(client, make_user, login):
    admin = await make_user(Role.ICX_ADMIN)
    a = await login("icx_admin@example.com")
    r1 = await client.patch(
        f"/admin/users/{admin.id}", headers=bearer(a), json={"is_active": False}
    )
    r2 = await client.patch(f"/admin/users/{admin.id}", headers=bearer(a), json={"role": "auditor"})
    assert r1.status_code == r2.status_code == 400


async def test_admin_password_reset_clears_lock_and_sessions(
    client, make_user, login, sessionmaker
):
    await make_user(Role.ICX_ADMIN)
    target = await make_user(Role.AUDITOR)
    for _ in range(5):
        await login("auditor@example.com", "nope nope nope")
    a = await login("icx_admin@example.com")
    r = await client.patch(
        f"/admin/users/{target.id}", headers=bearer(a), json={"new_password": "reset by admin ok"}
    )
    assert r.status_code == 200
    assert (await login("auditor@example.com", "reset by admin ok")).status_code == 200
    async with sessionmaker() as s:
        assert (await s.get(User, target.id)).failed_logins == 0


async def test_update_unknown_user_404(client, make_user, login):
    await make_user(Role.ICX_ADMIN)
    a = await login("icx_admin@example.com")
    r = await client.patch(
        "/admin/users/00000000-0000-0000-0000-000000000000",
        headers=bearer(a),
        json={"full_name": "Z"},
    )
    assert r.status_code == 404


def test_every_admin_level_role_can_open_the_dashboard_and_the_chat():
    # Ask the Accountant is gated by VIEW_DASHBOARDS (app/routers/chat.py), and so is the floating chat button. Decided 2026-12-07 (Ilham): every
    # admin-level role gets the chat. A role that manages users, changes rules or sees the Automation menu is admin-level: when a client admin or
    # superadmin is added to ROLE_CAPABILITIES, this test fails until that role also has VIEW_DASHBOARDS.
    admin_marks = {C.MANAGE_USERS, C.CHANGE_RULES, C.VIEW_AUTOMATION}
    admin_roles = [role for role, caps in ROLE_CAPABILITIES.items() if admin_marks & caps]
    assert Role.ICX_ADMIN in admin_roles  # the check is looking at something
    for role in admin_roles:
        assert C.VIEW_DASHBOARDS in ROLE_CAPABILITIES[role], f"{role} is admin-level but cannot open the Dashboard and the chat"


async def test_a_second_account_with_the_same_handle_is_refused(client, make_user, login):
    # the part before the @ signs in (app/logins.py), so it must be unique; a deactivated account keeps its handle
    await make_user(Role.ICX_ADMIN)
    await make_user(Role.AUDITOR, email="naeem@old.com", is_active=False)
    a = await login("icx_admin@example.com")
    body = {"full_name": "Naeem", "password": "twelve chars plus", "role": "management", "language": "ar"}
    r = await client.post("/admin/users", headers=bearer(a), json={**body, "email": "Naeem@al-muharat.com"})
    assert r.status_code == 409 and "'naeem'" in r.json()["detail"] and "before the @" in r.json()["detail"]
    r = await client.post("/admin/users", headers=bearer(a), json={**body, "email": "naeem.s@al-muharat.com"})
    assert r.status_code == 201
    assert (await login("naeem.s", "twelve chars plus")).status_code == 200
    r = await client.post("/admin/users", headers=bearer(a), json={**body, "email": "naeem.s@al-muharat.com"})
    assert r.status_code == 409  # the same email: the old answer
