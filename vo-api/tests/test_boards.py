"""Insight boards (SOW S13): the sales and customers board. Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import boards_logic as logic
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import SyncRun
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer

D = dt.date
TODAY = D(2026, 12, 14)  # this_quarter: 1 Oct - 14 Dec, compared with 1 Jul - 13 Sep

# (partner id, name, date, move type, amount before tax). Partner None = an invoice without a customer.
INVOICES = [
    (1, "Al Noor", "2026-10-05", "out_invoice", 2000), (1, "Al Noor", "2026-11-20", "out_invoice", 3000),  # 5000 now
    (1, "Al Noor", "2026-08-01", "out_invoice", 4000),  # 4000 then: +25%
    (2, "Madar", "2026-12-01", "out_invoice", 3000),  # new this period: nothing to compare
    (3, "Dar Al-Bina", "2026-10-10", "out_invoice", 1000), (3, "Dar Al-Bina", "2026-10-12", "out_refund", -200),  # 800 now
    (3, "Dar Al-Bina", "2026-07-15", "out_invoice", 1000),  # 1000 then: -20%
    (4, "Saba", "2026-08-20", "out_invoice", 2500),  # bought then, nothing now: stopped, 116 days
    (5, "Al-Ufuq", "2026-09-01", "out_invoice", 600), (5, "Al-Ufuq", "2026-11-02", "out_refund", -600),  # only a credit note now: stopped
    (None, "", "2026-11-11", "out_invoice", 100),
    (6, "Old Customer", "2026-03-03", "out_invoice", 900),  # outside both periods
]


def _match(inv, leaf) -> bool:
    pid, _, date, mtype, _ = inv
    field, op, value = leaf
    if field == "state":
        return True  # the book holds posted documents only
    if field == "move_type":
        return mtype in value if op == "in" else mtype == value
    if field == "date":
        return {">=": date >= value, "<=": date <= value}[op]
    if field == "partner_id" and op == "in":
        return pid in value
    raise AssertionError(f"unexpected filter {leaf}")


class Book(FakeMirror):
    """Answers every grouped query of the board from INVOICES, so the totals, the months and the customers agree as they do in Odoo."""

    def __init__(self, refuse_max=False):
        super().__init__()
        self.refuse_max = refuse_max

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby), tuple(aggregates), limit, order))
        assert model == "account.move"
        if "date:max" in aggregates and self.refuse_max:
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 400")
        rows = [i for i in INVOICES if all(_match(i, leaf) for leaf in domain)]
        groups: dict = {}
        for inv in rows:
            pid, name, date, _, amount = inv
            key = () if not groupby else ((date[:7],) if groupby == ["date:month"] else ((pid, name) if pid else False,))
            g = groups.setdefault(key, {"sum": 0.0, "n": 0, "max": None})
            g["sum"] += amount
            g["n"] += 1
            g["max"] = max(g["max"] or date, date)
        out = []
        for key, g in groups.items():
            r = {"amount_untaxed_signed:sum": g["sum"], "amount_total_signed:sum": g["sum"] * 1.15, "__count": g["n"], "date:max": g["max"]}
            if groupby == ["date:month"]:
                r["date:month"] = f"{key[0]}-01"
            elif groupby == ["partner_id"]:
                r["partner_id"] = list(key[0]) if key[0] else False
            out.append(r)
        if order:
            out.sort(key=lambda r: r["amount_untaxed_signed:sum"], reverse=True)
        return out[:limit] if limit else out


def board(mirror=None, period="this_quarter"):
    return logic.sales_board(mirror or Book(), period, TODAY)


def test_total_is_compared_with_the_same_days_of_the_previous_period():
    b = board()
    assert (b["from"], b["to"], b["previous_from"], b["previous_to"]) == (D(2026, 10, 1), TODAY, D(2026, 7, 1), D(2026, 9, 13))
    # 5000 + 3000 + 800 + 100 - 600 now (7 invoices and credit notes), 4000 + 1000 + 2500 + 600 then
    assert b["total"] == {"value": 8300.0, "previous": 8100.0, "change_pct": 2.5, "documents": 7}


def test_the_largest_customers_carry_their_own_change_and_never_an_invented_one():
    rows = {c["name"]: c for c in board()["top_customers"]}
    assert list(rows) == ["Al Noor", "Madar", "Dar Al-Bina", "(no partner)"]  # a customer with only a credit note is no "largest customer"
    assert (rows["Al Noor"]["value"], rows["Al Noor"]["previous"], rows["Al Noor"]["change_pct"]) == (5000.0, 4000.0, 25.0)
    assert (rows["Madar"]["previous"], rows["Madar"]["change_pct"]) == (0.0, None)  # nothing bought then: no percentage
    assert rows["Dar Al-Bina"]["change_pct"] == -20.0 and rows["Dar Al-Bina"]["documents"] == 2
    assert (rows["(no partner)"]["previous"], rows["(no partner)"]["change_pct"]) == (None, None)


def test_the_comparison_asks_for_exactly_the_top_customers():
    m = Book()
    board(m)
    scoped = [c for c in m.calls if any(leaf[0] == "partner_id" for leaf in c[1])]
    first = next(c for c in scoped if ["date", ">=", "2026-07-01"] in c[1])
    assert ["partner_id", "in", [1, 2, 3]] in first[1]  # the row without a customer is not asked about


def test_stopped_buying_is_the_comparison_periods_customers_with_no_invoice_now_with_their_days():
    s = board()["stopped"]
    assert s["checked"] == 4 and s["dates_read"] is True  # Al Noor, Saba, Dar Al-Bina, Al-Ufuq bought in the comparison period
    assert s["customers"] == [
        {"name": "Saba", "previous_value": 2500.0, "last_invoice": D(2026, 8, 20), "days": 116},
        {"name": "Al-Ufuq", "previous_value": 600.0, "last_invoice": D(2026, 9, 1), "days": 104},  # its credit note is not buying
    ]


def test_a_customer_invoiced_in_the_period_has_not_stopped_even_if_credit_notes_cancel_it(monkeypatch):
    """Seen on the real books on 2026-12-15: customers invoiced days ago were listed as having bought nothing."""
    silver = [(7, "Silver", "2026-08-05", "out_invoice", 700), (7, "Silver", "2026-12-10", "out_invoice", 300), (7, "Silver", "2026-12-11", "out_refund", -300)]
    monkeypatch.setitem(globals(), "INVOICES", INVOICES + silver)
    s = board()["stopped"]
    assert s["checked"] == 5 and [c["name"] for c in s["customers"]] == ["Saba", "Al-Ufuq"]


def test_a_refused_last_invoice_query_leaves_the_days_out_and_keeps_the_board():
    s = board(Book(refuse_max=True))["stopped"]
    assert s["dates_read"] is False and [c["name"] for c in s["customers"]] == ["Saba", "Al-Ufuq"]
    assert all(c["days"] is None and c["last_invoice"] is None for c in s["customers"])


def test_twelve_months_the_periods_marked_and_they_add_up_to_the_total():
    b = board()
    assert [m["month"] for m in b["months"]][0] == "2026-01" and len(b["months"]) == 12
    assert [m["month"] for m in b["months"] if m["in_period"]] == ["2026-10", "2026-11", "2026-12"]
    assert {m["month"]: m["value"] for m in b["months"]}["2026-11"] == 2500.0  # 3000 - 600 + 100
    assert b["checks"] == {"months_add_up": True}


def test_the_months_check_fails_when_the_two_queries_disagree():
    class Off(Book):
        def group(self, model, domain, groupby, aggregates, **kw):
            rows = super().group(model, domain, groupby, aggregates, **kw)
            if groupby == ["date:month"]:
                for r in rows:
                    r["amount_untaxed_signed:sum"] += 1  # one riyal more per month than the total says
            return rows

    assert board(Off())["checks"] == {"months_add_up": False}


def test_the_share_of_the_largest_customers_is_never_more_than_the_whole():
    assert logic.top_share(4100, 8200) == 50.0
    assert logic.top_share(8200, 8200) == 100.0
    assert logic.top_share(8900, 8300) is None  # credit notes of smaller customers brought the total below the top's sum
    assert logic.top_share(100, 0) is None and logic.top_share(0, 100) is None
    assert board()["top_share_pct"] is None  # the book above is such a case: 8900 bought by the four largest, 8300 in all


def test_what_the_board_cannot_show_and_who_built_it():
    b = board()
    assert b["not_available"] == ["items", "margins", "regions"]
    assert b["department"] == "bi" and b["build_ms"] >= 0


def test_every_query_is_a_grouped_sum_over_posted_documents_and_is_in_the_evidence():
    m = Book()
    b = board(m)
    assert all(c[2] for c in m.calls[2:])  # only the two totals are ungrouped; no query lists single documents
    assert all(["state", "=", "posted"] in c[1] for c in m.calls)
    assert len(b["evidence"]) == len(m.calls)
    for ev in b["evidence"]:
        assert {"metric", "title", "params", "note", "truncated", "rows", "source"} <= set(ev)


def test_no_sales_at_all_is_zeros_and_no_percentages():
    b = board(FakeMirror())
    assert b["total"] == {"value": 0.0, "previous": 0.0, "change_pct": None, "documents": 0}
    assert b["top_customers"] == [] and b["top_share_pct"] is None and b["stopped"]["customers"] == []
    assert b["checks"] == {"months_add_up": True}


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


async def add_run(sessionmaker, proof=None, minutes_ago=0):
    at = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes_ago)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=at, finished_at=at, proof=proof))
        await s.commit()


PASSED = {"ok": True, "level": "light", "checked_at": "2026-12-14T09:00:00+00:00", "totals": {"models": 5, "tb_cells": 412},
          "checks": {"counts": {"ok": True}, "payments": {"ok": True}, "trial_balance": {"ok": True}, "residual": {"ok": True},
                     "errors": {"ok": True}}}


@pytest.mark.parametrize("role", [Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN])
async def test_the_board_for_every_role_with_dashboards(client, make_user, login, sessionmaker, role):
    await add_run(sessionmaker)
    use(Book())
    r = await client.get("/boards/sales", headers=await headers(make_user, login, role))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["period"] == "this_quarter" and b["date_from"] == "2026-10-01" and b["total"]["value"] == 8300.0
    assert b["data"]["state"] == "unproven" and b["proof"] == {"checked_at": None, "level": None, "checks": [], "models": None, "tb_cells": None}
    assert b["stopped"]["customers"][0] == {"name": "Saba", "previous_value": 2500.0, "last_invoice": "2026-08-20", "days": 116}


async def test_a_passed_proof_is_carried_with_its_checks(client, make_user, login, sessionmaker):
    await add_run(sessionmaker, proof=PASSED)
    use(Book())
    b = (await client.get("/boards/sales?period=this_month", headers=await headers(make_user, login))).json()
    assert b["data"]["state"] == "ok" and b["period"] == "this_month"
    assert b["proof"] == {"checked_at": "2026-12-14T09:00:00Z", "level": "light",
                          "checks": ["counts", "errors", "payments", "residual", "trial_balance"], "models": 5, "tb_cells": 412}


async def test_when_the_newest_proof_failed_the_board_is_stale_and_names_the_last_one_that_passed(client, make_user, login, sessionmaker):
    await add_run(sessionmaker, proof=PASSED, minutes_ago=60)
    await add_run(sessionmaker, proof={"ok": False, "checks": {"counts": {"ok": False}}})
    use(Book())
    b = (await client.get("/boards/sales", headers=await headers(make_user, login))).json()
    assert b["data"]["state"] == "stale" and b["proof"]["level"] == "light"


async def test_board_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/boards/sales", headers=h)).status_code == 503  # mirror not configured
    use(Book())
    assert (await client.get("/boards/sales", headers=h)).status_code == 409  # no sync run yet
    await add_run(sessionmaker)
    assert (await client.get("/boards/sales?period=forever", headers=h)).status_code == 422
    assert (await client.get("/boards/sales")).status_code == 401


async def test_a_mirror_failure_is_a_clean_502(client, make_user, login, sessionmaker):
    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    await add_run(sessionmaker)
    use(Down())
    r = await client.get("/boards/sales", headers=await headers(make_user, login))
    assert r.status_code == 502 and "HTTP 500" not in r.text
