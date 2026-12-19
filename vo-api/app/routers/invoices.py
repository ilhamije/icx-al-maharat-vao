"""Single invoices and statements (plans/invoices-design.md, demo item 1, 2026-12-18). Read-only, no model, no cost. Needs the mirror, like
the dashboards (503 without it). The logic is app/documents.py, shared with the chat's find_invoices, invoice and statement tools.
  GET /invoices: customer invoices and credit notes, or vendor bills and refunds, filtered and paged;
  GET /invoices/{invoice_id}: one document with its lines and the payments and credit notes matched to it;
  GET /partners: top-level customers and suppliers by name or reference, for the statement's picker;
  GET /statements: one customer's or supplier's statement over a period.
Who: view_dashboards (management, reviewer, auditor, ICX admin), the same people as Accounting & collections; not staff.
A bad parameter answers 400 with the reason, a document or partner that is not there (or not a posted invoice or bill) 404, and like the
other mirror screens 409 before the first sync and 502 when the mirror does not answer."""

import asyncio
import datetime as dt
import logging
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import documents as docs
from app.chat.mirror import Mirror, MirrorUnavailable
from app.db import get_session
from app.deps import require
from app.models import User
from app.permissions import Capability
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.sync.status import freshness

log = logging.getLogger("vo.invoices")
router = APIRouter(tags=["invoices"])

MAX_PAGE = 100  # documents per page of the list (default 50)
MAX_STATEMENT_LINES = 500  # lines of a statement on the screen; its opening, totals and closing include every line


class InvoiceRowOut(BaseModel):
    id: int
    number: str
    type: str  # invoice, credit_note, bill, refund
    partner: str | None
    partner_id: int | None
    invoice_date: str | None  # dates as Odoo sends them, YYYY-MM-DD
    due_date: str | None
    days_overdue: int | None  # None when the document is paid, not yet due, or has no due date
    total: float  # company currency, natural sign: an invoice or a bill is positive, a credit note or a refund negative
    open_amount: float
    payment_state: str | None
    ref: str | None


class InvoiceListOut(BaseModel):
    rows: list[InvoiceRowOut]
    total: int
    limit: int
    offset: int
    note: str


class InvoiceHeaderOut(InvoiceRowOut):
    untaxed: float
    tax: float
    currency: str | None  # the document's own currency, only when it is not the company's
    currency_total: float | None  # its total in that currency (natural sign), only then
    journal: str | None
    narration: str | None  # Odoo's terms and notes, an HTML field, as it is


class LineOut(BaseModel):
    description: str
    type: str  # Odoo's display_type: product, line_section or line_note (a section or a note has words only)
    quantity: float | None
    unit_price: float | None  # in the document's currency
    discount: float | None
    amount: float | None  # before tax, company currency, natural sign
    taxes: str  # the tax names, comma separated


class PaymentOut(BaseModel):
    date: str | None
    number: str
    kind: Literal["payment", "credit_note", "entry"]
    amount: float  # the part of the document it settled, company currency
    journal: str | None


class InvoiceOut(BaseModel):
    header: InvoiceHeaderOut
    lines: list[LineOut]
    payments: list[PaymentOut]
    note: str
    source: dict


class PartnerOut(BaseModel):
    id: int
    name: str
    ref: str | None
    city: str | None


class StatementPartnerOut(BaseModel):
    id: int
    name: str
    ref: str | None


class StatementRowOut(BaseModel):
    date: str | None
    number: str
    move_id: int | None
    description: str
    debit: float
    credit: float
    balance: float  # running from the opening


class StatementOut(BaseModel):
    partner: StatementPartnerOut
    kind: Literal["customer", "supplier"]
    date_from: str
    date_to: str
    opening: float
    closing: float
    debit: float
    credit: float
    rows: list[StatementRowOut]
    truncated: bool
    note: str
    source: dict


async def _ready(mirror: Mirror | None, session: AsyncSession) -> Mirror:
    if mirror is None:
        raise HTTPException(503, "Invoices are not switched on: the mirror is not configured")
    if (await freshness(session)).state == "no_data":
        raise HTTPException(409, "There is no data yet: the first sync has not run")
    return mirror


async def _run(fn: Callable[..., Any], mirror: Mirror, **kw: Any) -> Any:
    try:
        # the mirror reader is a blocking HTTP client: a thread keeps the API serving meanwhile
        return await asyncio.to_thread(fn, mirror, **kw)
    except docs.DocumentError as exc:
        raise HTTPException(400, str(exc)) from None
    except docs.DocumentNotFound as exc:
        raise HTTPException(404, str(exc)) from None
    except MirrorUnavailable as exc:
        log.warning("invoices failed: %s", exc)
        raise HTTPException(502, "The documents could not be read right now. Try again in a moment.") from None


@router.get("/invoices", response_model=InvoiceListOut)
async def list_invoices(
    kind: str = Query("customer"),
    q: str | None = Query(None),
    status: str = Query("all"),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    order: str = Query("newest"),
    limit: int = Query(50),
    offset: int = Query(0),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> InvoiceListOut:
    m = await _ready(mirror, session)
    if not 1 <= limit <= MAX_PAGE:
        raise HTTPException(400, f"limit must be from 1 to {MAX_PAGE}")
    if offset < 0:
        raise HTTPException(400, "offset must be 0 or more")
    data = await _run(docs.find_invoices, m, kind=kind, q=q, status=status, date_from=date_from, date_to=date_to, order=order,
                      limit=limit, offset=offset, today=today)
    return InvoiceListOut(rows=data["rows"], total=data["total"], limit=limit, offset=offset, note=data["note"])


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: int,
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> InvoiceOut:
    m = await _ready(mirror, session)
    if invoice_id < 1:
        raise HTTPException(404, "There is no posted invoice, credit note or bill with this id.")
    return InvoiceOut(**await _run(docs.get_invoice, m, id=invoice_id, today=today))


@router.get("/partners", response_model=list[PartnerOut])
async def find_partners(
    q: str | None = Query(None),
    kind: str = Query("customer"),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
) -> list[PartnerOut]:
    m = await _ready(mirror, session)
    return [PartnerOut(**p) for p in await _run(docs.find_partners, m, q=q, kind=kind)]


@router.get("/statements", response_model=StatementOut)
async def get_statement(
    partner_id: int | None = Query(None),
    kind: str = Query("customer"),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    _: User = Depends(require(Capability.VIEW_DASHBOARDS)),
    session: AsyncSession = Depends(get_session),
    mirror: Mirror | None = Depends(get_dashboard_mirror),
    today: dt.date = Depends(today_local),
) -> StatementOut:
    m = await _ready(mirror, session)
    if partner_id is None:
        raise HTTPException(400, "partner_id is required: choose a customer or supplier")
    return StatementOut(**await _run(docs.statement, m, partner_id=partner_id, kind=kind, date_from=date_from, date_to=date_to,
                                     limit=MAX_STATEMENT_LINES, today=today))
