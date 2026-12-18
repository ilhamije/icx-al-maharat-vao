"""Acceptance & KPIs (SOW section 20). Fake model and fake mirror only: nothing here reaches the network or a paid model."""

import datetime as dt

import pytest
from sqlalchemy import select

from app import kpis, opens
from app.chat.llm import FakeLLM
from app.chat.mirror import FakeMirror
from app.main import app
from app.models import AlertNotice, AuditEvent, DailyOpen, Mission, MissionEvent, SyncError, SyncRun
from app.permissions import Role
from app.routers.chat import get_llm, get_mirror
from tests.conftest import PASSWORD, bearer

UTC = dt.UTC


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_llm, None)
    app.dependency_overrides.pop(get_mirror, None)


async def signed_in(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return u, bearer(await login(u.email, PASSWORD))


async def measures(client, h) -> dict:
    r = await client.get("/kpis", headers=h)
    assert r.status_code == 200
    return {m["key"]: m for m in r.json()["measures"]}


# ---- who may open it -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("role,code", [(Role.MANAGEMENT, 200), (Role.ICX_ADMIN, 200), (Role.REVIEWER, 403), (Role.AUDITOR, 403), (Role.STAFF, 403)])
async def test_the_page_is_for_management_and_the_icx_admin(client, make_user, login, role, code):
    _, h = await signed_in(make_user, login, role)
    assert (await client.get("/kpis", headers=h)).status_code == code


async def test_the_page_needs_a_signed_in_user(client):
    assert (await client.get("/kpis")).status_code == 401


# ---- the eleven measures -------------------------------------------------------------------------------------------------

async def test_the_eleven_measures_come_in_the_scopes_order_and_unbuilt_ones_say_so(client, make_user, login):
    _, h = await signed_in(make_user, login)
    body = (await client.get("/kpis", headers=h)).json()
    assert [m["key"] for m in body["measures"]] == list(kpis.KEYS) and len(kpis.KEYS) == 11
    rows = {m["key"]: m for m in body["measures"]}
    for key in ("permissions", "customer_desk", "drafts", "voice"):
        assert rows[key]["state"] == "not_built"
    assert rows["adoption"]["state"] == "no_data"  # nobody's open is recorded yet: the test client never calls POST /opens
    assert rows["latency"]["state"] == "off"  # the chat is not switched on in tests and nobody asked
    assert rows["accuracy"]["state"] == "off"  # no sync configured, no run
    assert rows["missions"]["state"] == "no_data"
    assert rows["silent_failures"]["state"] == "off"  # the alert path is not switched on in tests
    assert rows["availability"]["data"] == {"uptime": None, "fallback": False}
    assert body["window_days"] == 30 and body["sync_days"] == 7


# ---- answer time ---------------------------------------------------------------------------------------------------------

async def test_a_question_records_its_answer_time_and_the_page_reads_it(client, make_user, login, sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=dt.datetime.now(UTC), finished_at=dt.datetime.now(UTC)))
        await s.commit()
    app.dependency_overrides[get_llm] = lambda: FakeLLM([[{"type": "text", "text": "ok"}]])
    app.dependency_overrides[get_mirror] = lambda: FakeMirror()
    _, h = await signed_in(make_user, login)
    assert (await client.post("/chat", json={"message": "what are our sales this month"}, headers=h)).status_code == 200
    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event == "question_asked"))).scalar_one()
    assert isinstance(ev.detail["ms"], int) and ev.detail["ms"] >= 0
    body = await client.get("/kpis", headers=h)
    lat = {m["key"]: m for m in body.json()["measures"]}["latency"]
    assert lat["state"] == "measured" and lat["data"]["timed"] == 1 and lat["data"]["answered"] == 1 and lat["data"]["p95_ms"] == ev.detail["ms"]
    assert "sales" not in body.text  # counts and durations only, never the question


