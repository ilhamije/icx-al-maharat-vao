"""Accounting & collections (app/receivables_logic.py). Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import receivables_logic as logic
from app.chat.metrics import run_metric
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import SyncRun
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer
from tests.test_briefing import BUCKETS

TODAY = dt.date(2026, 12, 14)  # month to date: 1-14 Dec, against 1-14 Nov


def _leaf(domain, field):
    return [c for c in domain if isinstance(c, list) and c and c[0] == field]


class Books(FakeMirror):
    """One answer per query of the page, told apart by model, grouping, aggregates and dates. `refuse_min`: the mirror refuses the
    oldest-due-date aggregate, as an Odoo that does not allow it would."""

    def __init__(self, refuse_min=False):
        super().__init__()
        self.refuse_min = refuse_min

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby), tuple(aggregates), limit, order))
        if model == "account.move" and "invoice_date_due:min" in aggregates:
            if self.refuse_min:
                raise MirrorUnavailable("account.move.formatted_read_group: HTTP 422")
            return [{"partner_id": [1, "Al Noor"], "invoice_date_due:min": "2026-11-23"},
                    {"partner_id": [2, "Madar"], "invoice_date_due:min": "2026-09-01"},
                    {"partner_id": [3, "Small one"], "invoice_date_due:min": "2026-12-10"}]
        if model == "account.move":  # receivables aging (the same answers as the briefing's test)
            if groupby == ["partner_id"]:
                return [{"partner_id": [1, "Al Noor"], "amount_residual_signed:sum": 2500, "__count": 2},
                        {"partner_id": [2, "Madar"], "amount_residual_signed:sum": 1500, "__count": 1}]
            due = _leaf(domain, "invoice_date_due")
            if due == [["invoice_date_due", "=", False]]:
                return [{"amount_residual_signed:sum": 400, "__count": 1}]
            _, amount, n = BUCKETS[tuple(x for c in due for x in c[1:])]
            return [{"amount_residual_signed:sum": amount, "__count": n}] if n else []
        if model == "account.payment":  # money collected
            if groupby == ["date:month"]:
                return [{"date:month": ["2026-11-01", "Nov"], "amount_company_currency_signed:sum": 7700, "__count": 8},
                        {"date:month": ["2026-12-01", "Dec"], "amount_company_currency_signed:sum": 9200, "__count": 6}]
            span = (_leaf(domain, "date")[0][2], _leaf(domain, "date")[1][2])
            v = {("2026-12-14", "2026-12-14"): 1200, ("2026-12-01", "2026-12-14"): 9200, ("2026-11-01", "2026-11-14"): 8000}[span]
            return [{"amount_company_currency_signed:sum": v, "__count": 2}]
        raise AssertionError(f"unexpected query {model} {groupby}")


def test_the_page_figures():
    f = logic.figures(Books(), TODAY)
    assert (f["from"], f["to"], f["previous_from"], f["previous_to"]) == (dt.date(2026, 12, 1), TODAY, dt.date(2026, 11, 1), dt.date(2026, 11, 14))
    # every bucket in its order, the one without a due date last; overdue = the buckets past due (3000 + 0 + 1000 + 1000)
    assert [(b["key"], b["amount"], b["documents"]) for b in f["buckets"]] == [
        ("not_due", 5000.0, 4), ("1_30", 3000.0, 3), ("31_60", 1000.0, 1), ("61_90", 0.0, 0), ("over_90", 1000.0, 2), ("no_due_date", 400.0, 1)]
    assert (f["open"], f["overdue"], f["overdue_documents"]) == (10400.0, 5000.0, 6)
    # the largest overdue customers with the days since their oldest open invoice fell due; a customer not in the top list is ignored
    assert f["debtors"] == [
        {"name": "Al Noor", "overdue": 2500.0, "documents": 2, "oldest_due": dt.date(2026, 11, 23), "days": 21},
        {"name": "Madar", "overdue": 1500.0, "documents": 1, "oldest_due": dt.date(2026, 9, 1), "days": 104}]
    assert f["top_share_pct"] == 80.0 and f["more_debtors"] is False and f["dates_read"] is True
    assert f["collected_today"] == {"value": 1200.0, "payments": 2}
    assert f["collected"] == {"value": 9200.0, "previous": 8000.0, "change_pct": 15.0}
    # twelve months ending with this one, a month without payments is 0 and keeps its place
    months = f["collected_months"]
    assert len(months) == 12 and months[0] == {"month": "2026-01", "value": 0.0} and months[-2:] == [
        {"month": "2026-11", "value": 7700.0}, {"month": "2026-12", "value": 9200.0}]
    assert f["not_available"] == ["receipts", "bank_reconciliation", "reminders"]
    assert [e["metric"] for e in f["evidence"]] == [
        "receivables_aging", "receivables_aging", "collections", "collections", "collections", "collections", "oldest_overdue"]


def test_the_days_belong_to_the_same_invoices_as_the_amounts():
    """The oldest-due query uses the filter of the aging metric's overdue-by-customer query: if one changes, this fails."""
    m = FakeMirror()
    run_metric(m, "receivables_aging", {"group_by": "partner", "as_of": TODAY.isoformat()})
    assert m.calls[0][1] == logic.overdue_domain(TODAY)


