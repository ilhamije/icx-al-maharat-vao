"""The finance summary (first slice of the Live Dashboards, plans/dashboards-design.md): periods and the five cards.
It uses the SAME fixed metrics as the chat (app/chat/metrics.py), so a figure is the same number in both places. No model is involved."""

import datetime as dt
from typing import Any

from app.chat.metrics import METRICS, run_metric
from app.chat.mirror import Mirror

PERIODS = ("this_month", "last_month", "this_quarter", "this_year")


def _first_of_quarter(d: dt.date) -> dt.date:
    return dt.date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def _shift_months(d: dt.date, months: int) -> dt.date:
    total = d.year * 12 + (d.month - 1) + months
    return dt.date(total // 12, total % 12 + 1, 1)


def period_range(period: str, today: dt.date) -> tuple[dt.date, dt.date, dt.date, dt.date]:
    """(start, end, previous_start, previous_end). The running periods are "to date" and are compared with the SAME NUMBER OF DAYS at the
    start of the previous period, so a half-finished month is never compared with a whole one. A finished period (last month) is compared whole."""
    if period not in PERIODS:
        raise ValueError(f"unknown period {period!r}")
    if period == "last_month":
        start = _shift_months(today.replace(day=1), -1)
        end = today.replace(day=1) - dt.timedelta(days=1)
        prev_start = _shift_months(start, -1)
        return start, end, prev_start, start - dt.timedelta(days=1)
    if period == "this_month":
        start, step = today.replace(day=1), 1
    elif period == "this_quarter":
        start, step = _first_of_quarter(today), 3
    else:
        start, step = dt.date(today.year, 1, 1), 12
    end = today
    prev_start = _shift_months(start, -step)
    # same stretch of days, but never past the end of the previous period
    prev_end = min(prev_start + (end - start), start - dt.timedelta(days=1))
    return start, end, prev_start, prev_end


def change_percent(current: float, previous: float | None) -> float | None:
    """None when there is nothing to compare with (no previous figure or a zero one): never an invented 0% or infinity."""
    if previous is None or previous == 0:
        return None
    return round((current - previous) / abs(previous) * 100, 1)


def _first(result: dict[str, Any], key: str) -> float:
    rows = result["rows"]
    return float(rows[0][key]) if rows else 0.0


def _run(mirror: Mirror, metric: str, params: dict[str, Any]) -> dict[str, Any]:
    """A metric result in the evidence shape the chat uses (title and params added), so the same panel shows both."""
    return {**run_metric(mirror, metric, params), "title": METRICS[metric].title, "params": params}


def _span(start: dt.date, end: dt.date) -> dict[str, str]:
    return {"date_from": start.isoformat(), "date_to": end.isoformat()}


def overview(mirror: Mirror, period: str, today: dt.date) -> dict[str, Any]:
    """Nine metric calls. Sales, purchases and money collected are for the period and the previous one; receivables, payables and cash are as of now."""
    start, end, p_start, p_end = period_range(period, today)
    sales = _run(mirror, "sales", _span(start, end))
    sales_prev = _run(mirror, "sales", _span(p_start, p_end))
    purchases = _run(mirror, "purchases", _span(start, end))
    purchases_prev = _run(mirror, "purchases", _span(p_start, p_end))
    receivables = _run(mirror, "receivables", {})
    payables = _run(mirror, "payables", {})
    cash = _run(mirror, "cash_and_bank", {})
    collected = _run(mirror, "collections", _span(start, end))
    collected_prev = _run(mirror, "collections", _span(p_start, p_end))

    def card(card_id: str, value: float, previous: float | None, evidence: list[dict], **extra) -> dict[str, Any]:
        return {"id": card_id, "value": round(value, 2), "previous": None if previous is None else round(previous, 2),
                "change_pct": change_percent(value, previous), "evidence": evidence, **extra}

    s, sp = _first(sales, "before_tax"), _first(sales_prev, "before_tax")
    pu, pup = _first(purchases, "before_tax"), _first(purchases_prev, "before_tax")
    cash_balance = round(float(cash["total"]["balance"]), 2)  # every account, also those past the 25 listed (the figure the chat quotes)
    return {
        "period": period,
        "from": start, "to": end, "previous_from": p_start, "previous_to": p_end,
        "cards": [
            card("sales", s, sp, [sales, sales_prev]),
            card("purchases", pu, pup, [purchases, purchases_prev]),
            card("receivables", _first(receivables, "open_amount"), None, [receivables]),
            card("payables", _first(payables, "open_amount"), None, [payables]),
            # cash is only as good as the bank reconciliation (a posted payment is not in the bank account until it is matched): the card says so
            card("cash_and_bank", cash_balance, None, [cash], caveat="unreconciled_payments_missing"),
            card("collected", _first(collected, "collected"), _first(collected_prev, "collected"), [collected, collected_prev]),
        ],
    }


TOP_N = 5
MONTHS = 12


def month_keys(today: dt.date, n: int = MONTHS) -> list[str]:
    """The last n months ending with the current one, oldest first, as YYYY-MM."""
    first = today.replace(day=1)
    return [_shift_months(first, -i).strftime("%Y-%m") for i in range(n - 1, -1, -1)]


def breakdown(mirror: Mirror, period: str, today: dt.date) -> dict[str, Any]:
    """Sales for each of the last 12 months (a month with no sales is 0, never missing, so the bars keep their places), and the top 5 customers
    and top 5 suppliers of the chosen period, and money collected for each of the 12 months. Four metric calls, the same metrics as the cards and the chat."""
    keys = month_keys(today)
    start, end, _, _ = period_range(period, today)
    months = _run(mirror, "sales", {"group_by": "month", "date_from": f"{keys[0]}-01", "date_to": today.isoformat()})
    customers = _run(mirror, "sales", {**_span(start, end), "group_by": "partner", "limit": TOP_N})
    suppliers = _run(mirror, "purchases", {**_span(start, end), "group_by": "partner", "limit": TOP_N})
    # money collected per month (2026-12-14): the Office's "Collected" card draws its 12-month line from this, as Sales does from `months`
    collected = _run(mirror, "collections", {"group_by": "month", "date_from": f"{keys[0]}-01", "date_to": today.isoformat()})
    by_month = {r["group"]: float(r["before_tax"]) for r in months["rows"]}
    collected_by_month = {r["group"]: float(r["collected"]) for r in collected["rows"]}
    return {
        "period": period, "from": start, "to": end,
        "months": [{"month": k, "value": round(by_month.get(k, 0.0), 2)} for k in keys],
        "collected_months": [{"month": k, "value": round(collected_by_month.get(k, 0.0), 2)} for k in keys],
        "top_customers": [{"name": r["group"], "value": r["before_tax"], "documents": r["documents"]} for r in customers["rows"]],
        "top_suppliers": [{"name": r["group"], "value": r["before_tax"], "documents": r["documents"]} for r in suppliers["rows"]],
        "customers_truncated": customers["truncated"], "suppliers_truncated": suppliers["truncated"],
        "evidence": [months, customers, suppliers, collected],
    }