async def test_answer_time_percentiles_and_buckets(client, make_user, login, sessionmaker):
    now = dt.datetime.now(UTC)
    async with sessionmaker() as s:
        for ms in (2_000, 4_000, 9_000, 30_000, 90_000):
            s.add(AuditEvent(event="question_asked", at=now - dt.timedelta(hours=1), detail={"ms": ms}))
        s.add(AuditEvent(event="question_asked", at=now - dt.timedelta(hours=1), detail={"chars": 5}))  # asked before answers were timed
        s.add(AuditEvent(event="question_failed", at=now - dt.timedelta(hours=1), detail={"ms": 1_000}))  # a failure is not an answer
        s.add(AuditEvent(event="question_asked", at=now - dt.timedelta(days=31), detail={"ms": 999_000}))  # outside the window
        await s.commit()
    _, h = await signed_in(make_user, login)
    d = (await measures(client, h))["latency"]["data"]
    assert d["asked"] == 7 and d["answered"] == 6 and d["failed"] == 1 and d["timed"] == 5
    assert d["p50_ms"] == 9_000 and d["p95_ms"] == 90_000
    assert d["within_10s"] == 3 and d["within_60s"] == 4


def test_percentile_is_the_nearest_rank():
    assert kpis.percentile([], 95) is None
    assert kpis.percentile([5], 50) == 5
    assert kpis.percentile(list(range(1, 101)), 95) == 95
    assert kpis.percentile([10, 1, 7, 3], 50) == 3


# ---- the sync's proof ----------------------------------------------------------------------------------------------------

async def test_green_runs_are_counted_per_local_day(client, make_user, login, sessionmaker):
    now = dt.datetime.now(UTC)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=now - dt.timedelta(minutes=5), proof={"ok": True}))
        s.add(SyncRun(kind="light", status="ok", started_at=now - dt.timedelta(minutes=25), proof={"ok": False}))  # proof failed: red
        s.add(SyncRun(kind="light", status="partial", started_at=now - dt.timedelta(minutes=45), proof={"ok": True}))  # partial: red
        s.add(SyncRun(kind="light", status="ok", started_at=now - dt.timedelta(minutes=65)))  # no proof taken: red
        s.add(SyncRun(kind="light", status="running", started_at=now - dt.timedelta(minutes=1)))  # not finished: not counted
        s.add(SyncRun(kind="full", status="ok", started_at=now - dt.timedelta(days=9), proof={"ok": True}))  # outside the 7 days
        s.add(SyncError(run_id=1, model="account.move", source_id=7, reason="x"))
        s.add(SyncError(run_id=1, model="account.move", source_id=8, reason="x", resolved_at=now))
        await s.commit()
    _, h = await signed_in(make_user, login)
    m = (await measures(client, h))["accuracy"]
    assert m["state"] == "measured"
    d = m["data"]
    assert d["runs"] == 4 and d["green"] == 1 and d["percent"] == 25.0 and d["open_errors"] == 1
    assert len(d["days"]) == 7 and sum(x["runs"] for x in d["days"]) == 4


# ---- missions ------------------------------------------------------------------------------------------------------------

async def test_mission_discipline_on_time_overdue_and_blocked_over_48_hours(client, make_user, login, sessionmaker):
    u, h = await signed_in(make_user, login)
    now = dt.datetime.now(UTC)
    day = dt.timedelta(days=1)

    def mission(**kw):
        return Mission(title="t", department="acct", created_by=u.id, created_at=now - 10 * day, **kw)

    async with sessionmaker() as s:
        s.add(mission(status="done", due_at=now - 2 * day, closed_at=now - 3 * day))  # on time
        s.add(mission(status="done", due_at=now - 5 * day, closed_at=now - 4 * day))  # late
        s.add(mission(status="done", due_at=None, closed_at=now - day))  # no due date: not counted
        s.add(mission(status="cancelled", due_at=now - 2 * day, closed_at=now - day))  # cancelled: not counted
        s.add(mission(status="done", due_at=now - 40 * day, closed_at=now - 35 * day))  # outside the window
        s.add(mission(status="in_progress", due_at=now - day))  # open and overdue
        long = mission(status="waiting", blocked_reason="waiting for the bank", updated_at=now - day)
        short = mission(status="planned", blocked_reason="supplier", updated_at=now - day)
        again = mission(status="planned", blocked_reason="second time", updated_at=now - day)
        s.add_all([long, short, again])
        await s.flush()
        s.add(MissionEvent(mission_id=long.id, user_id=u.id, at=now - 3 * day, kind="blocked", text="a"))
        s.add(MissionEvent(mission_id=long.id, user_id=u.id, at=now - day, kind="blocked", text="new reason, same streak"))
        s.add(MissionEvent(mission_id=short.id, user_id=u.id, at=now - day, kind="blocked", text="b"))
        s.add(MissionEvent(mission_id=again.id, user_id=u.id, at=now - 5 * day, kind="blocked", text="c"))
        s.add(MissionEvent(mission_id=again.id, user_id=u.id, at=now - 4 * day, kind="unblocked"))
        s.add(MissionEvent(mission_id=again.id, user_id=u.id, at=now - day, kind="blocked", text="d"))
        await s.commit()
    m = (await measures(client, h))["missions"]
    assert m["state"] == "measured"
    assert m["data"] == {"closed_with_due": 2, "on_time": 1, "percent": 50.0, "open": 4, "overdue": 1, "blocked": 3, "blocked_48h": 1}


