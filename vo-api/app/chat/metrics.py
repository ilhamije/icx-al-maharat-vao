"""The metrics the chat may use (plan: "the agent chooses from defined metrics and tested query templates first").
Each metric is a fixed query over the mirror. The model picks a metric and its parameters; it never writes a query.
Every result carries the exact query (`source`) so the screen can show where a number came from.
Since 2026-12-18 three tools read single documents (find_invoices, invoice, statement; app/documents.py) instead of totals.

NOT YET PROVEN against Odoo data: the sign convention of the *_signed amounts (vendor bills are negative in Odoo) is
applied here from Odoo's documented behaviour and covered by tests with fake rows. Check it once on the local Odoo
dev stack or the first real mirror (progress note)."""

import datetime as dt
import re
from dataclasses import dataclass
from collections.abc import Collection
from typing import Any, Callable

from app.chat.mirror import Mirror, live_only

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
    required: tuple[str, ...] = ()  # parameters the model must give (the invoice's number, the statement's partner)

    def tool_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"type": "object", "properties": self.properties, "additionalProperties": False}
        if self.required:
            schema["required"] = list(self.required)
        return schema


_PERIOD = {
    "date_from": {"type": "string", "description": "First day, YYYY-MM-DD (inclusive). Optional."},
    "date_to": {"type": "string", "description": "Last day, YYYY-MM-DD (inclusive). Optional."},
}
_GROUP = {"type": "string", "enum": list(GROUPS),
          "description": "none = one total, month = per month, partner = per customer or supplier (largest first)."}
_PARTNER = {"type": "string", "maxLength": 100,
            "description": "Only this customer or supplier: part of its name, any case (for example \"noor\"). Optional."}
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


def _partner(params: dict) -> list:
    v = params.get("partner")
    if v in (None, ""):
        return []
    if not isinstance(v, str) or len(v.strip()) < 2 or len(v) > 100:
        raise MetricError("partner must be 2 to 100 characters of the name")
    return [["partner_id.name", "ilike", v.strip()]]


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
            "source": {"model": model, "domain": live_only(model, domain), "groupby": groupby, "aggregates": aggregates}}


def _invoiced(metric: str, move_types: list[str], sign: int, note: str):
    def run(mirror: Mirror, params: dict) -> dict[str, Any]:
        group, limit = _group(params), _limit(params)
        domain = [POSTED_MOVE, ["move_type", "in", move_types], *_period(params, "date"), *_partner(params)]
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


# What an open balance means, by its sign (True = zero or more). A negative balance is NOT the usual direction and must not be read as it.
_DIRECTION = {
    "receivables": {True: "customers owe us this amount",
                    False: "NEGATIVE: customers have paid or been credited more than they were invoiced; they do not owe us this, we may owe it back"},
    "payables": {True: "we owe suppliers this amount",
                 False: "NEGATIVE: payments and credits to suppliers exceed their open bills (net debit); we do NOT owe this. "
                        "Usually supplier payments not yet matched to their bills"},
}


def _open_balance(metric: str, account_type: str, sign: int, note: str):
    def run(mirror: Mirror, params: dict) -> dict[str, Any]:
        group, limit = _group(params), _limit(params)
        if group == "month":
            raise MetricError("open balances cannot be grouped by month, use none or partner")
        domain = [POSTED_LINE, ["account_id.account_type", "=", account_type], ["reconciled", "=", False],
                  *_period(params, "date"), *_partner(params)]
        by = [] if group == "none" else ["partner_id"]
        aggs = ["amount_residual:sum", "__count"]
        raw = mirror.group("account.move.line", domain, by, aggs, limit=limit + 1 if by else None,
                           order="amount_residual:sum desc" if by and sign > 0 else ("amount_residual:sum asc" if by else None))
        rows = []
        for r in raw:
            amount = _num(sign * float(r.get("amount_residual:sum") or 0))
            # Found 2026-12-18 (15-question test, question 8): the payable accounts were a net DEBIT, so open_amount was negative and the
            # model still wrote "we owe suppliers 18.6M". Each row now says in words which way the money goes; the model reads that, not the sign.
            rows.append({"group": "all" if not by else _label(r.get("partner_id")) or "(no partner)", "open_amount": amount,
                         "direction": _DIRECTION[metric][amount >= 0], "lines": int(r.get("__count") or 0)})
        if by:
            rows.sort(key=lambda x: x["open_amount"], reverse=True)
        truncated = bool(by) and len(rows) > limit
        return _result(metric, "account.move.line", domain, by, aggs, rows[:limit], note, truncated)

    return run


