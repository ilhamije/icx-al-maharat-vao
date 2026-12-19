"""The owner role (2026-12-19, Ilham: "all 4 accounts are admin + management"): everything management and the ICX admin may do, in one account.
The route-by-role test (tests/test_route_roles.py) already runs every route as the owner; these tests cover the rules that name a role."""

import pytest

from app.alerts.logic import AUDIENCE
from app.permissions import ROLE_CAPABILITIES, Capability, Role, capabilities_for, is_management
from tests.conftest import PASSWORD, bearer


def test_the_owner_may_do_what_management_and_the_icx_admin_may_do_and_nothing_more():
    assert capabilities_for(Role.OWNER) == ROLE_CAPABILITIES[Role.MANAGEMENT] | ROLE_CAPABILITIES[Role.ICX_ADMIN]
    assert Capability.APPROVE_ROUTINES in capabilities_for(Role.OWNER) and Capability.MANAGE_USERS in capabilities_for(Role.OWNER)
    # the reviewer's own decisions stay the reviewer's
    assert Capability.DECIDE_FINDINGS not in capabilities_for(Role.OWNER) and Capability.APPROVE_PROPOSALS not in capabilities_for(Role.OWNER)


def test_the_owner_counts_as_management_where_a_rule_names_the_role():
    assert is_management(Role.OWNER) and is_management("management")
    assert not any(is_management(r) for r in (Role.ICX_ADMIN, Role.REVIEWER, Role.AUDITOR, Role.STAFF))


def test_the_owner_gets_the_alerts_of_both_roles():
    for kind, roles in AUDIENCE.items():
        if Role.MANAGEMENT in roles or Role.ICX_ADMIN in roles:
            assert Role.OWNER in roles, kind


@pytest.fixture
async def owner(make_user, login):
    u = await make_user(Role.OWNER, "naeem@example.com")
    return u, bearer(await login(u.email, PASSWORD))


async def test_the_owner_makes_channels_and_manages_people(client, owner):
    _, h = owner
    r = await client.post("/messenger/conversations", headers=h, json={"kind": "channel", "name": "Everyone", "member_ids": []})
    assert r.status_code == 201, r.text
    assert (await client.get("/messenger/conversations", headers=h)).json()["may_create_channel"] is True
    assert (await client.get("/admin/users", headers=h)).status_code == 200
    r = await client.post("/admin/users", headers=h, json={"email": "nimir@example.com", "full_name": "Nimir", "password": "a-long-enough-pass-1234",
                                                     "role": "owner", "language": "ar"})
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "owner"


async def test_the_owner_cannot_take_away_their_own_role(client, owner):
    u, h = owner
    r = await client.patch(f"/admin/users/{u.id}", headers=h, json={"role": "management"})
    assert r.status_code == 400
