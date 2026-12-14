"""The spend caps and the cost ledger (app/spend.py, app/chat/prices.py). Fake model and fake mirror only: nothing here reaches the network,
Odoo or a paid model."""

import datetime as dt

import pytest
from sqlalchemy import select

from app import spend
from app.chat import agent
from app.chat.llm import FakeLLM
from app.chat.mirror import FakeMirror
from app.chat.prices import DEAREST, PRICES, cost_micros, sar, sar_to_micros
from app.config import get_settings
from app.main import app
from app.models import AuditEvent, CostEntry, SyncRun
from app.permissions import Role
from app.routers.chat import get_llm, get_mirror
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC
SALES = FakeMirror({("account.move", ()): [{"amount_untaxed_signed:sum": 100, "amount_total_signed:sum": 115, "__count": 1}]})


def use(script, mirror=None):
    llm = FakeLLM(script)
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_mirror] = lambda: mirror or SALES
    return llm


def tool(name, args, id="t1"):
    return {"type": "tool_use", "id": id, "name": name, "input": args}


def text(t):
    return {"type": "text", "text": t}


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_llm, None)
    app.dependency_overrides.pop(get_mirror, None)


@pytest.fixture
async def synced(sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(UTC), finished_at=dt.datetime.now(UTC)))
        await s.commit()


async def signed_in(make_user, login, role=Role.MANAGEMENT, email=None):
    u = await make_user(role, email)
    return u, bearer(await login(u.email, PASSWORD))


async def spent_row(sessionmaker, usd, *, at=None, department="bi", user_id=None, model="claude-sonnet-5-5", ok=True):
    async with sessionmaker() as s:
        s.add(CostEntry(at=at or dt.datetime.now(UTC), user_id=user_id, department=department, purpose="chat", model=model, calls=1,
                        input_tokens=0, output_tokens=0, cache_write_tokens=0, cache_read_tokens=0, cost_micros=round(usd * 1_000_000), ok=ok))
        await s.commit()


async def ledger(sessionmaker):
    async with sessionmaker() as s:
        return (await s.execute(select(CostEntry).order_by(CostEntry.id))).scalars().all()


# ---- prices --------------------------------------------------------------------------------------------------------

def test_cost_in_micro_dollars_per_kind_of_token():
    m = "claude-sonnet-5-5"  # $2 in, $10 out, $0.10 cache read, cache write 1.25 x input
    assert cost_micros(m, {"input_tokens": 1_000_000}) == 2_000_000
    assert cost_micros(m, {"output_tokens": 1000}) == 10_000
    assert cost_micros(m, {"cache_read_input_tokens": 1000}) == 100
    assert cost_micros(m, {"cache_creation_input_tokens": 1000}) == 2_500
    assert cost_micros(m, {"input_tokens": 20, "output_tokens": 10}) == 140  # two fake-model calls


def test_rounding_is_up_so_a_cap_is_never_passed_by_rounding():
    assert cost_micros("claude-haiku-5-5", {"input_tokens": 1}) == 1  # 0.1 micro-dollar counts as 1


def test_an_unknown_model_is_priced_as_the_dearest():
    usage = {"input_tokens": 1000, "output_tokens": 1000}
    assert DEAREST is PRICES["claude-fable-5-2"]
    assert cost_micros("some-new-model", usage) == cost_micros("claude-fable-5-2", usage) > cost_micros("claude-opus-5-5", usage)


# ---- local days and months (Asia/Riyadh is UTC+3, no daylight saving) -----------------------------------------------

def test_the_day_turns_at_riyadh_midnight():
    start, end = spend.local_day(dt.datetime(2026, 12, 14, 20, 59, 59, tzinfo=UTC), "Asia/Riyadh")  # 23:59:59 on the 14th in Riyadh
    assert (start, end) == (dt.datetime(2026, 12, 13, 21, tzinfo=UTC), dt.datetime(2026, 12, 14, 21, tzinfo=UTC))
    start, _ = spend.local_day(dt.datetime(2026, 12, 14, 21, 0, 0, tzinfo=UTC), "Asia/Riyadh")  # 00:00 on the 15th
    assert start == dt.datetime(2026, 12, 14, 21, tzinfo=UTC)