# Aging by due date. Decided 2026-12-14 where the plan is silent (plans/dashboards-design.md D2 says only "aging buckets (due dates)"):
# the usual buckets not yet due / 1-30 / 31-60 / 61-90 / over 90 days past due, plus "no due date"; days are counted to `as_of` (default today).
# It works on whole invoices and bills (account.move, invoice_date_due and amount_residual_signed), so a payment not yet matched to an invoice
# (money on account) is NOT in it: its total can differ from the receivables / payables metric, which reads ledger lines. The note says so.
AGING_BUCKETS: tuple[tuple[str, int | None, int | None], ...] = (
    ("not_due", None, 0), ("1_30", 1, 30), ("31_60", 31, 60), ("61_90", 61, 90), ("over_90", 91, None))


def _as_of(params: dict) -> dt.date:
    v = _date(params, "as_of")
    return dt.date.fromisoformat(v) if v else dt.date.today()


def _due_between(as_of: dt.date, lo: int | None, hi: int | None) -> list:
    """Due dates for `lo` to `hi` days past due on `as_of` (None = open-ended). Not yet due = due on or after as_of."""
    if lo is None:
        return [["invoice_date_due", ">=", as_of.isoformat()]]
    out: list = [["invoice_date_due", "<=", (as_of - dt.timedelta(days=lo)).isoformat()]]
    if hi is not None:
        out.append(["invoice_date_due", ">=", (as_of - dt.timedelta(days=hi)).isoformat()])
    return out


def _aging(metric: str, move_types: list[str], sign: int, note: str):
    def run(mirror: Mirror, params: dict) -> dict[str, Any]:
        as_of, limit = _as_of(params), _limit(params)
        group = params.get("group_by", "bucket")
        if group not in ("bucket", "partner"):
            raise MetricError("group_by must be bucket or partner")
        base = [POSTED_MOVE, ["move_type", "in", move_types], ["amount_residual", "!=", 0], *_partner(params)]
        aggs = ["amount_residual_signed:sum", "__count"]
        full_note = f"{note} Days past due are counted to {as_of.isoformat()}."
        if group == "partner":
            domain = [*base, ["invoice_date_due", "<", as_of.isoformat()]]  # overdue only, largest first
            raw = mirror.group("account.move", domain, ["partner_id"], aggs, limit=limit + 1,
                               order="amount_residual_signed:sum desc" if sign > 0 else "amount_residual_signed:sum asc")
            rows = [{"group": _label(r.get("partner_id")) or "(no partner)",
                     "overdue_amount": _num(sign * float(r.get("amount_residual_signed:sum") or 0)),
                     "documents": int(r.get("__count") or 0)} for r in raw]
            rows.sort(key=lambda x: x["overdue_amount"], reverse=True)
            return _result(metric, "account.move", domain, ["partner_id"], aggs, rows[:limit], full_note, len(rows) > limit)
        rows, parts = [], {}
        for key, lo, hi in AGING_BUCKETS:
            extra = _due_between(as_of, lo, hi)
            parts[key] = extra
            raw = mirror.group("account.move", [*base, *extra], [], aggs)
            r = raw[0] if raw else {}
            rows.append({"group": key, "open_amount": _num(sign * float(r.get("amount_residual_signed:sum") or 0)),
                         "documents": int(r.get("__count") or 0)})
        parts["no_due_date"] = [["invoice_date_due", "=", False]]
        raw = mirror.group("account.move", [*base, *parts["no_due_date"]], [], aggs)
        r = raw[0] if raw else {}
        if int(r.get("__count") or 0):
            rows.append({"group": "no_due_date", "open_amount": _num(sign * float(r.get("amount_residual_signed:sum") or 0)),
                         "documents": int(r.get("__count") or 0)})
        out = _result(metric, "account.move", base, [], aggs, rows, full_note)
        out["source"]["buckets"] = parts  # each bucket is the base filter plus its own due-date filter
        return out

    return run


