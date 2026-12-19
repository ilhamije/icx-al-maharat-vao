"""The collections follow-up routine (app/routines/collections.py; plans/routines-design.md S5, 2026-12-18): the decision per customer, the
missions it makes in act mode and none in shadow, one open follow-up per customer, the contact roll-up, the checks before a run, the mission
routes' side (source "routine", the reopen 409) and migration 0018.

Driven by tick(now) with a fixed clock and a fake mirror that applies the routine's own filters to a few invoices, partners and ledger lines,
so "29 against 31 days" is decided by the routine's domain, not by the test. No network, no model, no Odoo."""

import datetime as dt
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.config import get_settings
from app.control import PAUSE_KEY
from app.db import Base
from app.main import app
from app.models import AppSetting, AuditEvent, InboxItem, Mission, MissionEvent, Schedule, ScheduleRun, SyncRun, User, as_utc
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror
from app.routines import collections
from app.routines.clock import DEFAULT_WEEKDAYS
from app.routines.registry import COLLECTIONS, clean_params
from app.routines.runner import tick
from app.security import hash_password
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC
TODAY = dt.date(2026, 12, 14)  # a Monday
SLOT = dt.datetime(2026, 12, 14, 6, 30, tzinfo=UTC)  # 09:30 in Riyadh
APPROVED = SLOT - dt.timedelta(days=2)
DATA_TIME = SLOT - dt.timedelta(minutes=20)


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)


# ---- the fake books --------------------------------------------------------------------------------------------------------

def _id(v):
    return v[0] if isinstance(v, (list, tuple)) and v else v


def _match(rec: dict, leaf) -> bool:
    assert not isinstance(leaf, str), f"the routine's filters are and-ed leaves only, got {leaf!r}"
    field, op, want = leaf
    if field.endswith("x_source_deleted_at"):  # nothing here is deleted in the source
        return True
    have = _id(rec.get(field, False))
    if op == "=":
        return have == want
    if op == "!=":
        return have != want
    if op == "<":
        return have not in (None, False) and have < want
    if op == "in":
        return have in want
    if op == "not in":
        return have not in want
    raise AssertionError(f"unexpected operator {op!r}")


class Books:
    """A few customers: partners (companies and their contacts), open customer invoices, and the open lines on the receivable account (one
    per invoice, on the partner Odoo puts there, and a credit for a payment not yet matched)."""

    def __init__(self):
        self.partners: list[dict] = []
        self.moves: list[dict] = []
        self.lines: list[dict] = []

    def partner(self, pid: int, name: str, *, parent: int | None = None, company: bool | None = None) -> int:
        self.partners.append({"id": pid, "name": name, "parent_id": [parent, self.name(parent)] if parent else False,
                              "is_company": parent is None if company is None else company, "x_source_id": 5000 + pid})
        return pid

    def name(self, pid: int) -> str:
        return next(p["name"] for p in self.partners if p["id"] == pid)

    def invoice(self, partner: int, days_overdue: int, amount: float, *, line_partner: int | None = None) -> str:
        n = len(self.moves) + 1
        due = (TODAY - dt.timedelta(days=days_overdue)).isoformat()
        number = f"INV/2026/{n:05d}"
        self.moves.append({"id": n, "name": number, "move_type": "out_invoice", "state": "posted", "partner_id": [partner, self.name(partner)],
                           "invoice_date": due, "invoice_date_due": due, "amount_total_signed": amount, "amount_residual_signed": amount,
                           "amount_residual": amount, "payment_state": "not_paid", "ref": False})
        lp = line_partner or partner
        self.lines.append({"id": 100 + n, "parent_state": "posted", "account_id.account_type": "asset_receivable", "reconciled": False,
                           "partner_id": [lp, self.name(lp)], "amount_residual": amount})
        return number

    def unmatched_payment(self, partner: int, amount: float) -> None:
        self.lines.append({"id": 900 + len(self.lines), "parent_state": "posted", "account_id.account_type": "asset_receivable",
                           "reconciled": False, "partner_id": [partner, self.name(partner)], "amount_residual": -amount})

    def _rows(self, model: str, domain: list) -> list[dict]:
        src = {"account.move": self.moves, "account.move.line": self.lines, "res.partner": self.partners}[model]
        return [r for r in src if all(_match(r, leaf) for leaf in domain)]

    def group(self, model, domain, groupby):
        agg = "amount_residual_signed" if model == "account.move" else "amount_residual"
        assert groupby == ("partner_id",), groupby
        out: dict[int, dict] = {}
        for r in self._rows(model, domain):
            o = out.setdefault(_id(r["partner_id"]), {"partner_id": list(r["partner_id"]), f"{agg}:sum": 0.0, "__count": 0})
            o[f"{agg}:sum"] += r[agg]
            o["__count"] += 1
        return list(out.values())

    def read(self, model, domain, fields):
        rows = self._rows(model, domain)
        if model == "account.move":  # the detail asks for the oldest due date first
            rows.sort(key=lambda r: (r["invoice_date_due"], r["id"]))
        return [dict(r) for r in rows]

    def mirror(self) -> FakeMirror:
        return FakeMirror(answer=self.group, answer_read=self.read)


# ---- the office ------------------------------------------------------------------------------------------------------------

@pytest.fixture
def people(make_user):
    async def _make():
        boss = await make_user(Role.MANAGEMENT, email="boss@example.com")  # approves the routine and receives its report
        owner = await make_user(Role.REVIEWER, email="collector@example.com")  # owns the follow-ups
        return boss, owner
    return _make


