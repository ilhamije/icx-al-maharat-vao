"""Accounting & collections: money owed by customers and money coming in, on one page. The design is the handoff's S17 screen
(design/Diwan-Handoff, "Accounting & collections"); the scope of work has no screen of its own for it, its Collections department reads these
figures. Taken from the handoff on 2026-12-14 as far as the data goes (Ilham: "look + data screens").

Every figure comes from the chat's fixed metrics over the mirror (app/chat/metrics.py), so it is the same number as in the briefing, on the
Overview and in the chat: the aging buckets and the largest overdue customers (receivables_aging), and money collected (collections). No model
writes or picks anything.

What the handoff's screen has and this one does not, and the screen says so instead of drawing it empty:
  * the receipt vouchers list and their review: left out by the 2026-12-14 choice (payments are in the mirror, the review step is not built);
  * the bank reconciliation gap: bank statement lines are not copied to the mirror (app/sync/specs.py);
  * customer reminders: this office sends nothing to customers.

NOT YET PROVEN against Odoo data: the `invoice_date_due:min` aggregate for the oldest overdue invoice of each customer (as `date:max` on the
insight board, app/boards_logic.py). If the mirror refuses it, the days are left out and the page says so; the rest of the page stands.
"""

import datetime as dt
from typing import Any

from app.briefing import OVERDUE, share
from app.chat.metrics import POSTED_MOVE, _label
from app.chat.mirror import Mirror, MirrorUnavailable
from app.dashboards_logic import _run, _span, change_percent, month_keys, period_range

TOP_DEBTORS = 10
NOT_AVAILABLE = ("receipts", "bank_reconciliation", "reminders")
CUSTOMER_TYPES = ["out_invoice", "out_refund"]


def overdue_domain(today: dt.date) -> list:
    """The filter of the receivables_aging metric's overdue-by-customer query (app/chat/metrics.py, `_aging` with group_by=partner): open customer
    invoices and credit notes due before today. A test holds the two equal, so the days below belong to the same invoices as the amounts."""
    return [POSTED_MOVE, ["move_type", "in", CUSTOMER_TYPES], ["amount_residual", "!=", 0], ["invoice_date_due", "<", today.isoformat()]]


def oldest_due(mirror: Mirror, today: dt.date) -> tuple[dict[str, dt.date], dict[str, Any] | None, bool]:
    """The due date of each overdue customer's oldest open invoice: (dates by customer name, evidence, read). `read` is False when the mirror
    refused the query; the caller then shows no days rather than wrong ones.

    Keyed by name because the aging metric's rows carry the name only. Two customers with the same name get the earlier of their two dates."""
    domain = overdue_domain(today)
    aggs = ["invoice_date_due:min"]
    try:
        raw = mirror.group("account.move", domain, ["partner_id"], aggs)
    except MirrorUnavailable:
        return {}, None, False
    out: dict[str, dt.date] = {}
    rows = []
    for r in raw:
        name, v = _label(r.get("partner_id")) or "(no partner)", r.get("invoice_date_due:min")
        if not isinstance(v, str):
            continue
        try:
            d = dt.date.fromisoformat(v[:10])
        except ValueError:
            continue
        out[name] = min(d, out.get(name, d))
        rows.append({"group": name, "oldest_due": d.isoformat()})
    ev = {"metric": "oldest_overdue", "title": "Oldest overdue invoice of each customer", "params": {"group_by": "partner", "as_of": today.isoformat()},
          "note": "The due date of the customer's oldest open invoice that is past due. Days past due are counted to the day of the page.",
          "truncated": False, "rows": rows, "source": {"model": "account.move", "domain": domain, "groupby": ["partner_id"], "aggregates": aggs}}
    return out, ev, True


def figures(mirror: Mirror, today: dt.date) -> dict[str, Any]:
    """Receivables by age now, the largest overdue customers, and money collected today, this month to date (against the same days of last
    month) and in each of the last 12 months. Eight metric calls (the aging is six queries of its own) and one query for the oldest due dates."""
    start, end, p_start, p_end = period_range("this_month", today)
    keys = month_keys(today)
    aging = _run(mirror, "receivables_aging", {"as_of": today.isoformat()})
    debtors = _run(mirror, "receivables_aging", {"group_by": "partner", "limit": TOP_DEBTORS, "as_of": today.isoformat()})
    paid_today = _run(mirror, "collections", _span(today, today))
    paid = _run(mirror, "collections", _span(start, end))
    paid_prev = _run(mirror, "collections", _span(p_start, p_end))
    paid_months = _run(mirror, "collections", {"group_by": "month", "date_from": f"{keys[0]}-01", "date_to": today.isoformat()})
    oldest, oldest_ev, dates_read = oldest_due(mirror, today)

    def first(result: dict, key: str) -> float:
        return float(result["rows"][0][key]) if result["rows"] else 0.0

    buckets = [{"key": r["group"], "amount": round(float(r["open_amount"]), 2), "documents": int(r["documents"])} for r in aging["rows"]]
    overdue = round(sum(b["amount"] for b in buckets if b["key"] in OVERDUE), 2)
    overdue_docs = sum(b["documents"] for b in buckets if b["key"] in OVERDUE)
    rows = []
    for r in debtors["rows"]:
        due = oldest.get(r["group"])
        rows.append({"name": r["group"], "overdue": round(float(r["overdue_amount"]), 2), "documents": int(r["documents"]),
                     "oldest_due": due, "days": (today - due).days if due else None})
    top = round(sum(r["overdue"] for r in rows), 2)
    c, c_prev = first(paid, "collected"), first(paid_prev, "collected")
    by_month = {r["group"]: float(r["collected"]) for r in paid_months["rows"]}
    return {
        "from": start, "to": end, "previous_from": p_start, "previous_to": p_end,
        "open": round(sum(b["amount"] for b in buckets), 2), "overdue": overdue, "overdue_documents": overdue_docs,
        "buckets": buckets,
        "collected_today": {"value": round(first(paid_today, "collected"), 2), "payments": int(first(paid_today, "payments"))},
        "collected": {"value": round(c, 2), "previous": round(c_prev, 2), "change_pct": change_percent(c, c_prev)},
        "collected_months": [{"month": k, "value": round(by_month.get(k, 0.0), 2)} for k in keys],
        "debtors": rows, "more_debtors": bool(debtors["truncated"]),
        "top_share_pct": share(top, overdue) if overdue > 0 and rows else None,
        "dates_read": dates_read,
        "not_available": list(NOT_AVAILABLE),
        "evidence": [aging, debtors, paid_today, paid, paid_prev, paid_months, *([oldest_ev] if oldest_ev else [])],
    }