_AGING_P = {
    "as_of": {"type": "string", "description": "Count days past due to this day, YYYY-MM-DD. Optional, default today."},
    "group_by": {"type": "string", "enum": ["bucket", "partner"],
                 "description": "bucket = totals per age bucket (default); partner = overdue total per customer or supplier, largest first."},
    "partner": _PARTNER,
    "limit": _LIMIT,
}


# Money in. Added 2026-12-14 for the scope of work's "Collected · month to date" figure (Al-Maharat-Virtual-Office-Scope-of-Work_december.html,
# S01). Read from account.payment, which the mirror carries since sync step S1b: customer payments that are posted (in_process or paid, the
# same states the sync proof counts), by payment date, company currency. Money paid back to a customer is NOT subtracted; a receipt entered
# as a plain journal entry without a payment record is not in it. The note says both.
PAID = ["state", "in", ["in_process", "paid"]]


def _collections(mirror: Mirror, params: dict) -> dict[str, Any]:
    group, limit = _group(params), _limit(params)
    domain = [PAID, ["payment_type", "=", "inbound"], ["partner_type", "=", "customer"], *_period(params, "date"), *_partner(params)]
    by = {"none": [], "month": ["date:month"], "partner": ["partner_id"]}[group]
    aggs = ["amount_company_currency_signed:sum", "__count"]
    raw = mirror.group("account.payment", domain, by, aggs, limit=limit + 1 if group == "partner" else None,
                       order="amount_company_currency_signed:sum desc" if group == "partner" else None)
    rows = []
    for r in raw:
        key = "all" if group == "none" else (_month(r.get("date:month")) if group == "month" else (_label(r.get("partner_id")) or "(no partner)"))
        rows.append({"group": key, "collected": _num(r.get("amount_company_currency_signed:sum")), "payments": int(r.get("__count") or 0)})
    note = ("Customer payments received and posted, company currency, by payment date. Money paid back to customers is not subtracted, "
            "and a receipt entered as a plain journal entry (without a payment record) is not included.")
    if group == "month":
        rows.sort(key=lambda x: x["group"])
        return _result("collections", "account.payment", domain, by, aggs, rows[-MAX_MONTHS:], note, len(rows) > MAX_MONTHS)
    if group == "partner":
        rows.sort(key=lambda x: x["collected"], reverse=True)
    return _result("collections", "account.payment", domain, by, aggs, rows[:limit], note, group == "partner" and len(rows) > limit)


def _cash(mirror: Mirror, params: dict) -> dict[str, Any]:
    domain = [POSTED_LINE, ["account_id.account_type", "=", "asset_cash"], *_period(params, "date")]
    by, aggs = ["account_id"], ["debit:sum", "credit:sum"]
    raw = mirror.group("account.move.line", domain, by, aggs, limit=MAX_ROWS + 1)
    rows = [{"group": _label(r.get("account_id")), "debit": _num(r.get("debit:sum")), "credit": _num(r.get("credit:sum")),
             "balance": _num(float(r.get("debit:sum") or 0) - float(r.get("credit:sum") or 0))} for r in raw]
    # The total of every cash and bank account, by code (2026-12-19): the prompt forbids adding listed rows, and the 21 accounts of the
    # client's books left the model with no total to quote ("what is our cash and bank balance?"). One more grouped query, all accounts,
    # also those cut from the list.
    whole = mirror.group("account.move.line", domain, [], aggs)
    debit, credit = (float((whole[0] if whole else {}).get(k) or 0) for k in aggs)
    out = _result("cash_and_bank", "account.move.line", domain, by, aggs, rows[:MAX_ROWS],
                  "Balance = debit minus credit per cash or bank account, over the period given (no period = since the beginning). `total` is "
                  "the balance of all cash and bank accounts together, computed by the office: quote it, do not add the rows. A payment that "
                  "is posted but not yet matched to a bank statement is NOT in these balances (Odoo 19 holds it in an outstanding account), so "
                  "an empty or low result does not mean there is no cash.",
                  len(rows) > MAX_ROWS)
    out["total"] = {"debit": _num(debit), "credit": _num(credit), "balance": _num(debit - credit)}
    return out