async def synced(sm):
    async with sm() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=DATA_TIME - dt.timedelta(minutes=5), finished_at=DATA_TIME, proof={"ok": True}))
        await s.commit()


async def a_routine(sm, boss, owner, *, mode="shadow", state="active", recipients=None, at_local="09:30", **params) -> int:
    async with sm() as s:
        sch = Schedule(kind="collections_followup", title="Collections follow-up",
                       params=clean_params(COLLECTIONS, {"owner_id": str(owner.id), **params}), weekdays=list(DEFAULT_WEEKDAYS),
                       at_local=at_local, tz="Asia/Riyadh", recipients=[str(u.id) for u in (recipients or [boss])], mode=mode, state=state,
                       created_by=boss.id, approved_by=boss.id, approved_at=APPROVED, active_since=APPROVED)
        s.add(sch)
        await s.commit()
        return sch.id


async def rows(sm, model, *where, order=None):
    async with sm() as s:
        q = select(model).where(*where)
        return (await s.execute(q.order_by(order) if order is not None else q)).scalars().all()


async def report(sm) -> dict:
    """The payload of the newest delivered report."""
    items = await rows(sm, InboxItem, order=InboxItem.created_at.desc())
    return items[0].payload


def table(payload: dict) -> list[tuple]:
    return [(r["partner"], r["decision"]) for r in payload["rows"]]


async def run_at(sm, books: Books, when=SLOT) -> ScheduleRun:
    await tick(sm, books.mirror, when + dt.timedelta(seconds=10))
    (run,) = await rows(sm, ScheduleRun, ScheduleRun.slot_at == when)
    return run


# ---- the decision per customer -----------------------------------------------------------------------------------------------

async def test_more_than_30_days_counts_29_and_exactly_30_do_not(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner)
    b = Books()
    for pid, name, days in ((1, "Thirty-one", 31), (2, "Thirty", 30), (3, "Twenty-nine", 29)):
        b.partner(pid, name)
        b.invoice(pid, days, 1000)
    run = await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    assert run.state == "done" and table(p) == [("Thirty-one", "would_make")]
    assert p["summary"]["customers_overdue"] == 1
    assert (p["as_of"], p["mode"], p["params"]["overdue_days"]) == ("2026-12-14", "shadow", 30)
    assert dt.datetime.fromisoformat(p["data_time"]) == DATA_TIME


async def test_the_minimum_is_200_sar_and_a_customer_under_it_is_counted_not_listed(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner)
    b = Books()
    b.partner(1, "Exactly 200")
    b.invoice(1, 45, 200)
    b.partner(2, "Just under")
    b.invoice(2, 45, 150)
    b.invoice(2, 60, 49.99)  # 199.99 in all
    await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    assert table(p) == [("Exactly 200", "would_make")]
    assert p["summary"] == {"customers_overdue": 2, "made": 0, "would_make": 1, "already_followed": 0, "unmatched_check": 0, "below_min": 1,
                            "over_cap": 0}


