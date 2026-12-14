"""The daily executive briefing (SOW S17), figures only. Fake mirror only: nothing here reaches Odoo, the network or a model."""

import datetime as dt

import pytest

from app import briefing as logic
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.main import app
from app.models import Finding, Proposal, SyncRun
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from tests.conftest import PASSWORD, bearer

TODAY = dt.date(2026, 12, 14)  # month to date: 1-14 Dec, against 1-14 Nov
BUCKETS = {  # the due-date filter of each aging bucket on 14 Dec, as in test_chat_aging.py
    (">=", "2026-12-14"): ("not_due", 5000, 4),
    ("<=", "2026-12-13", ">=", "2026-11-14"): ("1_30", 3000, 3),
    ("<=", "2026-11-13", ">=", "2026-10-15"): ("31_60", 1000, 1),
    ("<=", "2026-10-14", ">=", "2026-09-15"): ("61_90", 0, 0),
    ("<=", "2026-09-14"): ("over_90", 1000, 2),
}


def _leaf(domain, field):
    return [c for c in domain if isinstance(c, list) and c and c[0] == field]


def books(model, domain, groupby):
    """One answer per query of the briefing, told apart by model, filters and dates."""
    this_month = ["date", ">=", "2026-12-01"] in domain
    if model == "account.move" and _leaf(domain, "amount_residual"):  # receivables aging
        if groupby == ("partner_id",):
            return [{"partner_id": [1, "Al Noor"], "amount_residual_signed:sum": 2500, "__count": 2},
                    {"partner_id": [2, "Madar"], "amount_residual_signed:sum": 1500, "__count": 1}]
        due = _leaf(domain, "invoice_date_due")
        if due == [["invoice_date_due", "=", False]]:
            return []
        _, amount, n = BUCKETS[tuple(x for c in due for x in c[1:])]
        return [{"amount_residual_signed:sum": amount, "__count": n}] if n else []
    if model == "account.move":  # sales
        v = 10000 if this_month else 8000
        return [{"amount_untaxed_signed:sum": v, "amount_total_signed:sum": v * 1.15, "__count": 5}]
    if model == "account.payment":  # collections
        return [{"amount_company_currency_signed:sum": 9200 if this_month else 7000, "__count": 6}]
    if model == "account.move.line":  # open receivables
        return [{"amount_residual:sum": 12000, "__count": 30}]
    raise AssertionError(f"unexpected query {model} {groupby}")


def test_the_figures_month_to_date_and_receivables_now():
    f = logic.figures(FakeMirror(answer=books), TODAY)
    assert (f["from"], f["to"], f["previous_from"], f["previous_to"]) == (dt.date(2026, 12, 1), TODAY, dt.date(2026, 11, 1), dt.date(2026, 11, 14))
    assert f["sales"] == {"value": 10000.0, "with_tax": 11500.0, "previous": 8000.0, "change_pct": 25.0}
    # 9200 collected against 11500 invoiced with VAT
    assert f["collected"] == {"value": 9200.0, "previous": 7000.0, "change_pct": 31.4, "of_invoiced_pct": 80.0}
    # overdue = every bucket past due (3000 + 1000 + 1000); the two largest debtors hold 4000 of it
    assert f["receivables"] == {"open": 12000.0, "overdue": 5000.0, "top_debtors": 2, "top_debtors_share_pct": 80.0, "more_debtors": False}
    assert len(f["evidence"]) == 7 and all({"metric", "rows", "source", "note"} <= set(e) for e in f["evidence"])


def test_collecting_more_than_this_months_invoices_is_shown_not_capped():
    def more(model, domain, groupby):
        if model == "account.payment":
            return [{"amount_company_currency_signed:sum": 23000, "__count": 9}]
        return books(model, domain, groupby)

    assert logic.figures(FakeMirror(answer=more), TODAY)["collected"]["of_invoiced_pct"] == 200.0


def test_nothing_in_the_books_is_zeros_and_no_percentages():
    f = logic.figures(FakeMirror(), TODAY)
    assert f["sales"]["change_pct"] is None and f["collected"]["of_invoiced_pct"] is None
    assert f["receivables"] == {"open": 0.0, "overdue": 0.0, "top_debtors": 0, "top_debtors_share_pct": None, "more_debtors": False}


def test_the_document_number_and_a_share_that_means_nothing():
    assert logic.number(TODAY) == "EB-2026-12-14"
    assert logic.share(4000, 5000) == 80.0
    assert logic.share(6000, 5000) is None and logic.share(1, 0) is None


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
        for score, source, status, ref in [(90, "engine", "open", "JE/1"), (82, "demo", "open", "PAY/2"), (95, "engine", "resolved", "JE/3"),
                                           (60, "engine", "open", "JE/4"), (10, "engine", "open", "JE/5")]:
            f = Finding(source=source, rule_code="r", layer=1, score=score, reference=ref, title_en=f"Finding {ref}", title_ar="ملاحظة",
                        explanation_en="e", explanation_ar="e", status=status)
            s.add(f)
            await s.flush()
            if ref == "JE/4":
                s.add(Proposal(finding_id=f.id, summary="reverse it", state="draft"))
        await s.commit()


async def test_the_briefing_for_management_with_its_decisions(client, make_user, login, sessionmaker):
    await seed(sessionmaker)
    use(FakeMirror(answer=books))
    r = await client.get("/briefing", headers=await headers(make_user, login))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["number"] == "EB-2026-12-14" and b["date"] == "2026-12-14" and b["tz"] == "Asia/Riyadh"
    assert b["sales"]["value"] == 10000.0 and b["receivables"]["overdue"] == 5000.0 and b["data"]["state"] == "unproven"
    f = b["findings"]
    assert (f["high"], f["medium"], f["low"], f["proposals_waiting"]) == (2, 1, 1, 1)  # the resolved one is not counted
    # open high-risk findings, highest score first; a demo one says so
    assert [(d["reference"], d["demo"]) for d in f["decisions"]] == [("JE/1", False), ("PAY/2", True)]


async def test_a_role_without_findings_gets_the_counts_but_not_which_findings(client, make_user, login, sessionmaker):
    await seed(sessionmaker)
    use(FakeMirror(answer=books))
    b = (await client.get("/briefing", headers=await headers(make_user, login, Role.ICX_ADMIN))).json()
    assert b["findings"]["decisions"] is None and b["findings"]["high"] == 2


async def test_a_passed_proof_is_carried(client, make_user, login, sessionmaker):
    await seed(sessionmaker, proof={"ok": True, "level": "full", "checked_at": "2026-12-14T04:28:00+00:00", "totals": {"models": 12, "tb_cells": 900},
                                    "checks": {"counts": {"ok": True}, "trial_balance": {"ok": True}}})
    use(FakeMirror(answer=books))
    b = (await client.get("/briefing", headers=await headers(make_user, login))).json()
    assert b["data"]["state"] == "ok" and b["proof"]["checks"] == ["counts", "trial_balance"] and b["proof"]["level"] == "full"


async def test_briefing_states(client, make_user, login, sessionmaker):
    h = await headers(make_user, login)
    assert (await client.get("/briefing", headers=h)).status_code == 503  # mirror not configured
    use(FakeMirror(answer=books))
    assert (await client.get("/briefing", headers=h)).status_code == 409  # no sync run yet
    assert (await client.get("/briefing")).status_code == 401

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500")

    await seed(sessionmaker)
    use(Down())
    r = await client.get("/briefing", headers=h)
    assert r.status_code == 502 and "HTTP 500" not in r.text
