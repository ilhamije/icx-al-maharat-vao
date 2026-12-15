"""Insight boards (SOW S13, Al-Maharat-Virtual-Office-Scope-of-Work_december.html "Insight board"). The first board: sales and customers.

Every figure is computed by code from the mirror with fixed queries. No model writes or picks anything, so a board costs nothing and the same
period gives the same board. The sales figures use the filters of the chat's `sales` metric (app/chat/metrics.py): posted customer invoices
less credit notes, before VAT, company currency, by accounting date.

What the SOW's board shows that this one cannot show yet, and why (the screen says so, it never draws them empty):
  * items and margins: the mirror copies invoice lines without their product (app/sync/specs.py), so there is nothing to rank;
  * regions: a customer has only a free-text city in the mirror, no region.

"Stopped buying" (decided 2026-12-14; no client rule found: ops/OPS_*.md define dormant ITEMS with an "approved" period that is not given):
among the comparison period's WATCH_N largest customers, those with no posted invoice in the chosen period. Changed 2026-12-15: it was "no net
sales", which also listed customers invoiced days ago whose credit notes were as large as their invoices. No day threshold is invented: the days
since each one's last invoice are shown as they are.

The "Reconciled to Odoo" footer is built from the sync proof (app/sync/proof.py: the mirror's record counts and trial balance equal Odoo's) and
from one check of the board itself: the period's total equals the sum of its months, read by two separate queries.

The `date:max` aggregate for the last invoice date was seen working on the real mirror on 2026-12-15. If the mirror refuses it, the days are left out and the
board says so; the rest of the board stands.
"""

import datetime as dt
import time
from typing import Any

from app.chat.metrics import POSTED_MOVE, _label, _num
from app.chat.mirror import Mirror, MirrorUnavailable
from app.dashboards_logic import _run, _shift_months, _span, change_percent, month_keys, period_range

BOARDS = ("sales",)
DEPARTMENT = "bi"  # Strategy & BI builds the boards (SOW S13: "built by Strategy & BI")
TOP_N = 10
WATCH_N = 25
SALES_TYPES = ["out_invoice", "out_refund"]
NOT_AVAILABLE = ("items", "margins", "regions")
ROW_TOLERANCE = 0.005  # each row of a grouped sum is rounded to two decimals
_NOTE = "Posted customer invoices less credit notes, before VAT, company currency, by accounting date."


def _pid(value: Any) -> int | None:
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], int) and not isinstance(value[0], bool):
        return value[0]
    return None


def _sales_domain(start: dt.date, end: dt.date, extra: list | None = None) -> list:
    return [POSTED_MOVE, ["move_type", "in", SALES_TYPES], ["date", ">=", start.isoformat()], ["date", "<=", end.isoformat()], *(extra or [])]


def _evidence(metric: str, title: str, params: dict, domain: list, groupby: list[str], aggregates: list[str], rows: list[dict], note: str,
              truncated: bool = False) -> dict[str, Any]:
    """The evidence shape of the chat and the dashboards (EvidenceOut), so the same panel shows where a board figure came from."""
    return {"metric": metric, "title": title, "params": params, "note": note, "truncated": truncated, "rows": rows,
            "source": {"model": "account.move", "domain": domain, "groupby": groupby, "aggregates": aggregates}}


def invoiced(mirror: Mirror, start: dt.date, end: dt.date, ids: list[int]) -> tuple[set[int], dict]:
    """Which of these customers have a posted invoice (not just a credit note) from start to end, whatever was credited later: (ids, evidence)."""
    domain = [POSTED_MOVE, ["move_type", "=", "out_invoice"], ["partner_id", "in", ids], ["date", ">=", start.isoformat()], ["date", "<=", end.isoformat()]]
    raw = mirror.group("account.move", domain, ["partner_id"], ["__count"])
    found = {pid for r in raw if (pid := _pid(r.get("partner_id"))) is not None and int(r.get("__count") or 0) > 0}
    ev = _evidence("invoices_by_customer", "Invoices of the same customers in the period", {**_span(start, end), "group_by": "partner", "customers": len(ids)},
                   domain, ["partner_id"], ["__count"], [{"group": _label(r.get("partner_id")), "documents": int(r.get("__count") or 0)} for r in raw],
                   "Posted invoices only. A customer with at least one has bought, even if credit notes cancel the amount.")
    return found, ev


