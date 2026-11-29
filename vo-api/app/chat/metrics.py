"""The metrics the chat may use (plan: "the agent chooses from defined metrics and tested query templates first").
Each metric is a fixed query over the mirror. The model picks a metric and its parameters; it never writes a query.
Every result carries the exact query (`source`) so the screen can show where a number came from.

NOT YET PROVEN against Odoo data: the sign convention of the *_signed amounts (vendor bills are negative in Odoo) is
applied here from Odoo's documented behaviour and covered by tests with fake rows. Check it once on the local Odoo
dev stack or the first real mirror (progress note)."""

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Callable

from app.chat.mirror import Mirror

MAX_ROWS = 25
MAX_MONTHS = 60  # months returned when grouped by month: a range of five years; older months are dropped and the result says so
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GROUPS = ("none", "month", "partner")
POSTED_MOVE = ["state", "=", "posted"]
POSTED_LINE = ["parent_state", "=", "posted"]


class MetricError(Exception):
    """A bad parameter: the message goes back to the model so it can fix the call."""


@dataclass(frozen=True)
class Metric:
    id: str
    title: str
    description: str
    properties: dict[str, Any]
    run: Callable[[Mirror, dict[str, Any]], dict[str, Any]]

    def tool_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": self.properties, "additionalProperties": False}


_PERIOD = {
    "date_from": {"type": "string", "description": "First day, YYYY-MM-DD (inclusive). Optional."},
    "date_to": {"type": "string", "description": "Last day, YYYY-MM-DD (inclusive). Optional."},
}
_GROUP = {"type": "string", "enum": list(GROUPS),
          "description": "none = one total, month = per month, partner = per customer or supplier (largest first)."}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": MAX_ROWS, "description": f"Rows to return when grouped (default 10, max {MAX_ROWS})."}


def _date(params: dict, key: str) -> str | None:
    v = params.get(key)
    if v in (None, ""):
        return None
    if not isinstance(v, str) or not _DATE.match(v):
        raise MetricError(f"{key} must be YYYY-MM-DD")
    try:
        dt.date.fromisoformat(v)
    except ValueError:
        raise MetricError(f"{key} is not a real date") from None
    return v


def _period(params: dict, field: str) -> list:
    start, end = _date(params, "date_from"), _date(params, "date_to")
    if start and end and start > end:
        raise MetricError("date_from is after date_to")
    out: list = []
    if start:
        out.append([field, ">=", start])
    if end:
        out.append([field, "<=", end])
    return out


def _group(params: dict) -> str:
    g = params.get("group_by", "none")
    if g not in GROUPS:
        raise MetricError(f"group_by must be one of {', '.join(GROUPS)}")
    return g


def _limit(params: dict) -> int:
    n = params.get("limit", 10)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_ROWS:
        raise MetricError(f"limit must be a whole number from 1 to {MAX_ROWS}")
    return n


