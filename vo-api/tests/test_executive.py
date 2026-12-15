"""The executive dashboard (app/executive_logic.py). Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import executive_logic as logic
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import SyncRun
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer
from tests.test_briefing import BUCKETS

TODAY = dt.date(2026, 12, 14)


def _leaf(domain, field):
    return [c for c in domain if isinstance(c, list) and c and c[0] == field]


def books(model, domain, groupby):
    """One answer per query of the dashboard, told apart by model, grouping, document type and dates."""
    dates = _leaf(domain, "date")
    start = dates[0][2] if dates else None
    if model == "account.move" and _leaf(domain, "amount_residual"):  # receivables aging, by bucket
        due = _leaf(domain, "invoice_date_due")
        if due == [["invoice_date_due", "=", False]]:
            return []
        _, amount, n = BUCKETS[tuple(x for c in due for x in c[1:])]
        return [{"amount_residual_signed:sum": amount, "__count": n}] if n else []
    if model == "account.move":
        bills = "in_invoice" in _leaf(domain, "move_type")[0][2]
        sign = -1 if bills else 1  # vendor bills are negative in Odoo
        if groupby == ("date:month",):
            return [{"date:month": ["2026-11-01", "Nov"], "amount_untaxed_signed:sum": sign * (400 if bills else 900), "amount_total_signed:sum": 0, "__count": 4},
                    {"date:month": ["2026-12-01", "Dec"], "amount_untaxed_signed:sum": sign * (300 if bills else 1000), "amount_total_signed:sum": 0, "__count": 5}]
        if groupby == ("partner_id",):
            return [{"partner_id": [7, "Al Noor"], "amount_untaxed_signed:sum": 600, "amount_total_signed:sum": 690, "__count": 3}]
        this = start >= "2026-12-01"
        v = (300 if this else 250) if bills else (1000 if this else 800)
        return [{"amount_untaxed_signed:sum": sign * v, "amount_total_signed:sum": sign * v * 1.15, "__count": 5 if this else 4}]
    if model == "account.payment":
        if groupby == ("date:month",):
            return [{"date:month": ["2026-12-01", "Dec"], "amount_company_currency_signed:sum": 920, "__count": 6}]
        return [{"amount_company_currency_signed:sum": 920 if start >= "2026-12-01" else 0, "__count": 6 if start >= "2026-12-01" else 0}]
    raise AssertionError(f"unexpected query {model} {groupby}")


def test_the_dashboard_for_the_month():
    f = logic.figures(FakeMirror(answer=books), "this_month", TODAY)
    assert (f["from"], f["to"], f["previous_from"], f["previous_to"]) == (dt.date(2026, 12, 1), TODAY, dt.date(2026, 11, 1), dt.date(2026, 11, 14))
    assert f["sales"] == {"value": 1000.0, "previous": 800.0, "change_pct": 25.0, "count": 5, "previous_count": 4}
    # purchases are shown as positive amounts (vendor bills are negative in Odoo)
    assert f["purchases"] == {"value": 300.0, "previous": 250.0, "change_pct": 20.0, "count": 5, "previous_count": 4}
    # nothing collected in the comparison days: no invented percentage
    assert f["collected"] == {"value": 920.0, "previous": 0.0, "change_pct": None, "count": 6, "previous_count": 0}
    assert f["overdue"] == {"value": 5000.0, "count": 6}  # the buckets past due: 3000 + 1000 + 1000
    months = f["months"]
    assert len(months) == 12 and months[0] == {"month": "2026-01", "sales": 0.0, "purchases": 0.0, "collected": 0.0, "in_period": False}
    assert months[-2:] == [{"month": "2026-11", "sales": 900.0, "purchases": 400.0, "collected": 0.0, "in_period": False},
                           {"month": "2026-12", "sales": 1000.0, "purchases": 300.0, "collected": 920.0, "in_period": True}]
    assert f["top_customers"] == [{"name": "Al Noor", "value": 600.0, "documents": 3}] and f["customers_truncated"] is False
    assert f["not_available"] == ["margin", "regions", "payments_out", "orders"]
    assert len(f["evidence"]) == 11


def test_a_quarter_marks_its_months():
    f = logic.figures(FakeMirror(answer=books), "this_quarter", TODAY)
    assert [m["month"] for m in f["months"] if m["in_period"]] == ["2026-10", "2026-11", "2026-12"]
    assert (f["from"], f["previous_from"]) == (dt.date(2026, 10, 1), dt.date(2026, 7, 1))


def test_only_the_three_periods_of_the_switch():
    with pytest.raises(ValueError):
        logic.figures(FakeMirror(), "last_month", TODAY)


def test_nothing_in_the_books_is_zeros():
    f = logic.figures(FakeMirror(), "this_year", TODAY)
    assert f["sales"]["value"] == 0 and f["sales"]["change_pct"] is None and f["overdue"] == {"value": 0.0, "count": 0}
    assert f["top_customers"] == [] and all(m["sales"] == 0 for m in f["months"])


# ---- the endpoint --------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)
    app.dependency_overrides.pop(today_local, None)


def use(mirror):
    app.dependency_overrides[get_dashboard_mirror] = lambda: mirror
    app.dependency_overrides[today_local] = lambda: TODAY


async def headers(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return bearer(await login(u.email, PASSWORD))


async def seed(sessionmaker):
    now = dt.datetime.now(dt.UTC)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=now, finished_at=now))
        await s.commit()


async def test_the_endpoint(client, make_user, login, sessionmaker):
    await seed(sessionmaker)
    use(FakeMirror(answer=books))
    h = await headers(make_user, login)
    r = await client.get("/dashboards/executive?period=this_month", headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["period"] == "this_month" and b["sales"]["change_pct"] == 25.0 and b["overdue"]["value"] == 5000.0
    assert len(b["months"]) == 12 and b["proof"]["checked_at"] is None and b["data"]["state"] == "unproven"
    assert (await client.get("/dashboards/executive?period=last_decade", headers=h)).status_code == 422


async def test_executive_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/dashboards/executive", headers=h)).status_code == 503  # mirror not configured
    use(FakeMirror(answer=books))
    assert (await client.get("/dashboards/executive", headers=h)).status_code == 409  # no sync run yet
    assert (await client.get("/dashboards/executive")).status_code == 401

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    await seed(sessionmaker)
    use(Down())
    r = await client.get("/dashboards/executive", headers=h)
    assert r.status_code == 502 and "HTTP 500" not in r.text