def by_customer(mirror: Mirror, start: dt.date, end: dt.date, *, limit: int | None = None, ids: list[int] | None = None,
                title: str = "Sales by customer") -> tuple[list[dict], dict, bool]:
    """Net sales per customer from start to end, largest first: (rows, evidence, truncated). With `ids`, only those customers and no limit."""
    domain = _sales_domain(start, end, [["partner_id", "in", ids]] if ids is not None else None)
    aggs = ["amount_untaxed_signed:sum", "__count"]
    raw = mirror.group("account.move", domain, ["partner_id"], aggs, limit=limit + 1 if limit else None,
                       order="amount_untaxed_signed:sum desc" if limit else None)
    rows = [{"id": _pid(r.get("partner_id")), "name": _label(r.get("partner_id")) or "(no partner)",
             "value": _num(r.get("amount_untaxed_signed:sum")), "documents": int(r.get("__count") or 0)} for r in raw]
    rows.sort(key=lambda x: x["value"], reverse=True)
    truncated = bool(limit) and len(rows) > limit
    if limit:
        rows = rows[:limit]
    params = {**_span(start, end), "group_by": "partner", **({"limit": limit} if limit else {}), **({"customers": len(ids)} if ids is not None else {})}
    ev = _evidence("sales_by_customer", title, params, domain, ["partner_id"], aggs,
                   [{"group": r["name"], "before_tax": r["value"], "documents": r["documents"]} for r in rows], _NOTE, truncated)
    return rows, ev, truncated


def last_invoice(mirror: Mirror, ids: list[int], today: dt.date) -> tuple[dict[int, dt.date], dict | None, bool]:
    """The date of each customer's last posted invoice (not credit note), up to today: (dates, evidence, read). `read` is False when the mirror
    refused the query; the caller then shows no days rather than wrong ones."""
    domain = [POSTED_MOVE, ["move_type", "=", "out_invoice"], ["partner_id", "in", ids], ["date", "<=", today.isoformat()]]
    try:
        raw = mirror.group("account.move", domain, ["partner_id"], ["date:max"])
    except MirrorUnavailable:
        return {}, None, False
    out: dict[int, dt.date] = {}
    for r in raw:
        pid, v = _pid(r.get("partner_id")), r.get("date:max")
        if pid is not None and isinstance(v, str):
            try:
                out[pid] = dt.date.fromisoformat(v[:10])
            except ValueError:
                continue
    ev = _evidence("last_invoice", "Last invoice of each customer", {"group_by": "partner", "customers": len(ids), "date_to": today.isoformat()}, domain,
                   ["partner_id"], ["date:max"], [{"group": _label(r.get("partner_id")), "last_invoice": str(r.get("date:max"))[:10]} for r in raw],
                   "The accounting date of the customer's last posted invoice (credit notes are not counted as buying).")
    return out, ev, True


def top_share(top_sum: float, total: float) -> float | None:
    """The share of the period's sales that its largest customers bought, in percent. None when it means nothing: no sales, or more than the
    whole (credit notes of smaller customers can bring the total below the largest customers' sum; "107%" would mislead)."""
    if total <= 0 or top_sum <= 0 or top_sum > total + ROW_TOLERANCE * (TOP_N + 1):
        return None
    return min(100.0, round(100 * top_sum / total, 1))


def _period_months(start: dt.date, end: dt.date) -> list[str]:
    keys, m = [], start.replace(day=1)
    while m <= end:
        keys.append(m.strftime("%Y-%m"))
        m = _shift_months(m, 1)
    return keys


