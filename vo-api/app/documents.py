"""Single invoices and statements (plans/invoices-design.md, demo item 1, written 2026-12-18). The owner and managers find any customer
invoice or vendor bill, open one with its lines and payments, and read a customer's or supplier's statement: on the Invoices screen
(app/routers/invoices.py) and in the chat (the find_invoices, invoice and statement tools in app/chat/metrics.py). Both call these
functions, so a document reads the same in both places.

Read-only: everything comes from the mirror through `Mirror.read`, `Mirror.count` and `Mirror.group` (search_read, search_count and
formatted_read_group, the read methods the source's call guard allows), and every one of them adds "not deleted in the source"
(app/chat/mirror.py live_only). No model is used.

Defaults decided where nothing says (the plan's "Defaults decided" section, 2026-12-18), each one can be changed:
  * posted documents only; drafts and cancelled ones are not shown;
  * amounts in the company currency, from Odoo's *_signed fields turned to their natural sign: an invoice or a bill is positive, a credit
    note or a vendor refund negative (Odoo keeps a bill negative);
  * open = amount_residual != 0, overdue = open and due before today (Asia/Riyadh), paid = amount_residual = 0; a credit note or a vendor
    refund is never overdue (2026-12-18, review): it is money we owe back or are owed back, not a late payment, and the screen calls it
    "credit" (vo-app lib/invoices.ts rowStatus);
  * a line's amount before tax = credit - debit on a customer document, debit - credit on a supplier one (company currency); its unit price
    is Odoo's, in the document's own currency;
  * the statement runs from 1 January of this year to today unless a period is given; its opening is every posted line on the receivable
    (customer) or payable (supplier) accounts before the first day; a customer's balance is debit - credit (positive = they owe us), a
    supplier's credit - debit (positive = we owe them); the partner and its contacts (parent_id = the partner) are counted together, and a
    statement asked for a contact is the statement of its company (Odoo puts the company, not the contact, on the receivable and payable lines);
  * a search by a customer's or supplier's name also finds documents addressed to one of its contacts (the contact's parent's name).

NOT YET PROVEN against the client's data: the read calls and the many2one shape ([id, name]) are from Odoo's documentation, and the payment
chain (receivable or payable line -> account.partial.reconcile -> the other side's line and entry -> account.payment) is checked with fake
rows only. Check one paid invoice and one statement against Odoo on the first real mirror.
"""

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from app.chat.metrics import POSTED_LINE, POSTED_MOVE, _label, _num
from app.chat.mirror import Mirror, live_only
from app.config import get_settings

# The client's books are kept in Saudi riyals. res.company is not copied to the mirror, so the company currency cannot be read: it is
# written here. A document in another currency says so; its amounts are still given in riyals.
COMPANY_CURRENCY = "SAR"

STATUSES = ("all", "open", "overdue", "paid")
ORDERS = ("newest", "oldest_due", "largest_open", "largest_total")
TYPE_NAMES = {"out_invoice": "invoice", "out_refund": "credit_note", "in_invoice": "bill", "in_refund": "refund"}
REFUND_TYPES = ("out_refund", "in_refund")
LINE_TYPES = ("product", "line_section", "line_note")  # Odoo's display_type of the lines a reader sees; tax and payment-term lines are not shown
RECEIVABLE_PAYABLE = ("asset_receivable", "liability_payable")
MAX_MATCHES = 5  # documents named when a number matches several
MAX_PARTNER_MATCHES = 8  # partners named when a name matches several
MAX_PARTNERS = 20  # the statement's picker
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DocumentError(Exception):
    """A bad parameter or a name that matches several records. The message is safe to show on the screen and to give the model."""


class DocumentNotFound(LookupError):
    """No such posted invoice or bill, or no such partner id: 404 on the screen. Its own class, so a KeyError (also a LookupError) from a
    bug is never taken for "not found"."""


@dataclass(frozen=True)
class Kind:
    move_types: tuple[str, ...]
    sign: int  # turns Odoo's *_signed amounts and a line's debit - credit into the natural sign
    account_type: str  # the statement's accounts
    documents: str  # for the notes


