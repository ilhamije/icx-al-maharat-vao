"""The collections follow-up (plans/routines-design.md, S5 and "API and data contract", 2026-12-18; plans/close-owner-gap-plan.md S5): every
working morning the office looks at the customers whose invoices are long overdue and opens one follow-up mission per customer, up to a cap,
for the owner named on the routine. Shadow first: until a manager switches the routine to act, it only reports what it would make.

Everything stays inside the office: a report in the app and missions on the board. Nothing is sent to a customer, a rep, WhatsApp or email,
nothing is written to Odoo, and no model is called (no cost).

The decision for each customer, in this order (the form shows each value with its source):
  * overdue more than `overdue_days` (30) days, counted from the due date to the run's date in Riyadh: ops/OPS_commands.md line 12, CMD-04
    ("Who is more than 30 days overdue?", days counted from the due date). Customer invoices only: a credit note is never overdue
    (app/documents.py). Exactly 30 days is not "more than 30";
  * under `min_amount_sar` (200 SAR) overdue: counted in the report, not listed, no mission. Dr. Mohamed, 2026-10-14, said it of payment
    reminders and a customer's TOTAL balance ("any total balance below 200 SAR we don't send them any thing"); applying 200 SAR to the
    amount asked, here the amount overdue, is Ilham's decision of 2026-10-17 (answer B);
  * the part overdue more than `overdue_days` exceeds the customer's whole open receivable balance by `unmatched_hold_sar` (200 SAR) or more:
    a payment is probably waiting to be matched, so "unmatched_check" and no mission (Ilham, 2026-10-17);
  * an open follow-up of THIS routine for the customer exists: "already_followed". The guard is per routine (routine_key carries the
    routine's id): a second collections routine, a new one set up after a cancel, or a mission made by hand or from the chat is not seen
    (a disclosed decision, plans/routines-design.md Build notes, review fixes 2026-12-18);
  * otherwise "made" (act) or "would_make" (shadow), at most `max_missions` (10) a run, the largest overdue amount first (office default,
    2026-12-18); the rest "over_cap". 10 a run, due in 2 days at 17:00 and shadow first are office defaults (the contract, 2026-12-18).

A customer is the top-level partner (Odoo's commercial partner: the first of the partner and its parents that is a company or has no parent),
counted as app/documents.py statement() counts it, so the report's link to the statement shows the same customer. Both grouped reads roll up
to it: an invoice addressed to a contact ("Madar, Ahmed") is the company's, and the company never gets two follow-ups (the critic's review,
2026-12-18). `routine_key` is "coll:<routine id>:<the customer's id in the client's Odoo>" (x_source_id: it survives a rebuilt mirror);
the unique index on open keys (migration 0018) holds it to one open follow-up per customer and routine even when two runs meet.

The SOW's 09:30 collections sweep is addressed to collectors and reps with Nimr approving; collectors and reps are staff here and staff cannot
own missions, so the owner is a named reviewer or manager and the approver holds approve_routines (a deliberate gap, the critic's note).

Reads, all through the mirror's read methods with "not deleted in the source" added (app/chat/mirror.py): one grouped read of the overdue
invoices by partner, the partners and their parents (a few reads, one per level), the contacts of the customers, one grouped read of the open
receivable balance by partner, and for each customer a mission is (or would be) made for, its oldest overdue invoices
(app/documents.py find_invoices).
"""

import asyncio
import datetime as dt
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import documents
from app.chat.metrics import POSTED_LINE, POSTED_MOVE, _label
from app.chat.mirror import Mirror
from app.missions_service import create_mission
from app.models import Mission, Schedule, User
from app.permissions import Capability, Role, capabilities_for
from app.routers.briefing import NoData
from app.routines import RunSkipped
from app.sync.status import freshness