async def test_an_unmatched_payment_of_200_or_more_holds_the_customer(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    b = Books()
    b.partner(1, "Gap 200")
    b.invoice(1, 40, 1000)
    b.unmatched_payment(1, 200)  # balance 800: the overdue invoices exceed it by exactly 200
    b.partner(2, "Gap 199.99")
    b.invoice(2, 40, 1000)
    b.unmatched_payment(2, 199.99)
    await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    assert table(p) == [("Gap 199.99", "made"), ("Gap 200", "unmatched_check")]  # same overdue amount: by name
    held = p["rows"][1]
    assert (held["overdue_sar"], held["balance_sar"], held["mission_id"]) == (1000.0, 800.0, None)
    assert [m.title for m in await rows(sessionmaker, Mission)] == ["Follow up Gap 199.99: 1 invoice over 30 days, 1,000 SAR"]


async def test_at_most_max_missions_the_largest_first_and_the_rest_over_the_cap(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act", max_missions=2)
    b = Books()
    for pid, amount in ((1, 500), (2, 4000), (3, 300), (4, 2500)):
        b.partner(pid, f"Customer {pid}")
        b.invoice(pid, 35, amount)
    run = await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    assert table(p) == [("Customer 2", "made"), ("Customer 4", "made"), ("Customer 1", "over_cap"), ("Customer 3", "over_cap")]
    assert {m.reference for m in await rows(sessionmaker, Mission)} == {"Customer 2", "Customer 4"}
    assert run.counts == {"recipients": 1, "customers_overdue": 4, "made": 2, "would_make": 0, "already_followed": 0, "unmatched_check": 0,
                          "below_min": 0, "over_cap": 2, "delivered": 1}
    assert [r["oldest_number"] for r in p["rows"]] == ["INV/2026/00002", "INV/2026/00004", None, None]  # read only for the chosen ones
    assert [r["oldest_id"] for r in p["rows"]] == [2, 4, None, None]


async def test_the_cap_holds_in_shadow_too(sessionmaker, people):
    """Shadow is the mode of the first real run: its preview must stop at the cap as act would (the test review, 2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, max_missions=2)
    b = Books()
    for pid, amount in ((1, 500), (2, 4000), (3, 300), (4, 2500)):
        b.partner(pid, f"Customer {pid}")
        b.invoice(pid, 35, amount)
    run = await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    assert table(p) == [("Customer 2", "would_make"), ("Customer 4", "would_make"), ("Customer 1", "over_cap"), ("Customer 3", "over_cap")]
    assert (run.counts["would_make"], run.counts["over_cap"], run.counts["made"]) == (2, 2, 0)
    assert await rows(sessionmaker, Mission) == []


@pytest.mark.parametrize("largest", ["already_followed", "unmatched_check"])
async def test_a_held_or_already_followed_customer_does_not_use_the_cap(sessionmaker, people, largest):
    """With a cap of 1, the largest customer already followed (or held for an unmatched payment) must not take the place: otherwise the top
    customers would fill the cap for ever and nobody else would be followed up (the test review, 2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act", max_missions=1)
    b = Books()
    b.partner(1, "Biggest")
    b.invoice(1, 60, 9000)
    if largest == "unmatched_check":
        b.unmatched_payment(1, 5000)
    else:
        await run_at(sessionmaker, b, SLOT - dt.timedelta(days=1))  # yesterday's run opened its follow-up
    b.partner(2, "Next")
    b.invoice(2, 40, 800)
    await run_at(sessionmaker, b)
    assert table(await report(sessionmaker)) == [("Biggest", largest), ("Next", "made")]
    assert sorted(m.reference for m in await rows(sessionmaker, Mission)) == (["Biggest", "Next"] if largest == "already_followed" else ["Next"])


@pytest.mark.parametrize("mode", ["shadow", "act"])
async def test_a_clean_month_delivers_an_empty_report(sessionmaker, people, mode):
    """No customer overdue (or a mirror that answers nothing): the run is done and says so, it does not fail or stay silent."""
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode=mode)
    run = await run_at(sessionmaker, Books())
    assert run.state == "done"
    (item,) = await rows(sessionmaker, InboxItem)
    word = "made" if mode == "act" else "would make"
    assert item.title == f"Collections follow-up 2026-12-14: {word} 0"
    assert item.payload["rows"] == [] and set(item.payload["summary"].values()) == {0} and item.payload["truncated"] is False
    assert await rows(sessionmaker, Mission) == []


async def test_an_arabic_customer_name_goes_through_unchanged(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    b = Books()
    name = "شركة النور للتجارة"
    b.partner(1, name)
    b.invoice(1, 40, 5000)
    run = await run_at(sessionmaker, b)
    assert run.state == "done"
    (m,) = await rows(sessionmaker, Mission)
    assert m.title == f"Follow up {name}: 1 invoice over 30 days, 5,000 SAR" and m.reference == name
    assert m.detail.startswith(f"{name}: 1 invoice more than 30 days overdue on 2026-12-14")
    assert table(await report(sessionmaker)) == [(name, "made")]


async def test_the_reads_ask_odoo_for_the_right_sums_and_the_oldest_invoice_first(sessionmaker, people):
    """The fake books answer whatever aggregates and order are asked, so the calls themselves are checked: the routine must ask for the
    signed open amount of the invoices, the open amount of the ledger lines, and the detail oldest due date first (the test review,
    2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner)
    b = one_customer()
    mirror = b.mirror()
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    groups = {c[0]: (c[2], c[3]) for c in mirror.calls if c[0] != "read" and c[0] != "count"}
    assert groups["account.move"] == (("partner_id",), ("amount_residual_signed:sum", "__count"))
    assert groups["account.move.line"] == (("partner_id",), ("amount_residual:sum", "__count"))
    (detail,) = [c for c in mirror.calls if c[0] == "read" and c[1] == "account.move"]
    assert detail[6] == "invoice_date_due asc, id asc"


async def test_an_invoice_addressed_to_a_contact_counts_for_its_company(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, owner, mode="act")
    b = Books()
    b.partner(10, "Madar")
    b.partner(11, "Madar, Ahmed", parent=10)
    b.partner(12, "Madar, Sara", parent=10)
    b.invoice(11, 31, 500, line_partner=10)  # Odoo puts the company on the receivable line
    b.invoice(10, 40, 300)
    b.invoice(11, 33, 150)  # an older import: the line kept the contact
    b.unmatched_payment(12, 100)  # a contact with no invoice of its own: counted in the balance, as the statement counts it
    await run_at(sessionmaker, b)
    p = await report(sessionmaker)
    (row,) = p["rows"]
    assert (row["partner_id"], row["partner"], row["overdue_sar"], row["invoices"], row["balance_sar"]) == (10, "Madar", 950.0, 3, 850.0)
    assert (row["decision"], row["oldest_number"], row["oldest_due"]) == ("made", "INV/2026/00002", "2026-11-04")
    (m,) = await rows(sessionmaker, Mission)
    assert m.routine_key == f"coll:{sid}:5010" and row["mission_id"] == m.id  # the company's source id, never the contact's
    assert m.title == "Follow up Madar: 3 invoices over 30 days, 950 SAR"


async def test_shadow_makes_no_mission_and_says_what_it_would_make(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner)
    b = Books()
    for pid in (1, 2):
        b.partner(pid, f"Customer {pid}")
        b.invoice(pid, 50, 1000 * pid)
    run = await run_at(sessionmaker, b)
    assert await rows(sessionmaker, Mission) == []
    (item,) = await rows(sessionmaker, InboxItem)
    assert item.title == "Collections follow-up 2026-12-14: would make 2" and item.kind == "collections_followup"
    assert table(item.payload) == [("Customer 2", "would_make"), ("Customer 1", "would_make")]
    assert [r["mission_id"] for r in item.payload["rows"]] == [None, None]
    assert run.counts["would_make"] == 2 and run.counts["made"] == 0


async def test_act_makes_the_missions_in_the_approving_managers_name(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, owner, mode="act")
    b = Books()
    b.partner(1, "Al Noor")
    b.invoice(1, 72, 12000)
    b.invoice(1, 41, 40300)
    b.partner(2, "Madar")
    b.invoice(2, 35, 900.5)
    await run_at(sessionmaker, b)
    made = await rows(sessionmaker, Mission, order=Mission.id)
    assert [(m.title, m.source, m.schedule_id, m.department, m.status) for m in made] == [
        ("Follow up Al Noor: 2 invoices over 30 days, 52,300 SAR", "routine", sid, "coll", "inbox"),
        ("Follow up Madar: 1 invoice over 30 days, 900.50 SAR", "routine", sid, "coll", "inbox")]
    assert {m.created_by for m in made} == {boss.id} and {m.owner_id for m in made} == {owner.id}
    assert [m.routine_key for m in made] == [f"coll:{sid}:5001", f"coll:{sid}:5002"]
    # due in 2 days at 17:00 Riyadh: Wednesday 16 December, 14:00 UTC
    assert {as_utc(m.due_at) for m in made} == {dt.datetime(2026, 12, 16, 14, 0, tzinfo=UTC)}
    text = made[0].detail
    assert "INV/2026/00001, due 2026-10-03, 12,000 SAR open" in text and "Nothing was sent to the customer." in text
    assert f"Made by the routine R-{sid} (Collections follow-up)." in text
    assert "Figures from the copy of Odoo as of 2026-12-14 09:10 (Asia/Riyadh)." in text
    assert {(e.user_id, e.kind) for e in await rows(sessionmaker, MissionEvent)} == {(boss.id, "created")}
    created = [e.detail for e in await rows(sessionmaker, AuditEvent, AuditEvent.event == "mission_created")]
    assert created == [{"mission": m.id, "department": "coll", "source": "routine", "schedule": sid} for m in made]
    p = await report(sessionmaker)
    assert [r["mission_id"] for r in p["rows"]] == [m.id for m in made]
    (item,) = await rows(sessionmaker, InboxItem)
    assert item.title == "Collections follow-up 2026-12-14: made 2"


def test_a_due_date_on_a_friday_moves_to_saturday():
    assert collections.due_at(dt.date(2026, 12, 16), 2, "Asia/Riyadh") == dt.datetime(2026, 12, 19, 14, 0, tzinfo=UTC)  # Wed + 2 = Fri
    assert collections.due_at(dt.date(2026, 12, 17), 2, "Asia/Riyadh") == dt.datetime(2026, 12, 19, 14, 0, tzinfo=UTC)  # Thu + 2 = Sat


def test_a_long_customer_name_is_cut_so_the_title_fits():
    c = collections.Customer(partner_id=1, source_id=1, name="N" * 300, members=[1], overdue_sar=1234.5, invoices=1)
    title = collections.mission_title(c, 30)
    assert len(title) == 200 and title.endswith("…: 1 invoice over 30 days, 1,234.50 SAR")


# ---- one open follow-up per customer ------------------------------------------------------------------------------------------

def one_customer() -> Books:
    b = Books()
    b.partner(1, "Al Noor")
    b.invoice(1, 45, 5000)
    return b


async def test_two_runs_never_make_two_open_follow_ups_and_a_closed_one_makes_room(client, login, sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    b = one_customer()
    await run_at(sessionmaker, b)
    (first,) = await rows(sessionmaker, Mission)
    second_day = await run_at(sessionmaker, b, SLOT + dt.timedelta(days=1))
    assert second_day.counts["made"] == 0 and second_day.counts["already_followed"] == 1
    assert len(await rows(sessionmaker, Mission)) == 1
    p = await report(sessionmaker)
    assert table(p) == [("Al Noor", "already_followed")] and p["rows"][0]["mission_id"] == first.id

    # the owner closes it; the next run opens a new one for the same customer
    h = bearer(await login(owner.email, PASSWORD))
    r = await client.post(f"/missions/{first.id}/move", headers=h, json={"from_status": "inbox", "to_status": "done", "evidence": "Paid on 15 Dec"})
    assert r.status_code == 200, r.text
    await run_at(sessionmaker, b, SLOT + dt.timedelta(days=2))
    newer = (await rows(sessionmaker, Mission, Mission.id != first.id))[0]
    assert newer.routine_key == first.routine_key and newer.closed_at is None

    # reopening the old one now would make two open follow-ups: 409 naming the open one, and nothing changes
    r = await client.post(f"/missions/{first.id}/move", headers=h, json={"from_status": "done", "to_status": "in_progress"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "open_follow_up" and r.json()["detail"]["mission_id"] == newer.id
    again = (await client.get(f"/missions/{first.id}", headers=h)).json()
    assert again["status"] == "done" and [e["kind"] for e in again["events"]] == ["created", "moved"]
    # once the newer one is closed, the old one may be reopened
    await client.post(f"/missions/{newer.id}/move", headers=h, json={"from_status": "inbox", "to_status": "cancelled", "reason": "Duplicate"})
    r = await client.post(f"/missions/{first.id}/move", headers=h, json={"from_status": "done", "to_status": "in_progress"})
    assert r.status_code == 200 and r.json()["status"] == "in_progress"


async def test_a_follow_up_another_run_just_made_is_counted_as_already_followed(sessionmaker, people, monkeypatch):
    """Two runs at the same moment (a scheduled run and Run now): the second one's look for open follow-ups found none, and its INSERT meets
    the unique index of migration 0018. That customer is already followed, the run still finishes, and nothing is made twice."""
    boss, owner = await people()
    await synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, owner, mode="act")
    b = one_customer()
    b.partner(2, "Madar")
    b.invoice(2, 50, 700)
    await run_at(sessionmaker, b)
    al_noor = (await rows(sessionmaker, Mission, Mission.reference == "Al Noor"))[0]
    async with sessionmaker() as s:  # Madar's follow-up is closed, so only Al Noor's is open
        await s.execute(update(Mission).where(Mission.reference == "Madar").values(status="done", closed_at=SLOT))
        await s.commit()
    real = collections._open_missions
    looks = []

    async def blind_first(session, schedule_id):
        looks.append(schedule_id)
        return {} if len(looks) == 1 else await real(session, schedule_id)

    monkeypatch.setattr(collections, "_open_missions", blind_first)
    run = await run_at(sessionmaker, b, SLOT + dt.timedelta(days=1))
    assert looks == [sid, sid]  # the blind look, then the look for the open one after the refused INSERT
    assert run.state == "done" and (run.counts["made"], run.counts["already_followed"]) == (1, 1)
    p = await report(sessionmaker)
    assert {r["partner"]: (r["decision"], r["mission_id"]) for r in p["rows"]}["Al Noor"] == ("already_followed", al_noor.id)
    async with sessionmaker() as s:
        open_keys = (await s.execute(select(Mission.routine_key, func.count()).where(Mission.closed_at.is_(None))
                                     .group_by(Mission.routine_key))).all()
    assert sorted(open_keys) == [(f"coll:{sid}:5001", 1), (f"coll:{sid}:5002", 1)]


# ---- the checks before a run ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", [{"is_active": False}, {"role": Role.AUDITOR.value}, {"role": Role.STAFF.value}])
async def test_an_owner_who_may_no_longer_own_missions_skips_the_run_and_sends_the_routine_back_to_draft(sessionmaker, people, change):
    boss, owner = await people()
    await synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, owner, mode="act")
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == owner.id).values(**change))
        await s.commit()
    b = one_customer()
    mirror = b.mirror()
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "owner_not_allowed")
    (sch,) = await rows(sessionmaker, Schedule, Schedule.id == sid)
    assert (sch.state, sch.approved_by, sch.active_since) == ("draft", None, None)
    assert mirror.calls == [] and await rows(sessionmaker, Mission) == [] and await rows(sessionmaker, InboxItem) == []


async def test_while_the_office_is_paused_nothing_is_made(sessionmaker, people):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    async with sessionmaker() as s:
        s.add(AppSetting(key=PAUSE_KEY, value={"paused": True, "by": "x", "at": SLOT.isoformat()}))
        await s.commit()
    b = one_customer()
    mirror = b.mirror()
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "paused")
    assert mirror.calls == [] and await rows(sessionmaker, Mission) == [] and await rows(sessionmaker, InboxItem) == []


@pytest.mark.parametrize("change, reason, state_after", [
    ("office_paused", "paused", "active"),
    ("routine_cancelled", "not_active", "cancelled"),
    ("approver_off", "approver_not_allowed", "draft"),
    ("owner_off", "owner_not_allowed", "draft"),
])
async def test_a_change_made_while_the_mirror_is_read_stops_the_run_before_any_mission(sessionmaker, people, monkeypatch, change, reason,
                                                                                       state_after):
    """Act mode: the run passed its checks at 09:30:00 and is still reading when the pause is pressed, the routine is cancelled, or the
    approver or the owner is switched off. It makes nothing and delivers nothing (the bug-hunter's review, 2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, owner, mode="act")
    real = collections._open_missions

    async def meanwhile(session, schedule_id):  # called after the reads and the decision, before the missions
        async with sessionmaker() as other:
            if change == "office_paused":
                other.add(AppSetting(key=PAUSE_KEY, value={"paused": True, "by": "x", "at": SLOT.isoformat()}))
            elif change == "routine_cancelled":
                await other.execute(update(Schedule).where(Schedule.id == sid).values(state="cancelled"))
            else:
                who = boss if change == "approver_off" else owner
                await other.execute(update(User).where(User.id == who.id).values(is_active=False))
            await other.commit()
        return await real(session, schedule_id)

    monkeypatch.setattr(collections, "_open_missions", meanwhile)
    run = await run_at(sessionmaker, one_customer())
    assert (run.state, run.reason) == ("skipped", reason)
    assert await rows(sessionmaker, Mission) == [] and await rows(sessionmaker, InboxItem) == []
    assert (await rows(sessionmaker, Schedule, Schedule.id == sid))[0].state == state_after


async def stale(sm):
    """The latest proof failed: the copy of Odoo is not proven equal to it (app/sync/status.py)."""
    async with sm() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=DATA_TIME, finished_at=DATA_TIME + dt.timedelta(minutes=5), proof={"ok": False}))
        await s.commit()


async def test_while_the_copy_of_odoo_is_stale_act_makes_nothing_and_shadow_still_reports(sessionmaker, people):
    """app/sync/status.py: agent writes pause while the latest proof failed. In act mode the run is skipped "data_stale" before any read, so
    nobody is chased for an invoice paid since; a shadow routine still reports, with the data time of the last good proof (the ops-safety
    review, 2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    await stale(sessionmaker)
    acts = await a_routine(sessionmaker, boss, owner, mode="act")
    shadows = await a_routine(sessionmaker, boss, owner)
    b = one_customer()
    mirror = b.mirror()
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    act_run = (await rows(sessionmaker, ScheduleRun, ScheduleRun.schedule_id == acts))[0]
    shadow_run = (await rows(sessionmaker, ScheduleRun, ScheduleRun.schedule_id == shadows))[0]
    assert (act_run.state, act_run.reason) == ("skipped", "data_stale")
    assert shadow_run.state == "done" and shadow_run.counts["would_make"] == 1
    assert await rows(sessionmaker, Mission) == []
    (item,) = await rows(sessionmaker, InboxItem)
    assert item.schedule_id == shadows and dt.datetime.fromisoformat(item.payload["data_time"]) == DATA_TIME
    assert (await rows(sessionmaker, Schedule, Schedule.id == acts))[0].state == "active"  # it runs again once the proof passes


async def test_the_run_reports_on_the_riyadh_date_not_the_utc_one(sessionmaker, people):
    """At 01:00 in Riyadh the slot is 22:00 UTC the day before: the overdue count, the report's date and the due date are those of the Riyadh
    day (the test review, 2026-12-18)."""
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act", at_local="01:00")
    b = Books()
    b.partner(1, "Thirty-one")
    b.invoice(1, 31, 1000)  # 31 days on the 14th, 30 on the 13th
    slot = dt.datetime(2026, 12, 13, 22, 0, tzinfo=UTC)
    run = await run_at(sessionmaker, b, slot)
    assert run.state == "done"
    p = await report(sessionmaker)
    assert p["as_of"] == "2026-12-14" and table(p) == [("Thirty-one", "made")]
    (m,) = await rows(sessionmaker, Mission)
    assert as_utc(m.due_at) == dt.datetime(2026, 12, 16, 14, 0, tzinfo=UTC)  # 16 Dec 17:00 Riyadh


@pytest.mark.parametrize("fails", ["group", "detail"])
async def test_a_mirror_that_is_down_fails_the_run_and_makes_nothing(sessionmaker, people, fails):
    boss, owner = await people()
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    b = one_customer()

    class Down(FakeMirror):
        def group(self, *a, **k):
            if fails == "group":
                raise MirrorUnavailable("HTTP 500 while reading Al Noor's 5,000 SAR")
            return super().group(*a, **k)

        def read(self, model, *a, **k):
            if fails == "detail" and model == "account.move":  # after the decision, before any mission
                raise MirrorUnavailable("HTTP 500")
            return super().read(model, *a, **k)

    await tick(sessionmaker, lambda: Down(answer=b.group, answer_read=b.read), SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class) == ("failed", "MirrorUnavailable")
    assert await rows(sessionmaker, Mission) == [] and await rows(sessionmaker, InboxItem) == []
    (ev,) = await rows(sessionmaker, AuditEvent, AuditEvent.event == "routine_run")
    assert "Al Noor" not in str(ev.detail)


async def test_before_the_first_sync_the_run_fails_as_no_data_without_reading(sessionmaker, people):
    boss, owner = await people()
    await a_routine(sessionmaker, boss, owner)
    b = one_customer()
    mirror = b.mirror()
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class) == ("failed", "NoData") and mirror.calls == []


@pytest.fixture
async def strict_sm():
    """A database that keeps SQLite's transactions as Postgres does: SQLAlchemy's documented recipe for (aio)sqlite (the driver's own BEGIN
    off, ours emitted). With the driver's default, a savepoint opened before any write is the transaction, and its RELEASE commits (Build
    notes S5 #13). One session at a time uses it, so the shared connection is not an issue."""
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine.sync_engine, "connect")
    def _no_driver_begin(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_a_failure_after_the_first_mission_leaves_no_mission(strict_sm, monkeypatch):
    """"No report, no mission": the second mission fails after the first was made in its own savepoint. The run's transaction is rolled back
    (as the runner's block does on any error), and the first mission goes with it (the test review, 2026-12-18)."""
    async with strict_sm() as s:
        boss = User(email="boss@example.com", full_name="Boss", password_hash=hash_password(PASSWORD), role=Role.MANAGEMENT.value)
        owner = User(email="collector@example.com", full_name="Collector", password_hash=hash_password(PASSWORD), role=Role.REVIEWER.value)
        s.add_all([boss, owner])
        await s.commit()
    await synced(strict_sm)
    sid = await a_routine(strict_sm, boss, owner, mode="act")
    b = one_customer()
    b.partner(2, "Madar")
    b.invoice(2, 50, 700)
    real = collections.create_mission
    made = []

    async def second_fails(session, **kw):
        if made:
            raise RuntimeError("the second mission could not be made")
        m = await real(session, **kw)
        made.append(m.id)
        return m

    monkeypatch.setattr(collections, "create_mission", second_fails)
    async with strict_sm() as s:
        sch, approver = await s.get(Schedule, sid), await s.get(User, boss.id)
        with pytest.raises(RuntimeError):
            await collections.follow_up(s, sch, approver, b.mirror(), TODAY)
        assert len(made) == 1
        await s.rollback()
    async with strict_sm() as s:
        assert (await s.execute(select(func.count(Mission.id)))).scalar_one() == 0
        assert (await s.execute(select(func.count(MissionEvent.id)))).scalar_one() == 0


# ---- the routes ---------------------------------------------------------------------------------------------------------------

async def signed_in(make_user, login, role, email):
    u = await make_user(role, email=email)
    return u, bearer(await login(u.email, PASSWORD))


def test_an_empty_value_takes_its_default_and_an_empty_owner_is_refused():
    clean = clean_params(COLLECTIONS, {"owner_id": str(uuid.uuid4()), "overdue_days": None, "max_missions": 3.0})
    assert (clean["overdue_days"], clean["max_missions"]) == (30, 3) and isinstance(clean["max_missions"], int)
    with pytest.raises(ValueError, match="owner_id is required"):
        clean_params(COLLECTIONS, {"owner_id": None})


async def test_setting_one_up_checks_the_owner_and_the_values(client, make_user, login, sessionmaker):
    boss, hb = await signed_in(make_user, login, Role.MANAGEMENT, "boss@example.com")
    owner = await make_user(Role.REVIEWER, email="collector@example.com")
    auditor = await make_user(Role.AUDITOR, email="auditor@example.com")  # sees the board, may not own a mission

    def body(**params):
        return {"kind": "collections_followup", "recipients": [str(boss.id)], "params": params}

    r = await client.post("/schedules", json=body(owner_id=str(auditor.id)), headers=hb)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "owner_not_allowed"}
    assert (await client.post("/schedules", json=body(), headers=hb)).json()["detail"]["code"] == "bad_params"  # no owner
    r = await client.post("/schedules", json=body(owner_id=str(owner.id), max_missions=2.5), headers=hb)
    assert r.json()["detail"] == {"code": "bad_params", "message": "max_missions must be a whole number"}
    r = await client.post("/schedules", json=body(owner_id=str(owner.id), overdue_days=0), headers=hb)
    assert r.json()["detail"] == {"code": "bad_params", "message": "overdue_days must be between 1 and 365"}

    r = await client.post("/schedules", json=body(owner_id=str(owner.id), max_missions=5.0, min_amount_sar=250.5), headers=hb)
    assert r.status_code == 201, r.text
    s = r.json()
    assert (s["state"], s["mode"], s["at_local"]) == ("draft", "shadow", "09:30")  # shadow first
    assert s["params"] == {"overdue_days": 30, "min_amount_sar": 250.5, "unmatched_hold_sar": 200, "max_missions": 5, "due_in_days": 2,
                           "owner_id": str(owner.id)}
    sid = s["id"]
    # a new owner who may not own missions is refused on edit too, and nothing changes
    r = await client.patch(f"/schedules/{sid}", json={"params": {"owner_id": str(auditor.id)}}, headers=hb)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "owner_not_allowed"}
    async with sessionmaker() as ss:
        assert (await ss.get(Schedule, sid)).params["owner_id"] == str(owner.id)
    # the owner switched off before the approval: approve answers 422 with the reason
    async with sessionmaker() as ss:
        await ss.execute(update(User).where(User.id == owner.id).values(is_active=False))
        await ss.commit()
    r = await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "owner_not_allowed"}