_P = {**_PERIOD, "group_by": _GROUP, "partner": _PARTNER, "limit": _LIMIT}


# Single documents (plans/invoices-design.md, 2026-12-18): find invoices or bills, open one with its lines and payments, read a statement.
# The logic is app/documents.py, shared with the Invoices screen, so the chat and the screen show the same document. It is imported inside
# the tools, not at the top: app/documents.py uses this module's helpers. A bad parameter, an ambiguous name or a document that is not
# there comes back to the model as a MetricError, so it can fix its call or say so. The enums below are app/documents.py's (a test holds them equal).
MAX_DOCUMENT_LINES = 60  # lines of one invoice or of a statement given to the model; the totals always include every line


def _documents_call(fn: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    from app import documents as docs

    try:
        return fn(docs)
    except (docs.DocumentError, docs.DocumentNotFound) as exc:
        raise MetricError(str(exc)) from None


def _find_invoices(mirror: Mirror, params: dict) -> dict[str, Any]:
    limit = _limit(params)
    out = _documents_call(lambda docs: docs.find_invoices(
        mirror, kind=params.get("kind", "customer"), q=params.get("q"), number=params.get("number"), partner=params.get("partner"),
        status=params.get("status", "all"), date_from=params.get("date_from"), date_to=params.get("date_to"),
        order=params.get("order", "newest"), limit=limit, offset=0, today=docs.local_today()))
    return {"metric": "find_invoices", "rows": out["rows"], "note": out["note"], "truncated": out["truncated"], "source": out["source"],
            "total": out["total"]}


def _invoice(mirror: Mirror, params: dict) -> dict[str, Any]:
    out = _documents_call(lambda docs: docs.get_invoice(mirror, number=params.get("number"), today=docs.local_today()))
    lines, note = out["lines"], out["note"]
    if len(lines) > MAX_DOCUMENT_LINES:
        note += f" Only the first {MAX_DOCUMENT_LINES} of {len(lines)} lines are listed here; the header's totals include every line."
    # No narration in the chat (2026-12-18, review): Odoo's terms-and-notes HTML can be a long pasted text. The chat's invoice card does not
    # show it and the stored conversation need not keep it; the Invoices screen (GET /invoices/{id}) still shows it in full.
    header = {k: v for k, v in out["header"].items() if k != "narration"}
    return {"metric": "invoice", "rows": lines[:MAX_DOCUMENT_LINES], "note": note, "truncated": len(lines) > MAX_DOCUMENT_LINES,
            "source": out["source"], "header": header, "payments": out["payments"]}


def _statement(mirror: Mirror, params: dict) -> dict[str, Any]:
    out = _documents_call(lambda docs: docs.statement(
        mirror, partner=params.get("partner"), kind=params.get("kind", "customer"), date_from=params.get("date_from"),
        date_to=params.get("date_to"), limit=MAX_DOCUMENT_LINES, today=docs.local_today()))
    # the period too: when the model gave none, the default one (1 January to today) is what it must name
    return {"metric": "statement", "rows": out["rows"], "note": out["note"], "truncated": out["truncated"], "source": out["source"],
            **{k: out[k] for k in ("partner", "kind", "date_from", "date_to", "opening", "closing", "debit", "credit")}}


_KIND = {"type": "string", "enum": ["customer", "supplier"],
         "description": "customer = customer invoices and credit notes (default); supplier = vendor bills and refunds."}
_FIND_P = {
    "kind": _KIND,
    "q": {"type": "string", "maxLength": 100, "description": "Part of the document number OR of the customer's or supplier's name. Optional."},
    "number": {"type": "string", "maxLength": 64, "description": "Part of the document number, for example \"INV/2026/0012\". Optional."},
    "partner": _PARTNER,
    "status": {"type": "string", "enum": ["all", "open", "overdue", "paid"],
               "description": "all (default); open = not fully paid; overdue = open and past its due date; paid = nothing left open."},
    "date_from": {"type": "string", "description": "First invoice (or bill) date, YYYY-MM-DD (inclusive). Optional."},
    "date_to": {"type": "string", "description": "Last invoice (or bill) date, YYYY-MM-DD (inclusive). Optional."},
    "order": {"type": "string", "enum": ["newest", "oldest_due", "largest_open", "largest_total"],
              "description": "newest first (default), oldest due date first, largest open amount first, or largest total first."},
    "limit": _LIMIT,
}
_INVOICE_P = {"number": {"type": "string", "minLength": 1, "maxLength": 64,
                         "description": "The document number, for example \"INV/2026/00012\" (a unique part of it is enough)."}}
_STATEMENT_P = {
    "partner": {**_PARTNER, "description": "The customer or supplier: its name or a unique part of it, any case."},
    "kind": {**_KIND, "description": "customer = the customer's statement, receivable accounts (default); supplier = the supplier's, payable accounts."},
    "date_from": {"type": "string", "description": "First day, YYYY-MM-DD (inclusive). Optional, default 1 January of this year."},
    "date_to": {"type": "string", "description": "Last day, YYYY-MM-DD (inclusive). Optional, default today."},
}

METRICS: dict[str, Metric] = {m.id: m for m in [
    Metric("sales", "Sales (customer invoices less credit notes)",
           "Posted customer invoices minus credit notes, by invoice date, in the company currency. Use group_by=partner for top customers.",
           _P, _invoiced("sales", ["out_invoice", "out_refund"], 1, "Posted customer invoices less credit notes, company currency, by invoice date.")),
    Metric("purchases", "Purchases (vendor bills less refunds)",
           "Posted vendor bills minus refunds, by bill date, in the company currency. Use group_by=partner for top suppliers.",
           _P, _invoiced("purchases", ["in_invoice", "in_refund"], -1, "Posted vendor bills less refunds, company currency, by bill date.")),
    Metric("receivables", "Money customers owe us (open receivables)",
           "Open receivable balance now (unreconciled posted lines), optionally per customer (largest first). The period filters by line date. "
           "Each row has a direction; a negative open_amount means the customers do NOT owe it.",
           {**_PERIOD, "group_by": {**_GROUP, "enum": ["none", "partner"]}, "partner": _PARTNER, "limit": _LIMIT},
           _open_balance("receivables", "asset_receivable", 1, "Open receivable lines, unreconciled and posted, company currency. Not an aging report. A negative open_amount is a credit balance, not money owed to us: read each row's direction.")),
    Metric("payables", "Money we owe suppliers (open payables)",
           "Open payable balance now (unreconciled posted lines), optionally per supplier (largest first). The period filters by line date. "
           "Each row has a direction; a negative open_amount means we do NOT owe it.",
           {**_PERIOD, "group_by": {**_GROUP, "enum": ["none", "partner"]}, "partner": _PARTNER, "limit": _LIMIT},
           _open_balance("payables", "liability_payable", -1, "Open payable lines, unreconciled and posted, company currency. Not an aging report. A negative open_amount is a net debit, not money we owe: read each row's direction.")),
    Metric("receivables_aging", "Customer invoices by age (overdue receivables)",
           "Open customer invoices and credit notes by days past their due date: not yet due, 1-30, 31-60, 61-90, over 90 days. "
           "Use group_by=partner for who is overdue and by how much. Whole invoices only: money received but not yet matched to an invoice is not in it.",
           _AGING_P, _aging("receivables_aging", ["out_invoice", "out_refund"], 1,
                            "Open posted customer invoices less open credit notes, by due date, company currency. Money on account (a payment not yet matched to an invoice) is not included, so the total can differ from open receivables.")),
    Metric("payables_aging", "Supplier bills by age (overdue payables)",
           "Open vendor bills and refunds by days past their due date: not yet due, 1-30, 31-60, 61-90, over 90 days. "
           "Use group_by=partner for which suppliers are overdue and by how much. Whole bills only.",
           _AGING_P, _aging("payables_aging", ["in_invoice", "in_refund"], -1,
                            "Open posted vendor bills less open refunds, by due date, company currency. A payment not yet matched to a bill is not included, so the total can differ from open payables, "
                            "and overdue bills may already be paid by such a payment. When open payables are much lower or negative, say so.")),
    Metric("collections", "Money collected from customers (payments received)",
           "Customer payments received and posted, by payment date, in the company currency. Use group_by=partner for who paid most, "
           "month for the trend. Answers 'how much did we collect'.",
           _P, _collections),
    Metric("cash_and_bank", "Cash and bank balances",
           "Debit, credit and balance per cash or bank account.", dict(_PERIOD), _cash),
    Metric("find_invoices", "Invoices and bills (one row per document)",
           "Posted customer invoices and credit notes (kind=customer) or vendor bills and refunds (kind=supplier), one row per document: "
           "number, customer or supplier, invoice and due dates, days overdue, total and open amount (company currency; a credit note or "
           "refund is negative). Filter by q (number or name), number, partner, status (open, overdue, paid) and invoice date; total is how "
           "many match. Answers 'which invoices of X are open', 'largest overdue bills', 'find invoice 123'.",
           _FIND_P, _find_invoices),
    Metric("invoice", "One invoice or bill with its lines and payments",
           "One posted customer invoice, credit note, vendor bill or refund by its number: header (customer or supplier, dates, before tax, "
           "tax, total, open amount), its lines (rows: description, quantity, unit price, amount before tax, taxes) and the payments and "
           "credit notes matched to it (payments). Answers 'what is on invoice X', 'was invoice X paid, when'.",
           _INVOICE_P, _invoice, ("number",)),
    Metric("statement", "Statement of account of one customer or supplier",
           "The statement of one customer (receivable accounts) or supplier (payable accounts) over a period, default 1 January of this "
           "year to today: opening balance, each posted line (rows: date, number, description, debit, credit, running balance), closing "
           f"balance. The partner and its contacts are counted together. At most {MAX_DOCUMENT_LINES} lines are listed, oldest first; the "
           "opening, debit, credit and closing always include every line. For the debit or credit of part of the period (one month), "
           "call again with that date_from and date_to; never add up the listed lines.",
           _STATEMENT_P, _statement, ("partner",)),
]}

# The document tools are offered only while VO_CHAT_DOCUMENTS_ENABLED is on (app/config.py, decided 2026-12-18 after the review).
DOCUMENT_TOOLS = ("find_invoices", "invoice", "statement")


def offered(documents: bool) -> list[Metric]:
    """The tools the model may use: every metric, the document tools only while the setting is on."""
    return [m for m in METRICS.values() if documents or m.id not in DOCUMENT_TOOLS]


# What the mirror cannot answer yet. The model is told so it says it instead of improvising.
# 2026-12-18: single invoices, bills and statements can be read now (find_invoices, invoice, statement); other entries only as statement lines.
# Payments and vouchers have no tool of their own (review, 2026-12-18): they are seen only as what was matched to an invoice or as statement
# lines, so a "show payment X" is said to be not available instead of an "invoice not found" that reads as "that payment does not exist".
NOT_AVAILABLE = ("profit, gross margin and cost of goods sold (no stand-in such as sales less purchases)", "inventory and stock levels", "VAT and Zakat returns", "journal entries that are not invoices or bills (manual entries), except as lines of a statement", "single payments or vouchers found by their number or listed, except as payments matched to an invoice or as lines of a statement", "budgets", "branch or salesperson splits")
# While the document tools are off the model hears what it heard before 2026-12-18.
NOT_AVAILABLE_WITHOUT_DOCUMENTS = ("profit, gross margin and cost of goods sold (no stand-in such as sales less purchases)", "inventory and stock levels", "VAT and Zakat returns", "a list of single invoices or entries (only totals)", "budgets", "branch or salesperson splits")


def not_available(documents: bool) -> tuple[str, ...]:
    return NOT_AVAILABLE if documents else NOT_AVAILABLE_WITHOUT_DOCUMENTS


# What the model receives from a document tool (2026-12-18, review; plans/close-owner-gap-plan.md "What the model receives"). The whole result
# stays the evidence on the screen; the model gets a whitelist: no internal ids, no `ref` (a customer's own reference, free text), no
# narration, no partner code, no query. Every text is one line and bounded, and the payments of one invoice are capped. Record text is data:
# bounding it keeps a long pasted text from costing thousands of tokens on every step of the turn.
MAX_MODEL_TEXT = 200  # characters of one name, description or journal given to the model
MAX_DOCUMENT_PAYMENTS = 20  # payments and credit notes of one invoice given to the model
_ROW_KEYS = ("number", "type", "partner", "invoice_date", "due_date", "days_overdue", "total", "open_amount", "payment_state")
_HEADER_KEYS = (*_ROW_KEYS, "untaxed", "tax", "currency", "currency_total", "journal")
_LINE_KEYS = ("description", "type", "quantity", "unit_price", "discount", "amount", "taxes")
_PAYMENT_KEYS = ("date", "number", "kind", "amount", "journal")
_STATEMENT_ROW_KEYS = ("date", "number", "description", "debit", "credit", "balance")


def _one_line(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = " ".join(value.split())
    return text if len(text) <= MAX_MODEL_TEXT else text[: MAX_MODEL_TEXT - 1] + "…"


def _pick(record: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: _one_line(record[k]) for k in keys if k in record}


def for_model(metric_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """The part of a tool result that is sent to the model. The figure metrics go as they are (grouped totals); the document tools through
    the whitelist above."""
    if metric_id == "find_invoices":
        return {"metric": metric_id, "rows": [_pick(r, _ROW_KEYS) for r in result["rows"]], "total": result["total"],
                "truncated": result["truncated"], "note": result["note"]}
    if metric_id == "invoice":
        payments, note = result["payments"], result["note"]
        if len(payments) > MAX_DOCUMENT_PAYMENTS:
            note += f" Only the first {MAX_DOCUMENT_PAYMENTS} of {len(payments)} payments are listed here; the open amount includes all of them."
        return {"metric": metric_id, "header": _pick(result["header"], _HEADER_KEYS), "rows": [_pick(r, _LINE_KEYS) for r in result["rows"]],
                "payments": [_pick(p, _PAYMENT_KEYS) for p in payments[:MAX_DOCUMENT_PAYMENTS]], "truncated": result["truncated"], "note": note}
    if metric_id == "statement":
        return {"metric": metric_id, "partner": _one_line(result["partner"]["name"]),
                **{k: result[k] for k in ("kind", "date_from", "date_to", "opening", "debit", "credit", "closing", "truncated", "note")},
                "rows": [_pick(r, _STATEMENT_ROW_KEYS) for r in result["rows"]]}
    return result


def run_metric(mirror: Mirror, metric_id: str, params: dict[str, Any], *, allowed: Collection[str] | None = None) -> dict[str, Any]:
    """`allowed`: the tools offered to the model this turn (the chat passes them, so a tool that was not offered is refused even if the
    model names it); none = every metric (the dashboards)."""
    metric = METRICS.get(metric_id)
    if metric is None or (allowed is not None and metric_id not in allowed):
        names = METRICS if allowed is None else allowed
        raise MetricError(f"unknown metric {metric_id!r}; the metrics are: {', '.join(names)}")
    if not isinstance(params, dict):
        raise MetricError("parameters must be an object")
    extra = set(params) - set(metric.properties)
    if extra:
        raise MetricError(f"unknown parameter(s): {', '.join(sorted(extra))}")
    missing = [k for k in metric.required if params.get(k) in (None, "")]
    if missing:
        raise MetricError(f"missing parameter(s): {', '.join(missing)}")
    return metric.run(mirror, params)