KINDS: dict[str, Kind] = {
    "customer": Kind(("out_invoice", "out_refund"), 1, "asset_receivable", "customer invoices and credit notes"),
    "supplier": Kind(("in_invoice", "in_refund"), -1, "liability_payable", "vendor bills and refunds"),
}
INVOICE_TYPES = [*KINDS["customer"].move_types, *KINDS["supplier"].move_types]

MOVE_FIELDS = ["name", "move_type", "partner_id", "invoice_date", "invoice_date_due", "amount_total_signed", "amount_residual_signed",
               "amount_residual", "payment_state", "ref"]
HEADER_FIELDS = [*MOVE_FIELDS, "amount_untaxed_signed", "amount_tax_signed", "amount_total", "currency_id", "journal_id", "narration"]
LINE_FIELDS = ["name", "display_type", "quantity", "price_unit", "discount", "debit", "credit", "tax_ids", "sequence"]
STATEMENT_FIELDS = ["date", "move_id", "name", "debit", "credit"]
PARTNER_FIELDS = ["name", "ref", "city"]
STATEMENT_PARTNER_FIELDS = [*PARTNER_FIELDS, "parent_id", "is_company"]
MAX_PARENT_STEPS = 5  # contact -> company climbs; Odoo's contacts are rarely more than two deep, the cap only stops a loop in bad data


def local_today(now: dt.datetime | None = None) -> dt.date:
    """Today in the office's time zone (VO_SYNC_TZ, Asia/Riyadh), as the screens count it (app/routers/dashboards.py today_local). The chat
    tools and the chat prompt's date use it, so "overdue" means the same day in the chat as on the screen. `now` (aware): tests only."""
    return (now or dt.datetime.now(dt.UTC)).astimezone(ZoneInfo(get_settings().sync_tz)).date()


# ---- parameters ----------------------------------------------------------------------------------------------------------------------

def _choice(value: Any, allowed, key: str, default: str) -> str:
    v = default if value in (None, "") else value
    if v not in allowed:
        raise DocumentError(f"{key} must be one of {', '.join(allowed)}")
    return v


def _day(value: Any, key: str) -> dt.date | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _DATE.match(value):
        raise DocumentError(f"{key} must be YYYY-MM-DD")
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise DocumentError(f"{key} is not a real date") from None


def _period(date_from: Any, date_to: Any) -> tuple[dt.date | None, dt.date | None]:
    start, end = _day(date_from, "date_from"), _day(date_to, "date_to")
    if start and end and start > end:
        raise DocumentError("date_from is after date_to")
    return start, end


def _text(value: Any, key: str, *, min_len: int = 1, max_len: int = 100) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise DocumentError(f"{key} must be text")
    v = value.strip()
    if not v:
        return None
    if not min_len <= len(v) <= max_len:
        raise DocumentError(f"{key} must be {min_len} to {max_len} characters")
    return v


