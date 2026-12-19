"""Aging metrics and the partner filter. Fake mirror only: nothing here reaches the network, Odoo or a model."""

import pytest

from app.chat import agent
from app.chat.metrics import METRICS, NOT_AVAILABLE, MetricError, run_metric
from app.chat.mirror import FakeMirror

AS_OF = "2026-12-14"


def bucket_mirror(by_bucket: dict[str, tuple[float, int]], no_due: tuple[float, int] = (0, 0)):
    """Answers each aging query by the due-date filter it carries, so the buckets can be told apart."""
    def answer(model, domain, groupby):
        due = [c for c in domain if isinstance(c, list) and c and c[0] == "invoice_date_due"]
        if due == [["invoice_date_due", "=", False]]:
            amt, n = no_due
        else:
            key = {
                (">=", "2026-12-14"): "not_due",
                ("<=", "2026-12-13", ">=", "2026-11-14"): "1_30",
                ("<=", "2026-11-13", ">=", "2026-10-15"): "31_60",
                ("<=", "2026-10-14", ">=", "2026-09-15"): "61_90",
                ("<=", "2026-09-14"): "over_90",
            }[tuple(x for c in due for x in c[1:])]
            amt, n = by_bucket.get(key, (0, 0))
        return [{"amount_residual_signed:sum": amt, "__count": n}] if n else []
    return FakeMirror(answer=answer)


def test_receivables_aging_buckets_and_boundaries():
    m = bucket_mirror({"not_due": (1000, 2), "1_30": (500, 1), "over_90": (250.5, 3)})
    r = run_metric(m, "receivables_aging", {"as_of": AS_OF})
    assert [row["group"] for row in r["rows"]] == ["not_due", "1_30", "31_60", "61_90", "over_90"]  # every bucket, an empty one is 0
    assert {row["group"]: row["open_amount"] for row in r["rows"]} == {"not_due": 1000, "1_30": 500, "31_60": 0, "61_90": 0, "over_90": 250.5}
    assert r["rows"][4]["documents"] == 3
    # only open, posted customer invoices and credit notes; each bucket's own due-date filter is shown with the query
    assert r["source"]["domain"][:3] == [["state", "=", "posted"], ["move_type", "in", ["out_invoice", "out_refund"]], ["amount_residual", "!=", 0]]
    assert r["source"]["buckets"]["1_30"] == [["invoice_date_due", "<=", "2026-12-13"], ["invoice_date_due", ">=", "2026-11-14"]]
    assert "2026-12-14" in r["note"] and "not included" in r["note"]


def test_payables_aging_flips_the_sign():
    m = bucket_mirror({"31_60": (-800, 2)})  # vendor bills carry negative signed amounts in Odoo
    r = run_metric(m, "payables_aging", {"as_of": AS_OF})
    assert {row["group"]: row["open_amount"] for row in r["rows"]}["31_60"] == 800
    assert r["source"]["domain"][1] == ["move_type", "in", ["in_invoice", "in_refund"]]


def test_no_due_date_row_only_when_there_is_one():
    assert "no_due_date" not in [r["group"] for r in run_metric(bucket_mirror({}), "receivables_aging", {"as_of": AS_OF})["rows"]]
    rows = run_metric(bucket_mirror({}, no_due=(90, 1)), "receivables_aging", {"as_of": AS_OF})["rows"]
    assert rows[-1] == {"group": "no_due_date", "open_amount": 90, "documents": 1}


def test_aging_by_partner_is_overdue_only_largest_first_and_cut_by_limit():
    m = FakeMirror({("account.move", ("partner_id",)): [
        {"partner_id": [1, "Small Co"], "amount_residual_signed:sum": 100, "__count": 1},
        {"partner_id": [2, "Big Co"], "amount_residual_signed:sum": 900, "__count": 4},
        {"partner_id": False, "amount_residual_signed:sum": 50, "__count": 1}]})
    r = run_metric(m, "receivables_aging", {"as_of": AS_OF, "group_by": "partner", "limit": 2})
    assert r["rows"] == [{"group": "Big Co", "overdue_amount": 900, "documents": 4}, {"group": "Small Co", "overdue_amount": 100, "documents": 1}]
    assert r["truncated"] is True
    model, domain, groupby, _aggs, limit, order = m.calls[0]
    assert ["invoice_date_due", "<", "2026-12-14"] in domain and groupby == ("partner_id",) and limit == 3
    assert order == "amount_residual_signed:sum desc"


@pytest.mark.parametrize("params,msg", [
    ({"as_of": "14/12/2026"}, "as_of"),
    ({"group_by": "month"}, "group_by"),
    ({"partner": "a"}, "partner"),
    ({"limit": 0}, "limit"),
    ({"date_from": "2026-01-01"}, "unknown parameter"),  # aging has no period: it is counted to one day
])
def test_aging_refuses_bad_parameters(params, msg):
    with pytest.raises(MetricError, match=msg):
        run_metric(bucket_mirror({}), "receivables_aging", params)


def test_partner_filter_on_existing_metrics():
    for metric in ("sales", "purchases", "receivables", "payables", "receivables_aging"):
        m = bucket_mirror({}) if metric.endswith("aging") else FakeMirror()
        as_of = {"as_of": AS_OF} if metric.endswith("aging") else {}  # the fake knows this day's buckets only
        run_metric(m, metric, {"partner": "  Noor ", **as_of})
        assert ["partner_id.name", "ilike", "Noor"] in m.calls[0][1], metric
    assert "partner" not in METRICS["cash_and_bank"].properties  # cash has no partner


def test_the_model_sees_the_new_tools_and_no_longer_hears_aging_is_missing():
    names = [t["name"] for t in agent.tool_definitions()]
    assert "receivables_aging" in names and "payables_aging" in names
    assert not any("aging" in x for x in NOT_AVAILABLE)
    assert "aging" not in agent.system_prompt("2026-12-18", documents=False).split("Cannot be answered yet")[1].split("\n")[0]


def test_collections_customer_payments_received():
    m = FakeMirror({("account.payment", ("partner_id",)): [
        {"partner_id": [1, "Small Co"], "amount_company_currency_signed:sum": 100, "__count": 1},
        {"partner_id": [2, "Big Co"], "amount_company_currency_signed:sum": 700.456, "__count": 2}]})
    r = run_metric(m, "collections", {"date_from": "2026-12-01", "date_to": "2026-12-14", "group_by": "partner", "partner": "co"})
    assert r["rows"] == [{"group": "Big Co", "collected": 700.46, "payments": 2}, {"group": "Small Co", "collected": 100, "payments": 1}]
    model, domain, *_ = m.calls[0]
    assert model == "account.payment"
    # only posted money IN from customers: no vendor payments, no refunds paid out, no drafts or cancelled ones
    assert domain[:3] == [["state", "in", ["in_process", "paid"]], ["payment_type", "=", "inbound"], ["partner_type", "=", "customer"]]
    assert ["date", ">=", "2026-12-01"] in domain and ["partner_id.name", "ilike", "co"] in domain
    assert "not subtracted" in r["note"]