def test_a_refused_date_query_leaves_the_days_out_and_the_rest_stands():
    f = logic.figures(Books(refuse_min=True), TODAY)
    assert f["dates_read"] is False
    assert [(d["name"], d["overdue"], d["oldest_due"], d["days"]) for d in f["debtors"]] == [("Al Noor", 2500.0, None, None), ("Madar", 1500.0, None, None)]
    assert f["overdue"] == 5000.0 and len(f["evidence"]) == 6


def test_nothing_in_the_books_is_zeros_and_no_share():
    f = logic.figures(FakeMirror(), TODAY)
    assert (f["open"], f["overdue"], f["overdue_documents"], f["debtors"], f["top_share_pct"]) == (0.0, 0.0, 0, [], None)
    assert f["collected"] == {"value": 0.0, "previous": 0.0, "change_pct": None} and f["collected_today"] == {"value": 0.0, "payments": 0}
    assert f["dates_read"] is True and all(m["value"] == 0 for m in f["collected_months"])


def test_a_date_that_cannot_be_read_is_skipped():
    m = FakeMirror(answer=lambda model, domain, groupby: [{"partner_id": [1, "X"], "invoice_date_due:min": "not a date"},
                                                           {"partner_id": [2, "Y"], "invoice_date_due:min": False}])
    dates, ev, read = logic.oldest_due(m, TODAY)
    assert dates == {} and read is True and ev["rows"] == []


def test_two_customers_with_one_name_get_the_earlier_date():
    m = FakeMirror(answer=lambda model, domain, groupby: [{"partner_id": [1, "Same"], "invoice_date_due:min": "2026-12-01"},
                                                           {"partner_id": [2, "Same"], "invoice_date_due:min": "2026-10-01"}])
    assert logic.oldest_due(m, TODAY)[0] == {"Same": dt.date(2026, 10, 1)}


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


async def seed(sessionmaker, proof=None):
    now = dt.datetime.now(dt.UTC)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=now, finished_at=now, proof=proof))
        await s.commit()


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN])
async def test_every_role_with_dashboards_gets_the_page(client, make_user, login, sessionmaker, role):
    await seed(sessionmaker)
    use(Books())
    r = await client.get("/receivables", headers=await headers(make_user, login, role))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["date"] == "2026-12-14" and b["tz"] == "Asia/Riyadh" and b["overdue"] == 5000.0 and b["data"]["state"] == "unproven"
    assert b["debtors"][0] == {"name": "Al Noor", "overdue": 2500.0, "documents": 2, "oldest_due": "2026-11-23", "days": 21}
    assert len(b["collected_months"]) == 12 and len(b["evidence"]) == 7 and b["proof"]["checked_at"] is None


async def test_a_passed_proof_is_carried(client, make_user, login, sessionmaker):
    await seed(sessionmaker, proof={"ok": True, "level": "full", "checked_at": "2026-12-14T04:28:00+00:00", "totals": {"models": 12, "tb_cells": 900},
                                    "checks": {"counts": {"ok": True}, "trial_balance": {"ok": True}}})
    use(Books())
    b = (await client.get("/receivables", headers=await headers(make_user, login))).json()
    assert b["data"]["state"] == "ok" and b["proof"]["checks"] == ["counts", "trial_balance"]


async def test_receivables_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/receivables", headers=h)).status_code == 503  # mirror not configured
    use(Books())
    assert (await client.get("/receivables", headers=h)).status_code == 409  # no sync run yet
    assert (await client.get("/receivables")).status_code == 401

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    await seed(sessionmaker)
    use(Down())
    r = await client.get("/receivables", headers=h)
    assert r.status_code == 502 and "HTTP 500" not in r.text
