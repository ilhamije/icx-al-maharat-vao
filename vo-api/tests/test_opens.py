"""Daily opens (POST /opens): who opened the app on which local day, for the adoption measure of SOW section 20. Nothing here reaches the
network or a paid model."""

import datetime as dt

from sqlalchemy import select

from app import opens
from app.models import DailyOpen
from app.permissions import Role
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC


async def signed_in(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return u, bearer(await login(u.email, PASSWORD))


async def test_every_signed_in_role_can_report_an_open_and_a_stranger_cannot(client, make_user, login):
    assert (await client.post("/opens")).status_code == 401
    for role in Role:
        _, h = await signed_in(make_user, login, role)
        assert (await client.post("/opens", headers=h)).status_code == 204


async def test_a_second_report_the_same_day_keeps_one_row_and_moves_last_at(client, make_user, login, sessionmaker):
    _, h = await signed_in(make_user, login)
    await client.post("/opens", headers=h)
    async with sessionmaker() as s:
        first = (await s.execute(select(DailyOpen))).scalar_one()
    await client.post("/opens", headers=h)
    async with sessionmaker() as s:
        rows = (await s.execute(select(DailyOpen))).scalars().all()
    assert len(rows) == 1 and rows[0].first_at == first.first_at and rows[0].last_at >= first.last_at


async def test_the_day_is_the_local_day_in_riyadh(sessionmaker, make_user):
    u = await make_user(Role.MANAGEMENT)
    late_utc = dt.datetime(2026, 12, 17, 22, 30, tzinfo=UTC)  # 01:30 on 18 Dec in Riyadh
    async with sessionmaker() as s:
        await opens.record(s, u.id, late_utc, "Asia/Riyadh")
        await opens.record(s, u.id, late_utc + dt.timedelta(minutes=30), "Asia/Riyadh")
    async with sessionmaker() as s:
        rows = (await s.execute(select(DailyOpen))).scalars().all()
    assert [r.day for r in rows] == [dt.date(2026, 12, 18)]