async def test_a_manager_switches_it_to_act_and_run_now_makes_the_missions(client, make_user, login, sessionmaker, monkeypatch):
    boss, hb = await signed_in(make_user, login, Role.MANAGEMENT, "boss@example.com")
    owner = await make_user(Role.REVIEWER, email="collector@example.com")
    admin, ha = await signed_in(make_user, login, Role.ICX_ADMIN, "admin@example.com")
    await synced(sessionmaker)
    b = one_customer()
    monkeypatch.setattr(get_settings(), "routines_enabled", True)
    app.dependency_overrides[get_dashboard_mirror] = b.mirror
    monkeypatch.setattr("app.routers.schedules.utcnow", lambda: SLOT + dt.timedelta(hours=1))
    sid = (await client.post("/schedules", json={"kind": "collections_followup", "recipients": [str(boss.id), str(admin.id)],
                                                 "params": {"owner_id": str(owner.id)}}, headers=ha)).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert (await client.post(f"/schedules/{sid}/mode", json={"mode": "act"}, headers=ha)).status_code == 403  # management only
    r = await client.post(f"/schedules/{sid}/mode", json={"mode": "act"}, headers=hb)
    assert r.status_code == 200 and r.json()["mode"] == "act" and r.json()["state"] == "active"

    run = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert run.status_code == 200, run.text
    assert (run.json()["trigger"], run.json()["state"], run.json()["counts"]["made"], run.json()["counts"]["delivered"]) == ("manual", "done", 1, 2)

    # the mission board: source routine, the routine's number, and a person cannot post one
    board = (await client.get("/missions", headers=hb)).json()
    (m,) = board["items"]
    assert (m["source"], m["schedule_id"], m["owner"]["id"]) == ("routine", sid, str(owner.id))
    detail = (await client.get(f"/missions/{m['id']}", headers=hb)).json()
    assert detail["source"] == "routine" and detail["schedule_id"] == sid and detail["created_by"] == boss.full_name
    r = await client.post("/missions", headers=hb, json={"title": "By hand", "department": "coll", "source": "routine"})
    assert r.status_code == 422
    assert (await client.post("/missions", headers=hb, json={"title": "By hand", "department": "coll"})).json()["schedule_id"] is None

    # the delivered report, the same for both recipients
    for h in (hb, ha):
        (item,) = (await client.get("/inbox", headers=h)).json()["items"]
        full = (await client.get(f"/inbox/{item['id']}", headers=h)).json()
        assert item["title"] == "Collections follow-up 2026-12-14: made 1" and full["payload"]["rows"][0]["mission_id"] == m["id"]


