"""The executive dashboard: the classic page of figures and charts for management. The design is the handoff's S20 screen
(design/Diwan-Handoff, "Executive dashboard"); it fills the menu's "dashboards" place, which plan v2.1 called Live Dashboards. Taken from the
handoff on 2026-12-14 as far as the data goes (Ilham: "look + data screens").

Every figure comes from the chat's fixed metrics over the mirror (app/chat/metrics.py), so it is the same number as on the Overview, in the
briefing and in the chat. No model writes or picks anything.

What the handoff's screen has and this one does not, and the screen says so instead of drawing it empty:
  * the profit margin and "cost": the mirror copies invoice lines without products or costs (app/sync/specs.py). The chart's second line is
    purchases (vendor bills less refunds), named as such, never as cost;
  * sales by region: a customer has only a free-text city in the mirror, no region. The largest customers take that place;
  * receipts and payments today: payments made to suppliers are not a metric yet;
  * orders, average order and close rate: there are no sale orders or quotations in the mirror.
"""

import datetime as dt
from typing import Any

from app.briefing import OVERDUE
from app.chat.mirror import Mirror
from app.dashboards_logic import _run, _span, change_percent, month_keys, period_range

PERIODS = ("this_month", "this_quarter", "this_year")  # the handoff's month / quarter / year switch
TOP_N = 5
NOT_AVAILABLE = ("margin", "regions", "payments_out", "orders")


def _first(result: dict[str, Any], key: str) -> float:
    return float(result["rows"][0][key]) if result["rows"] else 0.0


def _series(result: dict[str, Any], keys: list[str], key: str) -> list[float]:
    by_month = {r["group"]: float(r[key]) for r in result["rows"]}
    return [round(by_month.get(k, 0.0), 2) for k in keys]


def figures(mirror: Mirror, period: str, today: dt.date) -> dict[str, Any]:
    """The period's sales, purchases and money collected against the same days of the previous period, each with its last 12 months; what is
    overdue now; the period's largest customers. Ten metric calls (the aging is six queries of its own)."""
    if period not in PERIODS:
        raise ValueError(f"unknown period {period!r}")
    start, end, p_start, p_end = period_range(period, today)
    keys = month_keys(today)
    months = {"group_by": "month", "date_from": f"{keys[0]}-01", "date_to": today.isoformat()}
    sales, sales_prev = _run(mirror, "sales", _span(start, end)), _run(mirror, "sales", _span(p_start, p_end))
    purchases, purchases_prev = _run(mirror, "purchases", _span(start, end)), _run(mirror, "purchases", _span(p_start, p_end))
    collected, collected_prev = _run(mirror, "collections", _span(start, end)), _run(mirror, "collections", _span(p_start, p_end))
    sales_m, purchases_m, collected_m = _run(mirror, "sales", months), _run(mirror, "purchases", months), _run(mirror, "collections", months)
    aging = _run(mirror, "receivables_aging", {"as_of": today.isoformat()})
    customers = _run(mirror, "sales", {**_span(start, end), "group_by": "partner", "limit": TOP_N})

    def money(cur: dict, prev: dict, key: str, count: str) -> dict[str, Any]:
        v, p = _first(cur, key), _first(prev, key)
        return {"value": round(v, 2), "previous": round(p, 2), "change_pct": change_percent(v, p),
                "count": int(_first(cur, count)), "previous_count": int(_first(prev, count))}

    overdue_rows = [r for r in aging["rows"] if r["group"] in OVERDUE]
    in_period = {k for k in keys if start.strftime("%Y-%m") <= k <= end.strftime("%Y-%m")}
    return {
        "period": period, "from": start, "to": end, "previous_from": p_start, "previous_to": p_end,
        "sales": money(sales, sales_prev, "before_tax", "documents"),
        "purchases": money(purchases, purchases_prev, "before_tax", "documents"),
        "collected": money(collected, collected_prev, "collected", "payments"),
        "overdue": {"value": round(sum(float(r["open_amount"]) for r in overdue_rows), 2),
                    "count": sum(int(r["documents"]) for r in overdue_rows)},
        "months": [{"month": k, "sales": s, "purchases": p, "collected": c, "in_period": k in in_period}
                   for k, s, p, c in zip(keys, _series(sales_m, keys, "before_tax"), _series(purchases_m, keys, "before_tax"),
                                         _series(collected_m, keys, "collected"))],
        "top_customers": [{"name": r["group"], "value": r["before_tax"], "documents": r["documents"]} for r in customers["rows"]],
        "customers_truncated": bool(customers["truncated"]),
        "not_available": list(NOT_AVAILABLE),
        "evidence": [sales, sales_prev, purchases, purchases_prev, collected, collected_prev, sales_m, purchases_m, collected_m, aging, customers],
    }