def test_the_month_turns_at_riyadh_midnight_on_the_first_and_across_the_year():
    assert spend.local_month(dt.datetime(2026, 11, 30, 21, 0, tzinfo=UTC), "Asia/Riyadh") == (  # already 1 December in Riyadh
        dt.datetime(2026, 11, 30, 21, tzinfo=UTC), dt.datetime(2026, 12, 31, 21, tzinfo=UTC))
    assert spend.local_month(dt.datetime(2026, 12, 31, 21, 30, tzinfo=UTC), "Asia/Riyadh")[0] == dt.datetime(2026, 12, 31, 21, tzinfo=UTC)


def test_riyals_and_micro_dollars_at_the_fixed_rate_and_a_cap_is_never_raised_by_rounding():
    assert sar(1_000_000) == 3.75 and sar(140) == 0.000525 and sar(0) == 0.0
    assert sar_to_micros(3.75) == 1_000_000 and sar_to_micros(225) == 60_000_000 and sar_to_micros(0) == 0
    assert sar_to_micros(0.01) == 2666  # 2666.67 micro-dollars, rounded down
    assert sar_to_micros(-5) == 0


# ---- headroom ------------------------------------------------------------------------------------------------------

NOW = dt.datetime(2026, 12, 14, 9, 0, tzinfo=UTC)  # 12:00 in Riyadh


async def test_room_is_the_smaller_of_the_two_caps(sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 225.0)  # 60 US dollars
    monkeypatch.setattr(s, "spend_office_daily_sar", 37.5)  # 10 US dollars
    async with sessionmaker() as db:
        assert await spend.headroom(db, s, "bi", NOW) == (10_000_000, None)
    await spent_row(sessionmaker, 52.5, at=NOW - dt.timedelta(days=3))  # earlier this month: counts for the month, not for today
    async with sessionmaker() as db:
        assert await spend.headroom(db, s, "bi", NOW) == (7_500_000, None)


async def test_the_department_cap_blocks_until_the_first_of_next_month(sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 18.75)  # 5 US dollars
    monkeypatch.setattr(s, "spend_office_daily_sar", 37.5)
    await spent_row(sessionmaker, 5.0, at=NOW - dt.timedelta(days=2))
    await spent_row(sessionmaker, 9.0, at=NOW - dt.timedelta(days=2), department="care")  # another department does not count
    async with sessionmaker() as db:
        room, block = await spend.headroom(db, s, "bi", NOW)
    assert room == 0 and block == spend.Block("department_monthly", "bi", dt.datetime(2026, 12, 31, 21, tzinfo=UTC))


async def test_the_daily_cap_counts_every_department_and_resets_at_midnight(sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 225.0)
    monkeypatch.setattr(s, "spend_office_daily_sar", 3.75)  # 1 US dollar
    await spent_row(sessionmaker, 0.6, at=NOW - dt.timedelta(hours=1))
    await spent_row(sessionmaker, 0.4, at=NOW - dt.timedelta(hours=2), department="care")
    await spent_row(sessionmaker, 5.0, at=dt.datetime(2026, 12, 13, 20, 59, tzinfo=UTC))  # 23:59 yesterday in Riyadh: not today
    async with sessionmaker() as db:
        room, block = await spend.headroom(db, s, "bi", NOW)
        assert room == 0 and block == spend.Block("office_daily", None, dt.datetime(2026, 12, 14, 21, tzinfo=UTC))
        assert (await spend.headroom(db, s, "bi", dt.datetime(2026, 12, 14, 21, 0, tzinfo=UTC)))[1] is None  # midnight in Riyadh


async def test_when_both_caps_are_reached_the_later_reset_is_named(sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 3.75)
    monkeypatch.setattr(s, "spend_office_daily_sar", 3.75)
    await spent_row(sessionmaker, 1.0, at=NOW)
    async with sessionmaker() as db:
        assert (await spend.headroom(db, s, "bi", NOW))[1].cap == "department_monthly"