KIND = "collections_followup"
DECISIONS = ("made", "would_make", "already_followed", "unmatched_check", "over_cap")
SUMMARY = ("customers_overdue", "made", "would_make", "already_followed", "unmatched_check", "below_min", "over_cap")
DEPARTMENT = "coll"  # Collections & Credit (app/missions_logic.py Department)
DUE_AT = dt.time(17, 0)  # office default (the contract, 2026-12-18): a mission is due at 17:00 office time
FRIDAY, SATURDAY = 4, 5  # a due date on a Friday moves to Saturday (the contract, 2026-12-18)
PARTNER_FIELDS = ["name", "parent_id", "is_company", "x_source_id"]
DETAIL_INVOICES = 10  # a mission lists its customer's oldest overdue invoices, at most this many; the report gives the oldest one
MAX_LISTED = 500  # rows in one report (office default, 2026-12-18): the summary still counts every customer


@dataclass
class Customer:
    partner_id: int  # the mirror id of the top-level partner: what /invoices/statement?partner_id= takes
    source_id: int | None  # its id in the client's Odoo (x_source_id), for routine_key
    name: str
    members: list[int]  # the partners whose overdue invoices were counted for it (itself and its contacts)
    overdue_sar: float = 0.0
    invoices: int = 0
    balance_sar: float = 0.0


@dataclass
class Row:
    customer: Customer
    key: str
    decision: str
    mission_id: int | None = None
    oldest_id: int | None = None  # the mirror id of the oldest overdue invoice, for /invoices/<id> (an addition to the contract's row)
    oldest_number: str | None = None
    oldest_due: str | None = None
    overdue: list[dict[str, Any]] = field(default_factory=list)  # the oldest invoices over the limit, for the mission's text


def cents(value: Any) -> int:
    """Money compared in whole halalas, so 199.99 against 200 and a gap of exactly 200 are decided the same way on every machine."""
    return round(float(value or 0) * 100)


def money(value: float) -> str:
    """52,300 or 52,300.50: the way the titles and the mission text write an amount."""
    return f"{value:,.0f}" if cents(value) % 100 == 0 else f"{value:,.2f}"


def routine_key(schedule_id: int, c: Customer) -> str:
    """The customer's key for this routine. A partner the mirror has no source id for (not expected: the sync writes it on every record) is
    keyed on its mirror id, marked "m", so it can never take another customer's key."""
    return f"coll:{schedule_id}:{c.source_id}" if c.source_id is not None else f"coll:{schedule_id}:m{c.partner_id}"


# ---- the reads (blocking: run in a thread) ------------------------------------------------------------------------------------------

def overdue_domain(as_of: dt.date, overdue_days: int) -> list:
    """Posted customer invoices still open and due before (as_of - overdue_days): more than `overdue_days` days past due on `as_of`."""
    cutoff = as_of - dt.timedelta(days=overdue_days)
    return [POSTED_MOVE, ["move_type", "in", ["out_invoice"]], ["amount_residual", "!=", 0], ["invoice_date_due", "<", cutoff.isoformat()]]


def balance_domain(partner_ids: list[int]) -> list:
    """The open receivable balance (the receivables metric's lines: posted, unreconciled, on a receivable account) of these partners."""
    return [POSTED_LINE, ["account_id.account_type", "=", "asset_receivable"], ["reconciled", "=", False], ["partner_id", "in", partner_ids]]


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _tops(mirror: Mirror, ids: list[int]) -> tuple[dict[int, int], dict[int, dict[str, Any]]]:
    """Each partner's top-level partner, by the rule of app/documents.py _commercial (a company, or no parent; a parent deleted in the source
    or a loop stops the climb), read one level at a time for all of them at once. Returns (partner -> top, the records read)."""
    known: dict[int, dict[str, Any]] = {}
    frontier = sorted(set(ids))
    for _ in range(documents.MAX_PARENT_STEPS + 1):
        if not frontier:
            break
        found = mirror.read("res.partner", [["id", "in", frontier]], PARTNER_FIELDS)
        known.update({r["id"]: r for r in found})
        frontier = sorted({p for r in found if not r.get("is_company") and (p := documents._id(r.get("parent_id"))) is not None
                           and p not in known})

    def climb(pid: int) -> int:
        who, seen = pid, {pid}
        for _ in range(documents.MAX_PARENT_STEPS):
            r = known.get(who)
            parent = documents._id(r.get("parent_id")) if r is not None else None
            if r is None or r.get("is_company") or parent is None or parent in seen or parent not in known:
                break
            who = parent
            seen.add(who)
        return who

    return {pid: climb(pid) for pid in ids}, known