def sales_board(mirror: Mirror, period: str, today: dt.date) -> dict[str, Any]:
    """The sales and customers board for a period (dashboards_logic.PERIODS), compared with the same stretch of the previous period.
    Six to eight grouped queries, no ledger line is read."""
    t0 = time.monotonic()
    start, end, p_start, p_end = period_range(period, today)

    total = _run(mirror, "sales", _span(start, end))
    total_prev = _run(mirror, "sales", _span(p_start, p_end))
    keys = month_keys(today)
    months = _run(mirror, "sales", {"group_by": "month", "date_from": f"{keys[0]}-01", "date_to": today.isoformat()})
    evidence = [total, total_prev, months]

    def first(result: dict, key: str) -> float:
        return float(result["rows"][0][key]) if result["rows"] else 0.0

    value, previous = first(total, "before_tax"), first(total_prev, "before_tax")
    documents = int(total["rows"][0]["documents"]) if total["rows"] else 0

    # the largest customers of the period, each with what it bought in the comparison period
    top, ev, top_truncated = by_customer(mirror, start, end, limit=TOP_N, title="Largest customers of the period")
    evidence.append(ev)
    top = [r for r in top if r["value"] > 0]  # a customer with only credit notes in the period is not one of its largest customers
    ids = [r["id"] for r in top if r["id"] is not None]
    before: dict[int, float] = {}
    if ids:
        rows, ev, _ = by_customer(mirror, p_start, p_end, ids=ids, title="The same customers in the comparison period")
        evidence.append(ev)
        before = {r["id"]: r["value"] for r in rows if r["id"] is not None}
    top_customers = []
    for r in top:
        prev = None if r["id"] is None else before.get(r["id"], 0.0)
        top_customers.append({"name": r["name"], "value": r["value"], "previous": prev, "change_pct": change_percent(r["value"], prev),
                              "documents": r["documents"]})

    # stopped buying: the comparison period's largest customers that have no invoice now
    watch, ev, _ = by_customer(mirror, p_start, p_end, limit=WATCH_N, title="Largest customers of the comparison period")
    evidence.append(ev)
    watch = [w for w in watch if w["id"] is not None and w["value"] > 0]
    bought: set[int] = set()
    if watch:
        bought, ev = invoiced(mirror, start, end, [w["id"] for w in watch])
        evidence.append(ev)
    gone = [w for w in watch if w["id"] not in bought]
    dates: dict[int, dt.date] = {}
    dates_read = True
    if gone:
        dates, ev, dates_read = last_invoice(mirror, [w["id"] for w in gone], today)
        if ev:
            evidence.append(ev)
    stopped = [{"name": w["name"], "previous_value": w["value"], "last_invoice": dates.get(w["id"]),
                "days": (today - dates[w["id"]]).days if w["id"] in dates else None} for w in gone]

    # the board's own check: the months of the period add up to the period's total (two separate queries)
    by_month = {r["group"]: float(r["before_tax"]) for r in months["rows"]}
    in_period = set(_period_months(start, end))
    month_sum = sum(by_month.get(k, 0.0) for k in in_period)
    adds_up = abs(month_sum - value) <= ROW_TOLERANCE * (len(in_period) + 1)

    return {
        "board": "sales", "period": period, "from": start, "to": end, "previous_from": p_start, "previous_to": p_end,
        "department": DEPARTMENT,
        "total": {"value": round(value, 2), "previous": round(previous, 2), "change_pct": change_percent(value, previous), "documents": documents},
        "top_customers": top_customers, "customers_truncated": top_truncated,
        "top_share_pct": top_share(sum(c["value"] for c in top_customers), value),
        "months": [{"month": k, "value": round(by_month.get(k, 0.0), 2), "in_period": k in in_period} for k in keys],
        "stopped": {"checked": len(watch), "customers": stopped, "dates_read": dates_read},
        "checks": {"months_add_up": adds_up},
        "not_available": list(NOT_AVAILABLE),
        "evidence": evidence,
        "build_ms": round((time.monotonic() - t0) * 1000),
    }