async def test_a_department_without_its_own_cap_gets_the_default_and_zero_stops_it(sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "spend_default_monthly_sar", 0.0)
    async with sessionmaker() as db:
        assert (await spend.headroom(db, s, "care", NOW))[1].cap == "department_monthly"


# ---- the agent stops at the cap ------------------------------------------------------------------------------------

async def test_the_agent_stops_before_the_next_paid_call_once_over_budget():
    llm = FakeLLM([[tool("sales", {})], [tool("sales", {}, id="t2")], [text("never reached")]])
    turn = agent.ChatTurn(answer="")
    out = await agent.ask(llm, SALES, "q", [], today="2026-12-14", max_steps=6, turn=turn,
                          over_budget=lambda usage: cost_micros("claude-sonnet-5-5", usage) >= 100)
    assert out is turn and len(llm.calls) == 2  # 70 micros after the first call, 140 after the second: stop
    assert turn.complete is False and turn.stopped == "spend" and turn.usage["input_tokens"] == 20


async def test_the_step_cap_says_so():
    llm = FakeLLM([[tool("sales", {}, id=f"t{i}")] for i in range(3)])
    t = await agent.ask(llm, SALES, "q", [], today="2026-12-14", max_steps=3)
    assert t.stopped == "steps" and not t.complete


# ---- the endpoint ----------------------------------------------------------------------------------------------------

async def test_every_answered_question_writes_one_ledger_row_without_content(client, make_user, login, synced, sessionmaker):
    use([[tool("sales", {})], [text("Total 100.")]])
    u, h = await signed_in(make_user, login)
    r = await client.post("/chat", json={"message": "my secret sales question"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["stopped"] is None
    rows = await ledger(sessionmaker)
    assert len(rows) == 1
    row = rows[0]
    assert (row.user_id, row.department, row.purpose, row.model, row.ok) == (u.id, "bi", "chat", "claude-sonnet-5-5", True)
    assert (row.calls, row.input_tokens, row.output_tokens, row.cost_micros) == (2, 20, 10, 140)
    assert row.ref == f"chat_session:{r.json()['session_id']}"
    assert "secret" not in str([getattr(row, c.name) for c in CostEntry.__table__.columns])


async def test_a_question_that_fails_half_way_still_counts_its_tokens(client, make_user, login, synced, sessionmaker):
    use([[tool("sales", {})]])  # the second model call fails (the fake's script is empty)
    _, h = await signed_in(make_user, login)
    assert (await client.post("/chat", json={"message": "q"}, headers=h)).status_code == 502
    [row] = await ledger(sessionmaker)
    assert row.ok is False and row.calls == 1 and row.cost_micros == 70
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "question_failed"))).scalar_one()
    assert ev.detail["steps"] == 1 and ev.detail["input_tokens"] == 10


@pytest.mark.parametrize("cap", ["department_monthly", "office_daily"])
async def test_a_reached_cap_refuses_before_any_paid_call(client, make_user, login, synced, sessionmaker, monkeypatch, cap):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 3.75 if cap == "department_monthly" else 375.0)
    monkeypatch.setattr(s, "spend_office_daily_sar", 375.0 if cap == "department_monthly" else 3.75)
    await spent_row(sessionmaker, 1.0, department="bi" if cap == "department_monthly" else "care")
    llm = use([[text("should not be asked")]])
    _, h = await signed_in(make_user, login)
    r = await client.post("/chat", json={"message": "q"}, headers=h)
    assert r.status_code == 429
    d = r.json()["detail"]
    assert d["code"] == "spend_cap" and d["cap"] == cap and d["resets_at"]
    assert llm.calls == []  # nothing was paid for
    assert len(await ledger(sessionmaker)) == 1  # only the seeded row: a refusal costs nothing and writes no cost
    async with sessionmaker() as db:
        ev = (await db.execute(select(AuditEvent).where(AuditEvent.event == "spend_cap_hit"))).scalar_one()
    assert ev.detail["cap"] == cap
    st = (await client.get("/chat/status", headers=h)).json()["spend"]
    assert st["blocked"] is True and st["cap"] == cap