def read_customers(mirror: Mirror, as_of: dt.date, overdue_days: int) -> list[Customer]:
    """The customers with invoices more than `overdue_days` days overdue on `as_of`, rolled up to the top-level partner, with their open
    receivable balance (rolled up the same way). An invoice without a customer is left out: there is nobody to follow up."""
    overdue: dict[int, tuple[float, int]] = {}
    labels: dict[int, str] = {}
    for r in mirror.group("account.move", overdue_domain(as_of, overdue_days), ["partner_id"], ["amount_residual_signed:sum", "__count"]):
        pid = documents._id(r.get("partner_id"))
        if pid is None:
            continue
        overdue[pid] = (float(r.get("amount_residual_signed:sum") or 0), int(r.get("__count") or 0))
        labels[pid] = _label(r.get("partner_id"))
    if not overdue:
        return []
    tops, known = _tops(mirror, sorted(overdue))
    customers: dict[int, Customer] = {}
    for pid, (amount, count) in overdue.items():
        top = tops[pid]
        rec = known.get(top, {})
        c = customers.setdefault(top, Customer(partner_id=top, source_id=_int(rec.get("x_source_id")),
                                               name=documents._str(rec.get("name")) or labels.get(pid) or f"#{top}", members=[]))
        c.overdue_sar += amount
        c.invoices += count
        c.members.append(pid)
    # Whose balance counts for a customer: its own lines, those of its contacts (as the statement counts them), and those of every partner
    # rolled up to it above. A contact that is a customer of its own (a company under a company) keeps its own lines.
    top_ids = sorted(customers)
    owner_of = {c["id"]: p for c in mirror.read("res.partner", [["parent_id", "in", top_ids]], ["parent_id"])
                if (p := documents._id(c.get("parent_id"))) is not None}
    owner_of.update(tops)
    owner_of.update({t: t for t in top_ids})
    for r in mirror.group("account.move.line", balance_domain(sorted(owner_of)), ["partner_id"], ["amount_residual:sum", "__count"]):
        top = owner_of.get(documents._id(r.get("partner_id")))
        if top in customers:
            customers[top].balance_sar += float(r.get("amount_residual:sum") or 0)
    for c in customers.values():
        c.overdue_sar, c.balance_sar = round(c.overdue_sar, 2) + 0.0, round(c.balance_sar, 2) + 0.0
        c.members.sort()
    return list(customers.values())


def read_detail(mirror: Mirror, rows: list[Row], as_of: dt.date, overdue_days: int) -> None:
    """For each row: its customer's oldest overdue invoices (app/documents.py find_invoices, by partner id), keeping those over the limit;
    the first is the oldest."""
    for row in rows:
        found = documents.find_invoices(mirror, kind="customer", status="overdue", order="oldest_due", limit=DETAIL_INVOICES, today=as_of,
                                        partner_ids=row.customer.members)
        row.overdue = [r for r in found["rows"] if (r.get("days_overdue") or 0) > overdue_days]
        if row.overdue:
            first = row.overdue[0]
            row.oldest_id, row.oldest_number, row.oldest_due = first["id"], first["number"] or None, first["due_date"]


# ---- the decision (pure) -------------------------------------------------------------------------------------------------------------