def _whole(value: Any, key: str, low: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < low:
        raise DocumentError(f"{key} must be a whole number of at least {low}")
    return value


# ---- values as Odoo sends them -------------------------------------------------------------------------------------------------------

def _id(value: Any) -> int | None:
    """A many2one as an id: Odoo sends [id, name], an id, or False."""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _ids(value: Any) -> list[int]:
    """A many2many as ids (a list of ids, or of [id, name] pairs)."""
    return [i for i in (_id(v) for v in (value or [])) if i is not None]


def _str(value: Any) -> str | None:
    return None if value in (None, False, "") else str(value)


def _amount(value: Any, sign: int = 1) -> float:
    """Two decimals with the natural sign. `+ 0.0` turns -0.0 (a zero bill times -1) into 0.0, so no "-0.00" reaches a screen."""
    return round(sign * float(value or 0), 2) + 0.0


def _days_overdue(due: str | None, is_open: bool, today: dt.date) -> int | None:
    """Days past the due date of an open document; None when it is paid, not yet due, or has no due date. The caller passes is_open False
    for a credit note or a refund (never overdue)."""
    if not is_open or not due:
        return None
    try:
        days = (today - dt.date.fromisoformat(due[:10])).days
    except ValueError:
        return None
    return days if days > 0 else None


def _row(m: dict[str, Any], today: dt.date) -> dict[str, Any]:
    sign = KINDS["supplier" if m.get("move_type") in KINDS["supplier"].move_types else "customer"].sign
    due = _str(m.get("invoice_date_due"))
    owed = _num(m.get("amount_residual")) != 0 and m.get("move_type") not in REFUND_TYPES  # open money that can be late
    return {"id": m["id"], "number": _str(m.get("name")) or "", "type": TYPE_NAMES.get(m.get("move_type"), str(m.get("move_type"))),
            "partner": _label(m.get("partner_id")) or None, "partner_id": _id(m.get("partner_id")),
            "invoice_date": _str(m.get("invoice_date")), "due_date": due, "days_overdue": _days_overdue(due, owed, today),
            "total": _amount(m.get("amount_total_signed"), sign), "open_amount": _amount(m.get("amount_residual_signed"), sign),
            "payment_state": _str(m.get("payment_state")), "ref": _str(m.get("ref"))}


def _source(model: str, domain: list, fields: list[str], **extra: Any) -> dict[str, Any]:
    """The query as the chat's evidence shows it (vo-app lib/chat.ts sourceText reads model, domain, groupby and aggregates)."""
    return {"model": model, "domain": live_only(model, domain), "groupby": [], "aggregates": [], "fields": list(fields), **extra}


# ---- the list ------------------------------------------------------------------------------------------------------------------------

def _status_filter(status: str, today: dt.date) -> list:
    if status == "open":
        return [["amount_residual", "!=", 0]]
    if status == "overdue":  # invoices and bills only: a credit note or a refund is never overdue
        return [["amount_residual", "!=", 0], ["invoice_date_due", "<", today.isoformat()], ["move_type", "not in", list(REFUND_TYPES)]]
    if status == "paid":
        return [["amount_residual", "=", 0]]
    return []


def _order(order: str, kind: Kind) -> str:
    # Odoo keeps a bill's amounts negative: the largest bill is the most negative one. An id last, so a page never repeats or skips a row.
    big = "desc" if kind.sign > 0 else "asc"
    return {"newest": "invoice_date desc, id desc", "oldest_due": "invoice_date_due asc, id asc",
            "largest_open": f"amount_residual_signed {big}, id desc", "largest_total": f"amount_total_signed {big}, id desc"}[order]


def find_invoices(mirror: Mirror, *, kind: str = "customer", q: str | None = None, number: str | None = None, partner: str | None = None,
                  status: str = "all", date_from: str | None = None, date_to: str | None = None, order: str = "newest", limit: int,
                  offset: int = 0, today: dt.date, partner_ids: list[int] | None = None) -> dict[str, Any]:
    """Posted invoices and credit notes (customer) or bills and refunds (supplier), one row per document. `q` matches the number OR the
    partner's name; `number` and `partner` filter on one of them each. A name matches the partner's own name or, for a document addressed to a
    contact, its company's (parent's) name: a contact's own name is only the person's ("Ahmed"), so "Madar" missed the invoices addressed to
    "Madar, Ahmed" (2026-12-18, review). The period is on the invoice (or bill) date, the date each row shows.
    `partner_ids` (mirror ids, the collections routine's detail, app/routines/collections.py): only documents addressed to one of them; a
    name is not exact enough there ("Madar" also matches "Madar Group"). Not offered to the chat or the screen."""
    k = KINDS[_choice(kind, KINDS, "kind", "customer")]
    status = _choice(status, STATUSES, "status", "all")
    order = _choice(order, ORDERS, "order", "newest")
    q, number = _text(q, "q"), _text(number, "number", max_len=64)
    partner = _text(partner, "partner", min_len=2)
    start, end = _period(date_from, date_to)
    limit, offset = _whole(limit, "limit", 1), _whole(offset, "offset", 0)
    if partner_ids is not None:
        partner_ids = sorted({_whole(i, "partner_ids", 1) for i in partner_ids})
        if not partner_ids:
            raise DocumentError("partner_ids must name at least one partner")

    domain: list = [POSTED_MOVE, ["move_type", "in", list(k.move_types)]]
    if q:
        domain += ["|", "|", ["name", "ilike", q], ["partner_id.name", "ilike", q], ["partner_id.parent_id.name", "ilike", q]]
    if number:
        domain.append(["name", "ilike", number])
    if partner:
        domain += ["|", ["partner_id.name", "ilike", partner], ["partner_id.parent_id.name", "ilike", partner]]
    if partner_ids:
        domain.append(["partner_id", "in", partner_ids])
    domain += _status_filter(status, today)
    if start:
        domain.append(["invoice_date", ">=", start.isoformat()])
    if end:
        domain.append(["invoice_date", "<=", end.isoformat()])
    sort = _order(order, k)
    raw = mirror.read("account.move", domain, MOVE_FIELDS, limit=limit, offset=offset, order=sort)
    # A short page is the end of the list, so its length gives the total without a second call to the mirror (most searches).
    total = offset + len(raw) if (raw and len(raw) < limit) or (not raw and offset == 0) else mirror.count("account.move", domain)
    rows = [_row(m, today) for m in raw]
    note = (f"Posted {k.documents}, company currency ({COMPANY_CURRENCY}): an invoice or a bill is positive, a credit note or a refund "
            f"negative. Open = not fully paid; overdue = an open invoice or bill past its due date on {today.isoformat()} (a credit note or a "
            "refund is never overdue). The period is on the invoice date.")
    if offset + len(rows) < total:
        note += f" {len(rows)} of {total} documents are listed."
    return {"rows": rows, "total": total, "truncated": offset + len(rows) < total, "note": note,
            "source": _source("account.move", domain, MOVE_FIELDS, order=sort, limit=limit, offset=offset)}


# ---- one document --------------------------------------------------------------------------------------------------------------------

def _find_move(mirror: Mirror, id: Any, number: Any) -> tuple[dict[str, Any], list]:
    base: list = [POSTED_MOVE, ["move_type", "in", INVOICE_TYPES]]
    if id is not None:
        domain = [*base, ["id", "=", _whole(id, "id", 1)]]
        found = mirror.read("account.move", domain, HEADER_FIELDS, limit=1)
        if not found:
            raise DocumentNotFound(f"There is no posted invoice, credit note or bill with id {id}.")
        return found[0], domain
    text = _text(number, "number", max_len=64)
    if not text:
        raise DocumentError("number is required: the document number, for example INV/2026/00012")
    # Exact first, then the same letters in any case, then a part of the number: "inv/2026/00001" must find INV/2026/00001, not stop at
    # "several documents" because INV/2026/000010 to INV/2026/000019 contain it too.
    for op in ("=", "=ilike", "ilike"):
        domain = [*base, ["name", op, text]]
        found = mirror.read("account.move", domain, HEADER_FIELDS, limit=MAX_MATCHES + 1, order="invoice_date desc, id desc")
        if len(found) == 1:
            return found[0], domain
        if found:
            named = ", ".join(f"{_str(m.get('name')) or '?'} ({_label(m.get('partner_id')) or 'no partner'})" for m in found[:MAX_MATCHES])
            more = " and more" if len(found) > MAX_MATCHES else ""
            raise DocumentError(f"Several documents match {text!r}: {named}{more}. Give the full number.")
    raise DocumentNotFound(f"There is no posted invoice, credit note or bill numbered {text!r}.")


def _lines(mirror: Mirror, move_id: int, sign: int) -> tuple[list[dict[str, Any]], list]:
    domain = [["move_id", "=", move_id], ["display_type", "in", list(LINE_TYPES)]]
    raw = mirror.read("account.move.line", domain, LINE_FIELDS, order="sequence asc, id asc")
    tax_ids = sorted({i for r in raw for i in _ids(r.get("tax_ids"))})
    names: dict[int, str] = {}
    if tax_ids:
        names = {t["id"]: _str(t.get("name")) or "" for t in mirror.read("account.tax", [["id", "in", tax_ids]], ["name"])}
    out = []
    for r in raw:
        kind = r.get("display_type") or "product"
        if kind != "product":  # a section title or a note: words only
            out.append({"description": _str(r.get("name")) or "", "type": kind, "quantity": None, "unit_price": None, "discount": None,
                        "amount": None, "taxes": ""})
            continue
        out.append({"description": _str(r.get("name")) or "", "type": "product", "quantity": float(r.get("quantity") or 0),
                    "unit_price": float(r.get("price_unit") or 0), "discount": _num(r.get("discount")),
                    "amount": _amount(float(r.get("credit") or 0) - float(r.get("debit") or 0), sign),
                    "taxes": ", ".join(n for n in (names.get(i) for i in _ids(r.get("tax_ids"))) if n)})
    return out, domain


def _payments(mirror: Mirror, move_id: int) -> tuple[list[dict[str, Any]], list]:
    """What was matched to the document: its receivable or payable lines -> the matchings (account.partial.reconcile) where they are the debit
    OR the credit side -> the other side's line and entry -> the payment record of that entry, for its name and journal. The amount is the
    matching's amount (company currency), the part of the document it settled."""
    own = mirror.read("account.move.line", [["move_id", "=", move_id], ["account_id.account_type", "in", list(RECEIVABLE_PAYABLE)]], ["id"])
    mine = {r["id"] for r in own}
    if not mine:
        return [], []
    ids = sorted(mine)
    domain = ["|", ["debit_move_id", "in", ids], ["credit_move_id", "in", ids]]
    pairs = []
    for p in mirror.read("account.partial.reconcile", domain, ["amount", "debit_move_id", "credit_move_id"]):
        debit, credit = _id(p.get("debit_move_id")), _id(p.get("credit_move_id"))
        other = credit if debit in mine else debit
        if other is not None and other not in mine:  # a document matched with itself has nothing to show
            pairs.append((float(p.get("amount") or 0), other))
    if not pairs:
        return [], domain
    others = mirror.read("account.move.line", [["id", "in", sorted({o for _, o in pairs})]], ["move_id"])
    entry_of = {r["id"]: _id(r.get("move_id")) for r in others}
    entry_ids = sorted({e for e in entry_of.values() if e})
    if not entry_ids:  # every other side was deleted in the source
        return [], domain
    entries = {m["id"]: m for m in mirror.read("account.move", [["id", "in", entry_ids]], ["name", "move_type", "date", "journal_id"])}
    payments = mirror.read("account.payment", [["move_id", "in", entry_ids]], ["name", "date", "journal_id", "move_id"])
    paid = {_id(p.get("move_id")): p for p in payments}
    out = []
    for amount, other in pairs:
        entry = entries.get(entry_of.get(other))
        if entry is None:  # the other side, or its entry, was deleted in the source
            continue
        pay = paid.get(entry["id"])
        kind = "payment" if pay else ("credit_note" if entry.get("move_type") in REFUND_TYPES else "entry")
        src = pay or entry
        out.append({"date": _str(src.get("date")) or _str(entry.get("date")), "number": _str(src.get("name")) or _str(entry.get("name")) or "",
                    "kind": kind, "amount": _amount(amount), "journal": _label(src.get("journal_id")) or _label(entry.get("journal_id")) or None})
    out.sort(key=lambda x: (x["date"] or "", x["number"]))
    return out, domain


def get_invoice(mirror: Mirror, *, id: int | None = None, number: str | None = None, today: dt.date) -> dict[str, Any]:
    """One posted invoice, credit note, bill or refund, by id (the screen) or by number (the chat): its header, its lines and what was
    matched to it. By number: the exact number first, then the same letters in any case, then a part of it; several -> DocumentError naming
    up to five. Not there, or not an invoice or bill -> DocumentNotFound."""
    m, domain = _find_move(mirror, id, number)
    supplier = m.get("move_type") in KINDS["supplier"].move_types
    sign = KINDS["supplier" if supplier else "customer"].sign
    currency = _label(m.get("currency_id")) or None
    foreign = currency not in (None, COMPANY_CURRENCY)
    header = {**_row(m, today), "untaxed": _amount(m.get("amount_untaxed_signed"), sign), "tax": _amount(m.get("amount_tax_signed"), sign),
              "currency": currency if foreign else None,
              # the total in the document's own currency, with the natural sign; only when that is not the company's
              "currency_total": _amount(m.get("amount_total"), -1 if m.get("move_type") in REFUND_TYPES else 1) if foreign else None,
              "journal": _label(m.get("journal_id")) or None, "narration": _str(m.get("narration"))}
    lines, lines_domain = _lines(mirror, m["id"], sign)
    payments, matched_domain = _payments(mirror, m["id"])
    note = (f"Company currency ({COMPANY_CURRENCY}). A line's amount is before tax; its unit price is in the document's currency. "
            "Payments are the payments, credit notes and entries matched to this document, each with the part it settled.")
    if foreign:
        note += f" The document itself is in {currency}."
    return {"header": header, "lines": lines, "payments": payments, "note": note,
            "source": _source("account.move", domain, HEADER_FIELDS, lines=live_only("account.move.line", lines_domain),
                              matched=live_only("account.partial.reconcile", matched_domain))}


# ---- partners and the statement ------------------------------------------------------------------------------------------------------

def find_partners(mirror: Mirror, *, q: str, kind: str = "customer", limit: int = MAX_PARTNERS) -> list[dict[str, Any]]:
    """Top-level contacts (no parent) whose name or reference contains `q`, by name. `kind` is checked but does not filter (decided
    2026-12-18): the mirror has no reliable customer or supplier mark (customer_rank and supplier_rank are not copied, app/sync/specs.py),
    so the picker lists every match; a partner with no documents of that kind gets an empty statement."""
    _choice(kind, KINDS, "kind", "customer")
    text = _text(q, "q", min_len=2)
    if not text:
        raise DocumentError("q must be at least 2 characters")
    limit = _whole(limit, "limit", 1)
    domain = [["parent_id", "=", False], "|", ["name", "ilike", text], ["ref", "ilike", text]]
    return [{"id": r["id"], "name": _str(r.get("name")) or "", "ref": _str(r.get("ref")), "city": _str(r.get("city"))}
            for r in mirror.read("res.partner", domain, PARTNER_FIELDS, limit=min(limit, MAX_PARTNERS), order="name asc, id asc")]


def _commercial(mirror: Mirror, who: dict[str, Any]) -> dict[str, Any]:
    """The partner the ledger uses for `who`: Odoo's commercial partner, the first of `who` and its parents that is a company or has no
    parent. Odoo puts it on the receivable and payable lines, so a statement asked for a contact (the invoice page's button sends the
    invoice's own partner, which can be a contact) showed 0 for a customer who owes money (2026-12-18, review). The mirror has no
    commercial_partner_id (app/sync/specs.py), so it is climbed here; a parent deleted in the source stops the climb."""
    seen = {who["id"]}
    for _ in range(MAX_PARENT_STEPS):
        parent = _id(who.get("parent_id"))
        if who.get("is_company") or parent is None or parent in seen:
            break
        found = mirror.read("res.partner", [["id", "=", parent]], STATEMENT_PARTNER_FIELDS, limit=1)
        if not found:
            break
        who = found[0]
        seen.add(who["id"])
    return who


def _statement_partner(mirror: Mirror, partner_id: Any, partner: Any) -> dict[str, Any]:
    if partner_id is not None:
        found = mirror.read("res.partner", [["id", "=", _whole(partner_id, "partner_id", 1)]], STATEMENT_PARTNER_FIELDS, limit=1)
        if not found:
            raise DocumentNotFound(f"There is no customer or supplier with id {partner_id}.")
        return _commercial(mirror, found[0])
    name = _text(partner, "partner", min_len=2)
    if not name:
        raise DocumentError("partner is required: part of the customer's or supplier's name")
    # The whole name in any case first, so "Madar" is not refused because "Madar Group" also contains it.
    for op in ("=ilike", "ilike"):
        found = mirror.read("res.partner", [["parent_id", "=", False], ["name", op, name]], PARTNER_FIELDS, limit=MAX_PARTNER_MATCHES + 1,
                            order="name asc, id asc")
        if len(found) == 1:
            return found[0]
        if found:
            named = ", ".join((_str(p.get("name")) or "?") + (f" ({p['ref']})" if _str(p.get("ref")) else "")
                              for p in found[:MAX_PARTNER_MATCHES])
            more = " and more" if len(found) > MAX_PARTNER_MATCHES else ""
            raise DocumentError(f"Several customers or suppliers match {name!r}: {named}{more}. Use the full name.")
    raise DocumentError(f"No customer or supplier matches {name!r}.")


def _sums(rows: list[dict[str, Any]]) -> tuple[float, float, int]:
    r = rows[0] if rows else {}
    return float(r.get("debit:sum") or 0), float(r.get("credit:sum") or 0), int(r.get("__count") or 0)


def statement(mirror: Mirror, *, partner_id: int | None = None, partner: str | None = None, kind: str = "customer",
              date_from: str | None = None, date_to: str | None = None, limit: int, today: dt.date) -> dict[str, Any]:
    """The statement of one customer (receivable accounts) or supplier (payable accounts): opening, each posted line of the period with a
    running balance, closing. The opening, the period's debit and credit and the closing come from grouped sums over ALL the lines, so
    they are right even when the list is cut at `limit` (oldest lines first; `truncated` and the note say so)."""
    kind = _choice(kind, KINDS, "kind", "customer")
    k = KINDS[kind]
    start, end = _period(date_from, date_to)
    start, end = start or dt.date(today.year, 1, 1), end or today
    if start > end:  # a first day after today, with no last day given
        raise DocumentError(f"date_from is after date_to ({end.isoformat()}, today when not given)")
    limit = _whole(limit, "limit", 1)
    who = _statement_partner(mirror, partner_id, partner)
    contacts = mirror.read("res.partner", [["parent_id", "=", who["id"]]], ["id"])
    ids = [who["id"], *sorted({c["id"] for c in contacts} - {who["id"]})]

    base: list = [POSTED_LINE, ["account_id.account_type", "=", k.account_type], ["partner_id", "in", ids]]
    before = [*base, ["date", "<", start.isoformat()]]
    period = [*base, ["date", ">=", start.isoformat()], ["date", "<=", end.isoformat()]]
    aggs = ["debit:sum", "credit:sum", "__count"]
    o_debit, o_credit, _ = _sums(mirror.group("account.move.line", before, [], aggs))
    debit, credit, count = _sums(mirror.group("account.move.line", period, [], aggs))
    opening = k.sign * (o_debit - o_credit)
    raw = mirror.read("account.move.line", period, STATEMENT_FIELDS, limit=limit + 1, order="date asc, id asc")
    truncated = len(raw) > limit
    balance, rows = opening, []
    for r in raw[:limit]:
        d, c = float(r.get("debit") or 0), float(r.get("credit") or 0)
        balance += k.sign * (d - c)
        rows.append({"date": _str(r.get("date")), "number": _label(r.get("move_id")), "move_id": _id(r.get("move_id")),
                     "description": _str(r.get("name")) or "", "debit": _amount(d), "credit": _amount(c), "balance": _amount(balance)})
    name = _str(who.get("name")) or ""
    if kind == "customer":
        note = (f"Statement of {name} and its contacts: posted lines on the receivable accounts, {start.isoformat()} to {end.isoformat()}, "
                f"company currency ({COMPANY_CURRENCY}). Opening = every line before {start.isoformat()}. Balance = debit minus credit: "
                "positive means the customer owes us, negative means we owe the customer.")
    else:
        note = (f"Statement of {name} and its contacts: posted lines on the payable accounts, {start.isoformat()} to {end.isoformat()}, "
                f"company currency ({COMPANY_CURRENCY}). Opening = every line before {start.isoformat()}. Balance = credit minus debit: "
                "positive means we owe the supplier, negative means the supplier owes us.")
    if truncated:
        of = f" of {count}" if count >= len(raw) else ""  # the grouped count, when the mirror sent one
        note += (f" Only the first {len(rows)}{of} lines are listed, oldest first; the opening, the totals and the closing include every "
                 "line. Start the period later to see the later lines.")
    return {"partner": {"id": who["id"], "name": name, "ref": _str(who.get("ref"))}, "kind": kind,
            "date_from": start.isoformat(), "date_to": end.isoformat(), "opening": _amount(opening),
            "closing": _amount(opening + k.sign * (debit - credit)), "debit": _amount(debit), "credit": _amount(credit),
            "rows": rows, "truncated": truncated, "note": note,
            "source": _source("account.move.line", period, STATEMENT_FIELDS, groupby=[], aggregates=aggs,
                              opening=live_only("account.move.line", before), order="date asc, id asc", limit=limit)}
