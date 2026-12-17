"""The pulse of the day (app/pulse_logic.py, GET /dashboards/today). Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import pulse_logic as logic
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import SyncRun
from app.permissions import ROLE_CAPABILITIES, Capability, Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer

TODAY = dt.date(2026, 12, 14)


def _day(domain):
    """The one day a query asks for (date >= d and date <= d)."""
    dates = [c[2] for c in domain if isinstance(c, list) and c and c[0] == "date"]
    assert len(set(dates)) == 1, dates
    return dates[0]


def books(model, domain, groupby):
    day = _day(domain)
    if model == "account.move":
        assert "out_invoice" in [c for c in domain if isinstance(c, list) and c[0] == "move_type"][0][2]  # sales, not vendor bills
        return [{"amount_untaxed_signed:sum": 1200 if day == "2026-12-14" else 700, "amount_total_signed:sum": 0, "__count": 3 if day == "2026-12-14" else 2}]
    if model == "account.payment":
        return [] if day == "2026-12-14" else [{"amount_company_currency_signed:sum": 450, "__count": 1}]
    raise AssertionError(f"unexpected query {model} {groupby}")


def test_today_and_yesterday():
    f = logic.figures(FakeMirror(answer=books), TODAY)
    assert (f["date"], f["yesterday"]) == (TODAY, dt.date(2026, 12, 13))
    assert f["sales"] == {"value": 1200.0, "count": 3, "yesterday": 700.0, "yesterday_count": 2}
    # nothing collected yet today is a zero, never a missing figure
    assert f["collected"] == {"value": 0.0, "count": 0, "yesterday": 450.0, "yesterday_count": 1}


def test_yesterday_of_the_first_is_the_last_day_of_the_month_before():
    assert logic.figures(FakeMirror(), dt.date(2027, 1, 1))["yesterday"] == dt.date(2026, 12, 31)


# ---- the endpoint --------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)
    app.dependency_overrides.pop(today_local, None)


def use(mirror):
    app.dependency_overrides[get_dashboard_mirror] = lambda: mirror
    app.dependency_overrides[today_local] = lambda: TODAY


async def seed(sessionmaker):
    now = dt.datetime.now(dt.UTC)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=now, finished_at=now))
        await s.commit()


@pytest.mark.parametrize("role", [r for r in Role if Capability.VIEW_DASHBOARDS in ROLE_CAPABILITIES[r]])
async def test_every_role_with_the_dashboard_gets_it(client, make_user, login, sessionmaker, role):
    await seed(sessionmaker)
    use(FakeMirror(answer=books))
    u = await make_user(role)
    r = await client.get("/dashboards/today", headers=bearer(await login(u.email, PASSWORD)))
    assert r.status_code == 200, r.text
    assert r.json()["sales"]["value"] == 1200.0 and r.json()["date"] == "2026-12-14"


async def test_states(client, make_user, login, sessionmaker):
    u = await make_user(Role.MANAGEMENT)
    h = bearer(await login(u.email, PASSWORD))
    assert (await client.get("/dashboards/today", headers=h)).status_code == 503  # mirror not configured
    use(FakeMirror(answer=books))
    assert (await client.get("/dashboards/today", headers=h)).status_code == 409  # no sync run yet
    assert (await client.get("/dashboards/today")).status_code == 401

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    await seed(sessionmaker)
    use(Down())
    r = await client.get("/dashboards/today", headers=h)
    assert r.status_code == 502 and "HTTP 500" not in r.text