def decide(customers: list[Customer], *, schedule_id: int, params: dict, mode: str, open_missions: dict[str, int]) -> tuple[list[Row], dict]:
    """The decision for each customer (module docstring), the largest overdue first. Returns the listed rows (every customer at or over the
    minimum) and the summary counts. `open_missions`: routine_key -> the open mission of this routine."""
    summary = {k: 0 for k in SUMMARY}
    summary["customers_overdue"] = len(customers)
    floor, hold, cap = cents(params["min_amount_sar"]), cents(params["unmatched_hold_sar"]), int(params["max_missions"])
    rows: list[Row] = []
    chosen = 0
    for c in sorted(customers, key=lambda c: (-cents(c.overdue_sar), c.name.casefold(), c.partner_id)):
        if cents(c.overdue_sar) < floor:
            summary["below_min"] += 1
            continue
        key = routine_key(schedule_id, c)
        if cents(c.overdue_sar) - cents(c.balance_sar) >= hold:
            decision = "unmatched_check"
        elif key in open_missions:
            decision = "already_followed"
        elif chosen < cap:
            decision = "made" if mode == "act" else "would_make"
            chosen += 1
        else:
            decision = "over_cap"
        summary[decision] += 1
        rows.append(Row(customer=c, key=key, decision=decision, mission_id=open_missions.get(key)))
    return rows, summary


def due_at(as_of: dt.date, due_in_days: int, tz: str) -> dt.datetime:
    """The run's date plus `due_in_days`, at 17:00 office time; a Friday moves to Saturday. In UTC."""
    day = as_of + dt.timedelta(days=due_in_days)
    if day.weekday() == FRIDAY:
        day += dt.timedelta(days=SATURDAY - FRIDAY)
    return dt.datetime.combine(day, DUE_AT, tzinfo=ZoneInfo(tz)).astimezone(dt.UTC)


def mission_title(c: Customer, overdue_days: int) -> str:
    """English for now; the Arabic title is an open item (the contract, 2026-12-18). Fits the mission's 200 characters: a long name is cut."""
    n = c.invoices
    rest = f": {n} invoice{'' if n == 1 else 's'} over {overdue_days} days, {money(c.overdue_sar)} SAR"
    head = "Follow up "
    name = c.name if len(head) + len(c.name) + len(rest) <= 200 else c.name[: 200 - len(head) - len(rest) - 1] + "…"
    return f"{head}{name}{rest}"


def mission_text(row: Row, sch: Schedule, as_of: dt.date, overdue_days: int, data_time: dt.datetime | None) -> str:
    """What the owner reads on the mission: the figures, the oldest invoices, the data time, and that nothing was sent."""
    c = row.customer
    lines = [f"{c.name}: {c.invoices} invoice{'' if c.invoices == 1 else 's'} more than {overdue_days} days overdue on {as_of.isoformat()}, "
             f"{money(c.overdue_sar)} SAR in all. Open receivable balance: {money(c.balance_sar)} SAR."]
    if row.overdue:
        lines.append(f"Oldest first ({len(row.overdue)} of {c.invoices}):" if c.invoices > len(row.overdue) else "Oldest first:")
        lines += [f"- {r['number']}, due {r['due_date']}, {money(r['open_amount'])} SAR open" for r in row.overdue]
    if data_time is not None:
        lines.append(f"Figures from the copy of Odoo as of {data_time.astimezone(ZoneInfo(sch.tz)):%Y-%m-%d %H:%M} ({sch.tz}).")
    else:
        lines.append("Figures from the copy of Odoo; its data time is not proven yet.")
    lines.append(f"Made by the routine R-{sch.id} ({sch.title}). Nothing was sent to the customer.")
    return "\n".join(lines)


# ---- the run -------------------------------------------------------------------------------------------------------------------------

async def owner_problem(session: AsyncSession, sch: Schedule) -> str | None:
    """The kind's own check (app/routines/registry.py Kind.check): the owner must still be an active person who may work missions, at set-up,
    at approve and resume, and before every run (otherwise the routine goes back to draft and the run is skipped "owner_not_allowed")."""
    try:
        # read from the database, not the session's memory: before a run's missions the runner checks the owner again (populate_existing)
        owner = await session.get(User, uuid.UUID(str((sch.params or {}).get("owner_id"))), populate_existing=True)
    except ValueError:
        owner = None
    if owner is None or not owner.is_active or Capability.WORK_MISSIONS not in capabilities_for(Role(owner.role)):
        return "owner_not_allowed"
    return None


