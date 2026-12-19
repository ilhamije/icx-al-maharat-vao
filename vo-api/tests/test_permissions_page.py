"""GET /permissions (the design handoff's S21): the table the office enforces, read-only, with the number of active people per role."""

import pytest

from app.permissions import ROLE_CAPABILITIES, Capability, Role
from tests.conftest import PASSWORD, bearer


async def signed_in(make_user, login, role: Role) -> dict[str, str]:
    u = await make_user(role)
    return bearer(await login(u.email, PASSWORD))


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.AUDITOR, Role.ICX_ADMIN])
async def test_the_roles_that_may_see_the_table_get_it(client, make_user, login, role):
    r = await client.get("/permissions", headers=await signed_in(make_user, login, role))
    assert r.status_code == 200


async def test_the_reviewer_may_not(client, make_user, login):
    r = await client.get("/permissions", headers=await signed_in(make_user, login, Role.REVIEWER))
    assert r.status_code == 403


async def test_signed_out_gets_nothing(client):
    assert (await client.get("/permissions")).status_code == 401


async def test_the_table_is_the_one_every_request_is_checked_against(client, make_user, login):
    body = (await client.get("/permissions", headers=await signed_in(make_user, login, Role.MANAGEMENT))).json()
    assert [r["role"] for r in body["roles"]] == [r.value for r in Role]
    for row in body["roles"]:
        assert set(row["capabilities"]) == {c.value for c in ROLE_CAPABILITIES[Role(row["role"])]}
    assert body["capabilities"] == [c.value for c in Capability]
    # each role's list keeps the declared order, so the page draws rows in one order for every column
    for row in body["roles"]:
        assert row["capabilities"] == [c for c in body["capabilities"] if c in row["capabilities"]]


async def test_people_counts_only_active_accounts_and_no_names(client, make_user, login):
    headers = await signed_in(make_user, login, Role.AUDITOR)
    await make_user(Role.REVIEWER, "r1@example.com")
    await make_user(Role.REVIEWER, "r2@example.com")
    await make_user(Role.REVIEWER, "gone@example.com", is_active=False)
    r = await client.get("/permissions", headers=headers)
    people = {row["role"]: row["people"] for row in r.json()["roles"]}
    assert people == {"owner": 0, "management": 0, "reviewer": 2, "auditor": 1, "icx_admin": 0, "staff": 0}
    assert "@" not in r.text and "Test " not in r.text