async def test_the_control_tower_shows_the_missions_a_routine_made(client, make_user, login, sessionmaker, people, monkeypatch):
    s = get_settings()
    for key, value in (("routines_enabled", True), ("sync_mirror_url", "http://mirror.invalid"), ("sync_mirror_db", "m"),
                       ("sync_mirror_key", SecretStr("not-a-key"))):
        monkeypatch.setattr(s, key, value)
    boss, owner = await people()
    h = bearer(await login(boss.email, PASSWORD))
    await synced(sessionmaker)
    await a_routine(sessionmaker, boss, owner, mode="act")
    shadow = await a_routine(sessionmaker, boss, owner)
    b = one_customer()
    b.partner(2, "Madar")
    b.invoice(2, 50, 700)
    await tick(sessionmaker, b.mirror, SLOT + dt.timedelta(seconds=10))
    body = (await client.get("/control-tower", headers=h)).json()
    row = {r["action"]: r for r in body["autonomy"]}["routine_missions"]
    assert row["level"] == "act" and row["evidence"]["made"] == 2
    assert (await rows(sessionmaker, ScheduleRun, ScheduleRun.schedule_id == shadow))[0].counts["would_make"] == 2  # the shadow one made none


# ---- migrations 0017 and 0018 -----------------------------------------------------------------------------------------------------