async def _open_missions(session: AsyncSession, schedule_id: int) -> dict[str, int]:
    rows = (await session.execute(select(Mission.routine_key, Mission.id).where(
        Mission.schedule_id == schedule_id, Mission.closed_at.is_(None), Mission.routine_key.is_not(None)))).all()
    return {k: i for k, i in rows}


async def follow_up(session: AsyncSession, sch: Schedule, approver: User, mirror: Mirror, as_of: dt.date, *,
                    before_writes: Callable[[], Awaitable[None]] | None = None) -> tuple[str, dict, dict[str, int]]:
    """One run: read, decide, make the missions in act mode (in the run's transaction, so they exist only if the reports are delivered too),
    and the frozen report. Returns (title, payload, counts). Raises NoData before the first sync (without calling the mirror).

    In act mode it opens no mission while the copy of Odoo is "stale" (its latest proof failed: app/sync/status.py, "agent writes must pause"
    in that state): the run is skipped "data_stale" before any read, so nobody is chased for an invoice paid since (the ops-safety review,
    2026-12-18). Shadow still reports, with the data time. `before_writes` (the runner's recheck) is called just before the first mission is
    made: a pause or a cancel pressed while the mirror was read stops the run there."""
    fresh = await freshness(session)
    if fresh.state == "no_data":
        raise NoData
    params, mode = dict(sch.params or {}), sch.mode
    if mode == "act" and fresh.state == "stale":
        raise RunSkipped("data_stale")
    days = int(params["overdue_days"])
    customers = await asyncio.to_thread(read_customers, mirror, as_of, days)
    rows, summary = decide(customers, schedule_id=sch.id, params=params, mode=mode, open_missions=await _open_missions(session, sch.id))
    chosen = [r for r in rows if r.decision in ("made", "would_make")]
    await asyncio.to_thread(read_detail, mirror, chosen, as_of, days)
    if mode == "act":
        if before_writes is not None:
            await before_writes()
        due, owner = due_at(as_of, int(params["due_in_days"]), sch.tz), uuid.UUID(str(params["owner_id"]))
        for row in chosen:
            try:
                async with session.begin_nested():  # a refused INSERT undoes only this mission
                    m = await create_mission(session, actor=approver, title=mission_title(row.customer, days),
                                             detail=mission_text(row, sch, as_of, days, fresh.data_time), department=DEPARTMENT, owner_id=owner,
                                             due_at=due, reference=row.customer.name[:200], evidence_needed=None, source="routine",
                                             schedule_id=sch.id, routine_key=row.key)
                row.mission_id = m.id
            except IntegrityError:
                # another run of this routine opened one for this customer a moment ago (a scheduled run and Run now in the same minute)
                summary["made"] -= 1
                summary["already_followed"] += 1
                row.decision = "already_followed"
                row.mission_id = (await _open_missions(session, sch.id)).get(row.key)
    listed = rows[:MAX_LISTED]
    payload = {
        "kind": KIND, "mode": mode, "params": params, "as_of": as_of.isoformat(),
        "data_time": fresh.data_time.isoformat() if fresh.data_time else None, "summary": summary,
        "rows": [{"partner_id": r.customer.partner_id, "partner": r.customer.name, "overdue_sar": r.customer.overdue_sar,
                  "invoices": r.customer.invoices, "oldest_id": r.oldest_id, "oldest_number": r.oldest_number, "oldest_due": r.oldest_due,
                  "balance_sar": r.customer.balance_sar, "decision": r.decision, "mission_id": r.mission_id} for r in listed],
        "truncated": len(rows) > len(listed),
    }
    main = "made" if mode == "act" else "would_make"
    title = f"Collections follow-up {as_of.isoformat()}: {'made' if mode == 'act' else 'would make'} {summary[main]}"
    return title, payload, dict(summary)