async def test_a_question_that_reaches_the_cap_mid_way_stops_and_says_why(client, make_user, login, synced, sessionmaker, monkeypatch):
    monkeypatch.setattr(get_settings(), "spend_office_daily_sar", 0.000375)  # 100 micro-dollars of room
    llm = use([[tool("sales", {})], [tool("sales", {}, id="t2")], [text("never reached")]])
    _, h = await signed_in(make_user, login)
    r = await client.post("/chat", json={"message": "q"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["complete"] is False and r.json()["stopped"] == "spend"
    assert len(llm.calls) == 2
    [row] = await ledger(sessionmaker)
    assert row.ok is False and row.cost_micros == 140
    # the next question is refused before any call
    assert (await client.post("/chat", json={"message": "q"}, headers=h)).status_code == 429


async def test_status_says_not_blocked_when_there_is_room(client, make_user, login, synced):
    _, h = await signed_in(make_user, login, Role.AUDITOR)
    assert (await client.get("/chat/status", headers=h)).json()["spend"] == {"blocked": False, "cap": None, "resets_at": None}


# ---- GET /spend ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("role,code", [(Role.MANAGEMENT, 200), (Role.ICX_ADMIN, 200), (Role.REVIEWER, 403), (Role.AUDITOR, 403)])
async def test_spend_is_for_management_and_the_icx_admin(client, make_user, login, role, code):
    _, h = await signed_in(make_user, login, role)
    assert (await client.get("/spend", headers=h)).status_code == code
    assert (await client.get("/spend")).status_code == 401


async def test_spend_summary_per_department_day_model_and_person(client, make_user, login, sessionmaker, monkeypatch):
    s = get_settings()
    monkeypatch.setitem(s.spend_department_monthly_sar, "bi", 37.5)
    monkeypatch.setattr(s, "spend_default_monthly_sar", 15.0)
    monkeypatch.setattr(s, "spend_office_daily_sar", 18.75)
    u, h = await signed_in(make_user, login)
    now = dt.datetime.now(UTC)
    await spent_row(sessionmaker, 2.5, at=now, user_id=u.id)
    await spent_row(sessionmaker, 1.0, at=now, department="care", model="claude-opus-5-5", ok=False)
    await spent_row(sessionmaker, 9.0, at=now - dt.timedelta(days=62))  # another month: not counted
    body = (await client.get("/spend", headers=h)).json()
    # every amount is in riyals (3.5 US dollars = 13.125 riyals); what Anthropic bills in and the rate are given beside them
    assert body["currency"] == "SAR" and body["billed_in"] == "USD" and body["sar_per_usd"] == 3.75
    assert body["tz"] == "Asia/Riyadh" and body["prices_as_of"] == "2026-11-03"
    assert body["month"]["spent"] == 13.125 and body["month"]["calls"] == 2 and body["month"]["failed"] == 1
    assert body["today"] == {**body["today"], "spent": 13.125, "cap": 18.75, "percent": 70.0, "blocked": False}
    depts = {d["department"]: d for d in body["departments"]}
    assert depts["bi"] == {"department": "bi", "cap": 37.5, "spent": 9.375, "percent": 25.0, "calls": 1, "blocked": False}
    assert depts["care"]["cap"] == 15.0 and depts["care"]["percent"] == 25.0
    assert [m["model"] for m in body["models"]] == ["claude-sonnet-5-5", "claude-opus-5-5"]
    assert body["people"] == [{"user_id": str(u.id), "name": u.full_name, "spent": 9.375, "calls": 1}]
    assert body["days"][-1]["spent"] == 13.125 and all(d["spent"] == 0 for d in body["days"][:-1])
    assert "usd" not in str(body).replace("sar_per_usd", "")  # no dollar amount anywhere
    assert body["days"][0]["date"].endswith("-01")