def test_migration_0018_keeps_a_routine_mission_as_manual_on_the_way_down(tmp_path):
    """On a throwaway SQLite file, in a separate process (the app's own settings are cached here), with a routine and its mission present.
    Also 0017 (the test review, 2026-12-18): every other database test builds its tables from the models, so here the migrated schema is
    compared with the models (no difference allowed), and the unique keys that make "one run per slot" and "one report per person and run"
    hold are tried on the migrated tables themselves."""
    api = Path(__file__).resolve().parents[1]
    ini = tmp_path / "alembic.ini"
    ini.write_text(f"[alembic]\nscript_location = {api / 'alembic'}\nprepend_sys_path = {api}\n")
    db = tmp_path / "vo.db"
    env = {**os.environ, "VO_DATABASE_URL": f"sqlite+aiosqlite:///{db}"}

    def alembic(*args: str) -> None:
        subprocess.run([sys.executable, "-m", "alembic", "-c", str(ini), *args], cwd=tmp_path, env=env, check=True, capture_output=True)

    def columns() -> set[str]:
        with sqlite3.connect(db) as c:
            return {r[1] for r in c.execute("pragma table_info(missions)")}

    def indexes() -> set[str]:
        with sqlite3.connect(db) as c:
            return {r[0] for r in c.execute("select name from sqlite_master where type = 'index' and tbl_name = 'missions'")}

    def tables() -> set[str]:
        with sqlite3.connect(db) as c:
            return {r[0] for r in c.execute("select name from sqlite_master where type = 'table'")}

    def schema_differences() -> list:
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext
        from sqlalchemy import create_engine

        engine = create_engine(f"sqlite:///{db}")
        try:
            with engine.connect() as conn:
                return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        finally:
            engine.dispose()

    routines = {"schedules", "schedule_runs", "inbox_items"}
    alembic("upgrade", "head")
    assert {"schedule_id", "routine_key"} <= columns() and "ix_missions_open_routine_key" in indexes()
    assert routines <= tables() and schema_differences() == []
    user = uuid.uuid4().hex
    now = "2026-12-14 06:30:00"
    with sqlite3.connect(db) as c:
        c.execute("insert into users (id, email, full_name, password_hash, role, language, theme, is_active, failed_logins, created_at) "
                  "values (?, 'boss@example.com', 'Boss', 'x', 'management', 'en', 'calm', 1, 0, ?)", (user, now))
        c.execute("insert into schedules (id, kind, title, params, weekdays, at_local, tz, recipients, mode, state, created_by, created_at, "
                  "updated_at) values (1, 'collections_followup', 'Collections', '{}', '[0]', '09:30', 'Asia/Riyadh', '[]', 'act', 'active', ?, "
                  "?, ?)", (user, now, now))
        # one run per routine, slot and trigger (uq_schedule_runs_slot); Run now on the same minute is another trigger
        run = ("insert into schedule_runs (id, schedule_id, slot_at, trigger, state, counts, started_at) "
               "values (?, 1, '2026-12-14 06:30:00', ?, 'done', '{}', ?)")
        first = uuid.uuid4().hex
        c.execute(run, (first, "scheduled", now))
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(run, (uuid.uuid4().hex, "scheduled", now))
        c.execute(run, (uuid.uuid4().hex, "manual", now))
        # one delivered report per person and run (uq_inbox_items_user_id_run_id)
        item = ("insert into inbox_items (id, user_id, run_id, schedule_id, kind, title, payload, created_at) "
                "values (?, ?, ?, 1, 'collections_followup', 't', '{}', ?)")
        c.execute(item, (uuid.uuid4().hex, user, first, now))
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(item, (uuid.uuid4().hex, user, first, now))
        mission = ("insert into missions (title, department, status, created_by, source, schedule_id, routine_key, created_at, updated_at, "
                   "closed_at) values ('Follow up', 'coll', ?, ?, 'routine', 1, 'coll:1:5001', ?, ?, ?)")
        c.execute(mission, ("inbox", user, now, now, None))
        with pytest.raises(sqlite3.IntegrityError):  # a second open follow-up for the same customer
            c.execute(mission, ("inbox", user, now, now, None))
        c.execute(mission, ("done", user, now, now, now))  # a closed one with the same key is fine
    alembic("downgrade", "0017")
    assert not {"schedule_id", "routine_key"} & columns() and "ix_missions_open_routine_key" not in indexes()
    with sqlite3.connect(db) as c:
        assert [r[0] for r in c.execute("select source from missions order by id")] == ["manual", "manual"]  # kept, as manual
    alembic("downgrade", "0016")  # the whole item: routines, runs and reports go, the missions stay
    assert not routines & tables()
    with sqlite3.connect(db) as c:
        assert c.execute("select count(*) from missions").fetchone()[0] == 2
    alembic("upgrade", "head")
    assert {"schedule_id", "routine_key"} <= columns() and "ix_missions_open_routine_key" in indexes()
    assert routines <= tables() and schema_differences() == []