def test_a_blocked_streak_starts_at_the_first_block_after_the_last_unblock():
    t = dt.datetime(2026, 12, 1, tzinfo=UTC)
    ev = lambda i, h, kind: MissionEvent(id=i, mission_id=1, at=t + dt.timedelta(hours=h), kind=kind)  # noqa: E731
    assert kpis.blocked_since([]) is None
    assert kpis.blocked_since([ev(1, 0, "blocked"), ev(2, 5, "blocked")]) == t
    assert kpis.blocked_since([ev(1, 0, "blocked"), ev(2, 5, "unblocked"), ev(3, 9, "blocked")]) == t + dt.timedelta(hours=9)
    assert kpis.blocked_since([ev(1, 0, "blocked"), ev(2, 5, "unblocked")]) is None


# ---- adoption, audit trail, alerts ---------------------------------------------------------------------------------------

async def test_adoption_counts_the_people_who_can_sign_in_not_the_platform(client, make_user, login):
    _, h = await signed_in(make_user, login)
    await make_user(Role.STAFF)
    await make_user(Role.STAFF, email="left@example.com", is_active=False)
    await make_user(Role.ICX_ADMIN)
    d = (await measures(client, h))["adoption"]["data"]
    assert d["accounts"] == {"management": 1, "staff": 1} and d["of"] == 2
    assert all(x["opened"] is None for x in d["days"]) and d["percent"] is None  # nothing recorded yet: no day counts as a day nobody came


async def test_adoption_counts_people_per_day_from_the_first_recorded_day(client, make_user, login, sessionmaker):
    u, h = await signed_in(make_user, login)
    staff = await make_user(Role.STAFF)
    admin = await make_user(Role.ICX_ADMIN)
    gone = await make_user(Role.STAFF, email="left@example.com", is_active=False)
    today = opens.local_day(dt.datetime.now(UTC), "Asia/Riyadh")
    day = dt.timedelta(days=1)
    async with sessionmaker() as s:
        s.add(DailyOpen(user_id=u.id, day=today - 2 * day))  # tracking began two days ago
        s.add(DailyOpen(user_id=u.id, day=today))
        s.add(DailyOpen(user_id=staff.id, day=today))
        s.add(DailyOpen(user_id=admin.id, day=today))  # the platform: not counted
        s.add(DailyOpen(user_id=gone.id, day=today - day))  # switched off since: not counted
        await s.commit()
    m = (await measures(client, h))["adoption"]
    assert m["state"] == "partial"
    d = m["data"]
    assert d["of"] == 2 and d["today"] == 2
    assert [x["opened"] for x in d["days"]] == [None, None, None, None, 1, 0, 2]
    assert d["percent"] == 50.0  # 3 opens of a possible 2 people x 3 tracked days


async def test_the_audit_trail_counts_events_and_says_there_is_no_odoo_write(client, make_user, login):
    _, h = await signed_in(make_user, login)  # the sign-in itself is an audit event
    m = (await measures(client, h))["audit"]
    assert m["state"] == "partial" and m["data"]["odoo_writes"] == 0 and m["data"]["events"] >= 1


async def test_alert_episodes_are_counted_once_per_trouble(client, make_user, login, sessionmaker):
    u, h = await signed_in(make_user, login)
    other = await make_user(Role.ICX_ADMIN)
    async with sessionmaker() as s:
        s.add(AlertNotice(user_id=u.id, key="stale:1", kind="stale", state="sent"))
        s.add(AlertNotice(user_id=other.id, key="stale:1", kind="stale", state="failed"))  # same episode, second person
        s.add(AlertNotice(user_id=u.id, key="worker_silent:9", kind="worker_silent", state="sent"))
        await s.commit()
    d = (await measures(client, h))["silent_failures"]["data"]
    assert d["episodes"] == {"stale": 1, "worker_silent": 1} and d["failed_sends"] == 1 and d["alerts_on"] is False