def _label(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return str(value[1]) if len(value) > 1 else str(value[0])
    return "" if value in (None, False) else str(value)


def _month(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    return str(value)[:7] if value else "none"


def _num(v: Any) -> float:
    return round(float(v or 0), 2)


def _result(metric: str, model: str, domain: list, groupby: list[str], aggregates: list[str], rows: list[dict], note: str,
            truncated: bool = False) -> dict[str, Any]:
    return {"metric": metric, "rows": rows, "note": note, "truncated": truncated,
            "source": {"model": model, "domain": domain, "groupby": groupby, "aggregates": aggregates}}


def _invoiced(metric: str, move_types: list[str], sign: int, note: str):
    def run(mirror: Mirror, params: dict) -> dict[str, Any]:
        group, limit = _group(params), _limit(params)
        domain = [POSTED_MOVE, ["move_type", "in", move_types], *_period(params, "date")]
        by = {"none": [], "month": ["date:month"], "partner": ["partner_id"]}[group]
        aggs = ["amount_untaxed_signed:sum", "amount_total_signed:sum", "__count"]
        raw = mirror.group("account.move", domain, by, aggs, limit=limit + 1 if group == "partner" else None,
                           order="amount_untaxed_signed:sum desc" if group == "partner" else None)
        rows = []
        for r in raw:
            key = "all" if group == "none" else (_month(r.get("date:month")) if group == "month" else (_label(r.get("partner_id")) or "(no partner)"))
            rows.append({"group": key, "before_tax": _num(sign * float(r.get("amount_untaxed_signed:sum") or 0)),
                         "with_tax": _num(sign * float(r.get("amount_total_signed:sum") or 0)), "documents": int(r.get("__count") or 0)})
        if group == "month":
            # `limit` is for the partner lists. Months are never cut by it (a year has 12): a cut here silently dropped the newest months
            # (found 2026-11-29 when the 12-month chart lacked the current month). Only a range longer than MAX_MONTHS is cut, oldest first, and says so.
            rows.sort(key=lambda x: x["group"])
            truncated = len(rows) > MAX_MONTHS
            return _result(metric, "account.move", domain, by, aggs, rows[-MAX_MONTHS:], note, truncated)
        if group == "partner":
            rows.sort(key=lambda x: x["before_tax"], reverse=True)
        truncated = group == "partner" and len(rows) > limit
        return _result(metric, "account.move", domain, by, aggs, rows[:limit], note, truncated)

    return run


def _open_balance(metric: str, account_type: str, sign: int, note: str):
    def run(mirror: Mirror, params: dict) -> dict[str, Any]:
        group, limit = _group(params), _limit(params)
        if group == "month":
            raise MetricError("open balances cannot be grouped by month, use none or partner")
        domain = [POSTED_LINE, ["account_id.account_type", "=", account_type], ["reconciled", "=", False],
                  *_period(params, "date")]
        by = [] if group == "none" else ["partner_id"]
        aggs = ["amount_residual:sum", "__count"]
        raw = mirror.group("account.move.line", domain, by, aggs, limit=limit + 1 if by else None,
                           order="amount_residual:sum desc" if by and sign > 0 else ("amount_residual:sum asc" if by else None))
        rows = [{"group": "all" if not by else _label(r.get("partner_id")) or "(no partner)",
                 "open_amount": _num(sign * float(r.get("amount_residual:sum") or 0)), "lines": int(r.get("__count") or 0)} for r in raw]
        if by:
            rows.sort(key=lambda x: x["open_amount"], reverse=True)
        truncated = bool(by) and len(rows) > limit
        return _result(metric, "account.move.line", domain, by, aggs, rows[:limit], note, truncated)

    return run


def _cash(mirror: Mirror, params: dict) -> dict[str, Any]:
    domain = [POSTED_LINE, ["account_id.account_type", "=", "asset_cash"], *_period(params, "date")]
    by, aggs = ["account_id"], ["debit:sum", "credit:sum"]
    raw = mirror.group("account.move.line", domain, by, aggs, limit=MAX_ROWS + 1)
    rows = [{"group": _label(r.get("account_id")), "debit": _num(r.get("debit:sum")), "credit": _num(r.get("credit:sum")),
             "balance": _num(float(r.get("debit:sum") or 0) - float(r.get("credit:sum") or 0))} for r in raw]
    return _result("cash_and_bank", "account.move.line", domain, by, aggs, rows[:MAX_ROWS],
                   "Balance = debit minus credit per cash or bank account, over the period given (no period = since the beginning). A payment that is posted but not yet matched to a bank statement is NOT in these balances (Odoo 19 holds it in an outstanding account), so an empty or low result does not mean there is no cash.",
                   len(rows) > MAX_ROWS)


_P = {**_PERIOD, "group_by": _GROUP, "limit": _LIMIT}

METRICS: dict[str, Metric] = {m.id: m for m in [
    Metric("sales", "Sales (customer invoices less credit notes)",
           "Posted customer invoices minus credit notes, by invoice date, in the company currency. Use group_by=partner for top customers.",
           _P, _invoiced("sales", ["out_invoice", "out_refund"], 1, "Posted customer invoices less credit notes, company currency, by invoice date.")),
    Metric("purchases", "Purchases (vendor bills less refunds)",
           "Posted vendor bills minus refunds, by bill date, in the company currency. Use group_by=partner for top suppliers.",
           _P, _invoiced("purchases", ["in_invoice", "in_refund"], -1, "Posted vendor bills less refunds, company currency, by bill date.")),
    Metric("receivables", "Money customers owe us (open receivables)",
           "Open receivable balance now (unreconciled posted lines), optionally per customer (largest first). The period filters by line date.",
           {**_PERIOD, "group_by": {**_GROUP, "enum": ["none", "partner"]}, "limit": _LIMIT},
           _open_balance("receivables", "asset_receivable", 1, "Open receivable lines, unreconciled and posted, company currency. Not an aging report.")),
    Metric("payables", "Money we owe suppliers (open payables)",
           "Open payable balance now (unreconciled posted lines), optionally per supplier (largest first). The period filters by line date.",
           {**_PERIOD, "group_by": {**_GROUP, "enum": ["none", "partner"]}, "limit": _LIMIT},
           _open_balance("payables", "liability_payable", -1, "Open payable lines, unreconciled and posted, company currency. Not an aging report.")),
    Metric("cash_and_bank", "Cash and bank balances",
           "Debit, credit and balance per cash or bank account.", dict(_PERIOD), _cash),
]}

# What the mirror cannot answer yet. The model is told so it says it instead of improvising.
NOT_AVAILABLE = ("inventory and stock levels", "VAT and Zakat returns", "aging buckets", "budgets", "branch or salesperson splits")


def run_metric(mirror: Mirror, metric_id: str, params: dict[str, Any]) -> dict[str, Any]:
    metric = METRICS.get(metric_id)
    if metric is None:
        raise MetricError(f"unknown metric {metric_id!r}; the metrics are: {', '.join(METRICS)}")
    if not isinstance(params, dict):
        raise MetricError("parameters must be an object")
    extra = set(params) - set(metric.properties)
    if extra:
        raise MetricError(f"unknown parameter(s): {', '.join(sorted(extra))}")
    return metric.run(mirror, params)
