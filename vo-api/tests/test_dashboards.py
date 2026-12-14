"""Finance summary (first Live Dashboards slice). Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import dashboards_logic as logic
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import SyncRun
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer

D = dt.date


# ---- periods -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("period,today,want", [
    ("this_month", D(2026, 11, 29), (D(2026, 11, 1), D(2026, 11, 29), D(2026, 10, 1), D(2026, 10, 29))),
    # a half month is compared with the same days of the previous month, never a whole one
    ("this_month", D(2026, 3, 31), (D(2026, 3, 1), D(2026, 3, 31), D(2026, 2, 1), D(2026, 2, 28))),  # February is shorter: clipped
    ("last_month", D(2026, 11, 29), (D(2026, 10, 1), D(2026, 10, 31), D(2026, 9, 1), D(2026, 9, 30))),
    ("last_month", D(2026, 1, 15), (D(2025, 12, 1), D(2025, 12, 31), D(2025, 11, 1), D(2025, 11, 30))),
    ("this_quarter", D(2026, 11, 29), (D(2026, 10, 1), D(2026, 11, 29), D(2026, 7, 1), D(2026, 8, 29))),
    ("this_year", D(2026, 11, 29), (D(2026, 1, 1), D(2026, 11, 29), D(2025, 1, 1), D(2025, 11, 29))),
])
def test_period_ranges(period, today, want):
    assert logic.period_range(period, today) == want


def test_unknown_period_is_refused():
    with pytest.raises(ValueError):
        logic.period_range("last_decade", D(2026, 1, 1))


def test_change_percent_never_invents_a_number():
    assert logic.change_percent(150, 100) == 50.0
    assert logic.change_percent(50, 100) == -50.0
    assert logic.change_percent(100, 0) is None  # nothing to compare with: not "infinite"
    assert logic.change_percent(100, None) is None
    assert logic.change_percent(0, 100) == -100.0


# ---- the cards -----------------------------------------------------------------------------------------------------

class ByDate(FakeMirror):
    """Answers a sales or purchases call by the date it asks for: November rows differ from October rows."""

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby)))
        if model == "account.move":
            start = next(c[2] for c in domain if isinstance(c, list) and c[0] == "date" and c[1] == ">=")
            kind = "in_invoice" if any(isinstance(c, list) and c[0] == "move_type" and "in_invoice" in c[2] for c in domain) else "out_invoice"
            if kind == "out_invoice":
                v = 1000 if start >= "2026-11-01" else 800
                return [{"amount_untaxed_signed:sum": v, "amount_total_signed:sum": v * 1.15, "__count": 3}]
            v = -400 if start >= "2026-11-01" else -500  # vendor bills are negative in Odoo
            return [{"amount_untaxed_signed:sum": v, "amount_total_signed:sum": v * 1.15, "__count": 2}]
        if model == "account.move.line" and groupby == []:
            account = next(c for c in domain if isinstance(c, list) and c[0] == "account_id.account_type")[2]
            if account == "asset_receivable":
                return [{"amount_residual:sum": 1610, "__count": 3}]
            return [{"amount_residual:sum": -632.5, "__count": 3}]
        if model == "account.move.line":  # cash by account
            return []
        if model == "account.payment":  # customer payments received: more in November than in October
            start = next(c[2] for c in domain if isinstance(c, list) and c[0] == "date" and c[1] == ">=")
            return [{"amount_company_currency_signed:sum": 900 if start >= "2026-11-01" else 600, "__count": 4}]
        raise AssertionError((model, domain, groupby))


def cards(period="this_month", today=D(2026, 11, 29), mirror=None):
    return {c["id"]: c for c in logic.overview(mirror or ByDate(), period, today)["cards"]}


def test_cards_carry_values_comparison_and_their_evidence():
    c = cards()
    assert c["sales"]["value"] == 1000 and c["sales"]["previous"] == 800 and c["sales"]["change_pct"] == 25.0
    assert c["purchases"]["value"] == 400 and c["purchases"]["previous"] == 500 and c["purchases"]["change_pct"] == -20.0
    assert c["receivables"]["value"] == 1610 and c["receivables"]["previous"] is None and c["receivables"]["change_pct"] is None
    assert c["payables"]["value"] == 632.5  # shown positive: the amount we owe
    assert len(c["sales"]["evidence"]) == 2 and c["sales"]["evidence"][0]["source"]["model"] == "account.move"
    assert c["collected"]["value"] == 900 and c["collected"]["previous"] == 600 and c["collected"]["change_pct"] == 50.0
    assert c["collected"]["evidence"][0]["source"]["domain"][:3] == [
        ["state", "in", ["in_process", "paid"]], ["payment_type", "=", "inbound"], ["partner_type", "=", "customer"]]
    assert list(c) == ["sales", "purchases", "receivables", "payables", "cash_and_bank", "collected"]


def test_empty_cash_is_zero_with_its_caveat_not_a_claim_of_no_money():
    c = cards()["cash_and_bank"]
    assert c["value"] == 0 and c["caveat"] == "unreconciled_payments_missing"
    assert c["evidence"][0]["rows"] == []  # the empty result stays visible as evidence


def test_no_records_in_the_period_is_zero_and_has_no_percentage():
    class Empty(ByDate):
        def group(self, model, domain, groupby, aggregates, **kw):
            return [] if model == "account.move" else super().group(model, domain, groupby, aggregates, **kw)

    c = cards(mirror=Empty())
    assert c["sales"]["value"] == 0 and c["sales"]["change_pct"] is None


# ---- the endpoint --------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)
    app.dependency_overrides.pop(today_local, None)


@pytest.fixture
async def synced(sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(dt.UTC), finished_at=dt.datetime.now(dt.UTC)))
        await s.commit()


async def headers(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return bearer(await login(u.email, PASSWORD))


def use(mirror):
    app.dependency_overrides[get_dashboard_mirror] = lambda: mirror
    app.dependency_overrides[today_local] = lambda: D(2026, 11, 29)


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR])
async def test_overview_for_the_roles_that_may(client, make_user, login, synced, role):
    use(ByDate())
    r = await client.get("/dashboards/overview?period=this_month", headers=await headers(make_user, login, role))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["date_from"] == "2026-11-01" and b["previous_from"] == "2026-10-01" and b["previous_to"] == "2026-10-29"
    assert [c["id"] for c in b["cards"]][:2] == ["sales", "purchases"] and b["data"]["state"] == "unproven"


async def test_overview_needs_a_signed_in_user_and_is_open_to_the_vendor_role(client, make_user, login, synced):
    use(ByDate())
    # Decided 2026-12-06 (Ilham): the ICX admin has view_dashboards (Dashboard + Ask the Accountant), so it may read the finance overview too.
    assert (await client.get("/dashboards/overview", headers=await headers(make_user, login, Role.ICX_ADMIN))).status_code == 200
    assert (await client.get("/dashboards/overview")).status_code == 401


async def test_overview_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/dashboards/overview", headers=h)).status_code == 503  # mirror not configured
    use(ByDate())
    assert (await client.get("/dashboards/overview", headers=h)).status_code == 409  # no sync run yet
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(dt.UTC), finished_at=dt.datetime.now(dt.UTC)))
        await s.commit()
    assert (await client.get("/dashboards/overview?period=forever", headers=h)).status_code == 422
    assert (await client.get("/dashboards/overview", headers=h)).status_code == 200


async def test_mirror_failure_is_a_clean_502(client, make_user, login, synced):
    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    use(Down())
    r = await client.get("/dashboards/overview", headers=await headers(make_user, login))
    assert r.status_code == 502 and "HTTP 500" not in r.text


# ---- the 12-month bars and the top 5 tables ------------------------------------------------------------------------

def test_month_keys_are_twelve_months_ending_with_the_current_one():
    keys = logic.month_keys(D(2026, 11, 29))
    assert len(keys) == 12 and keys[0] == "2025-12" and keys[-1] == "2026-11"
    assert logic.month_keys(D(2026, 2, 3))[0] == "2025-03"  # crosses the year the other way too


class Breakdowns(FakeMirror):
    """Sales by month with gaps (months without sales are absent, as Odoo returns them), and partners that arrive unsorted."""

    def __init__(self, partners=6):
        super().__init__()
        self.partners = partners

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby), limit))
        if model == "account.payment":  # money collected: only October has payments
            return [{"date:month": ["2026-10-01", "Oct"], "amount_company_currency_signed:sum": 640, "__count": 3}]
        if groupby == ["date:month"]:
            return [{"date:month": ["2026-11-01", "Nov"], "amount_untaxed_signed:sum": 900, "amount_total_signed:sum": 1035, "__count": 4},
                    {"date:month": ["2026-03-01", "Mar"], "amount_untaxed_signed:sum": 300, "amount_total_signed:sum": 345, "__count": 2}]
        if groupby == ["partner_id"]:
            sign = -1 if any(isinstance(c, list) and c[0] == "move_type" and "in_invoice" in c[2] for c in domain) else 1
            rows = [{"partner_id": [i, f"P{i}"], "amount_untaxed_signed:sum": sign * (100 + i * 10), "amount_total_signed:sum": sign * (115 + i * 10), "__count": i + 1}
                    for i in range(self.partners)]
            return rows[: (limit or len(rows))]
        raise AssertionError((model, groupby))


def test_breakdown_keeps_the_current_month_when_eleven_or_more_months_have_sales():
    """Regression (2026-11-29): the current month was dropped by the default row limit when 11 of the 12 months had sales."""
    class Full(Breakdowns):
        def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
            if groupby == ["date:month"]:
                keys = logic.month_keys(D(2026, 11, 29))
                return [{"date:month": [k + "-01", k], "amount_untaxed_signed:sum": 100 + i, "amount_total_signed:sum": 115 + i, "__count": 1}
                        for i, k in enumerate(keys)]
            return super().group(model, domain, groupby, aggregates, limit=limit, order=order)

    b = logic.breakdown(Full(), "this_month", D(2026, 11, 29))
    assert [m["value"] for m in b["months"]] == [100.0 + i for i in range(12)]  # all twelve, the newest (111) last


def test_breakdown_zero_fills_the_months_and_ranks_the_partners():
    b = logic.breakdown(Breakdowns(), "this_month", D(2026, 11, 29))
    assert [m["month"] for m in b["months"]][0] == "2025-12" and len(b["months"]) == 12
    values = {m["month"]: m["value"] for m in b["months"]}
    assert values["2026-11"] == 900 and values["2026-03"] == 300
    assert values["2026-01"] == 0.0  # a month with no sales is a zero bar, not a hole
    assert [r["name"] for r in b["top_customers"]][0] == "P5"  # largest first
    assert len(b["top_customers"]) == 5 and b["customers_truncated"] is True
    assert b["top_suppliers"][0]["value"] > 0  # vendor bills come out positive
    assert len(b["evidence"]) == 4 and b["evidence"][0]["params"]["group_by"] == "month"
    collected = {m["month"]: m["value"] for m in b["collected_months"]}
    assert len(collected) == 12 and collected["2026-10"] == 640 and collected["2026-11"] == 0.0  # zero-filled like the sales bars
    assert b["evidence"][3]["metric"] == "collections"


def test_breakdown_asks_for_the_period_of_the_top_lists_and_12_months_of_bars():
    m = Breakdowns()
    logic.breakdown(m, "last_month", D(2026, 11, 29))
    bars, top_c, top_s, paid = m.calls
    assert ["date", ">=", "2025-12-01"] in bars[1] and ["date", "<=", "2026-11-29"] in bars[1]
    assert paid[0] == "account.payment" and ["date", ">=", "2025-12-01"] in paid[1] and ["date", "<=", "2026-11-29"] in paid[1]
    assert ["date", ">=", "2026-10-01"] in top_c[1] and ["date", "<=", "2026-10-31"] in top_c[1]
    assert top_c[3] == logic.TOP_N + 1 and top_s[3] == logic.TOP_N + 1  # one extra row, to know it was cut


def test_breakdown_with_fewer_than_five_partners_is_not_marked_truncated():
    b = logic.breakdown(Breakdowns(partners=2), "this_year", D(2026, 11, 29))
    assert len(b["top_customers"]) == 2 and b["customers_truncated"] is False


async def test_breakdown_endpoint(client, make_user, login, synced):
    use(Breakdowns())
    r = await client.get("/dashboards/overview/breakdown?period=this_month", headers=await headers(make_user, login))
    assert r.status_code == 200, r.text
    b = r.json()
    assert len(b["months"]) == 12 and b["top_customers"][0]["name"] == "P5" and len(b["evidence"]) == 4
    assert b["date_from"] == "2026-11-01"


async def test_breakdown_endpoint_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/dashboards/overview/breakdown", headers=h)).status_code == 503
    use(Breakdowns())
    assert (await client.get("/dashboards/overview/breakdown", headers=h)).status_code == 409
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(dt.UTC), finished_at=dt.datetime.now(dt.UTC)))
        await s.commit()
    assert (await client.get("/dashboards/overview/breakdown?period=forever", headers=h)).status_code == 422
    assert (await client.get("/dashboards/overview/breakdown", headers=await headers(make_user, login, Role.ICX_ADMIN))).status_code == 200  # the vendor has view_dashboards since 2026-12-06
    assert (await client.get("/dashboards/overview/breakdown")).status_code == 401

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("HTTP 500 secret")

    use(Down())
    r = await client.get("/dashboards/overview/breakdown", headers=h)
    assert r.status_code == 502 and "secret" not in r.text
