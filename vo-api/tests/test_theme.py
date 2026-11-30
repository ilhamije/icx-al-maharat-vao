"""The look of the app is saved per user (users.theme) and comes back from /me."""

import pytest
from sqlalchemy import select

from app.models import User
from app.permissions import Role
from tests.conftest import PASSWORD, bearer


async def signed_in(make_user, login, role=Role.MANAGEMENT, email=None):
    u = await make_user(role, email=email)
    return u, bearer(await login(u.email, PASSWORD))


async def test_a_new_account_starts_calm_and_arabic(client, make_user, login):
    _, h = await signed_in(make_user, login)
    me = (await client.get("/me", headers=h)).json()
    assert me["theme"] == "calm" and me["language"] == "ar"


@pytest.mark.parametrize("skin", ["cyber", "pixel", "calm"])
async def test_the_choice_is_saved_on_the_account(client, make_user, login, sessionmaker, skin):
    u, h = await signed_in(make_user, login)
    r = await client.patch("/me", json={"theme": skin}, headers=h)
    assert r.status_code == 200 and r.json()["theme"] == skin
    assert (await client.get("/me", headers=h)).json()["theme"] == skin
    async with sessionmaker() as s:
        assert (await s.execute(select(User.theme).where(User.id == u.id))).scalar_one() == skin


async def test_it_follows_the_person_to_a_new_sign_in(client, make_user, login):
    u, h = await signed_in(make_user, login)
    await client.patch("/me", json={"theme": "pixel"}, headers=h)
    again = bearer(await login(u.email, PASSWORD))  # another device, another session
    assert (await client.get("/me", headers=again)).json()["theme"] == "pixel"


async def test_an_unknown_skin_is_refused_and_nothing_changes(client, make_user, login):
    _, h = await signed_in(make_user, login)
    assert (await client.patch("/me", json={"theme": "neon"}, headers=h)).status_code == 422
    assert (await client.get("/me", headers=h)).json()["theme"] == "calm"


async def test_changing_one_setting_leaves_the_other_alone(client, make_user, login):
    _, h = await signed_in(make_user, login)
    await client.patch("/me", json={"theme": "cyber"}, headers=h)
    r = await client.patch("/me", json={"language": "en"}, headers=h)
    assert r.json()["language"] == "en" and r.json()["theme"] == "cyber"
    r = await client.patch("/me", json={"theme": "pixel"}, headers=h)
    assert r.json()["language"] == "en" and r.json()["theme"] == "pixel"


async def test_each_person_has_their_own_skin(client, make_user, login):
    _, ha = await signed_in(make_user, login, Role.MANAGEMENT, "a@example.com")
    _, hb = await signed_in(make_user, login, Role.REVIEWER, "b@example.com")
    await client.patch("/me", json={"theme": "cyber"}, headers=ha)
    assert (await client.get("/me", headers=hb)).json()["theme"] == "calm"


async def test_the_theme_needs_a_signed_in_user(client):
    assert (await client.patch("/me", json={"theme": "pixel"})).status_code == 401
