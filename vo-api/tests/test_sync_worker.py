"""The worker tick, "Sync now", the heartbeat and crash recovery. FakeSource and FakeWriter only: no network, no Odoo."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import AppSetting, AuditEvent, SyncRun, utcnow
from app.permissions import Role
from app.sync import runner
from app.sync.schedule import ScheduleConfig
from app.sync.source import FakeSource
from app.sync.worker import HEARTBEAT_KEY, REQUEST_KEY, Heartbeat, recover_orphans, tick
from app.sync.writer import FakeWriter
from tests.conftest import bearer
from tests.test_sync_runner import data

# Run rows are stamped with the database clock, so the tests work from the real "now" and move the clock forward from it.
# The nightly pass is placed 12 hours away from now, so it only matters in the one test that moves the clock to it.
NOON = utcnow()
_AWAY = (NOON + timedelta(hours=12)).astimezone(ZoneInfo("Asia/Riyadh"))
CFG = ScheduleConfig(auto_bootstrap=False, full_at=_AWAY.time().replace(second=0, microsecond=0))


async def runs(sm):
    async with sm() as s:
        return (await s.execute(select(SyncRun).order_by(SyncRun.id))).scalars().all()


async def put(sm, key, value):
    async with sm() as s:
        s.add(AppSetting(key=key, value=value))
        await s.commit()


async def first_load(sm, src, w):
    """The supervised first load an ICX admin asks for."""
    await put(sm, REQUEST_KEY, {"kind": "full", "by": str(uuid.uuid4()), "at": NOON.isoformat()})
    return await tick(sm, src, w, CFG, Heartbeat(sm), now=NOON)


async def test_without_source_settings_it_runs_nothing_and_says_so(sessionmaker):
    hb = Heartbeat(sessionmaker)
    assert await tick(sessionmaker, None, None, CFG, hb, now=NOON) == "unconfigured"
    await hb.beat()
    async with sessionmaker() as s:
        assert (await s.get(AppSetting, HEARTBEAT_KEY)).value["state"] == "unconfigured"
    assert await runs(sessionmaker) == []


async def test_it_never_starts_the_first_load_by_itself(sessionmaker):
    assert await tick(sessionmaker, FakeSource(data()), FakeWriter(), CFG, Heartbeat(sessionmaker), now=NOON) == "nothing due"
    assert await runs(sessionmaker) == []


async def test_a_requested_run_happens_once_records_who_asked_and_consumes_the_request(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    asker = uuid.uuid4()
    await put(sessionmaker, REQUEST_KEY, {"kind": "full", "by": str(asker), "at": NOON.isoformat()})
    res = await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=NOON)
    assert res.status == "ok"
    (run,) = await runs(sessionmaker)
    assert run.kind == "full" and run.triggered_by == asker and run.proof["ok"] is True  # the proof ran too
    async with sessionmaker() as s:
        assert await s.get(AppSetting, REQUEST_KEY) is None
    again = await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=utcnow() + timedelta(minutes=1))
    assert again == "nothing due" and len(await runs(sessionmaker)) == 1


async def test_after_the_first_load_the_light_rhythm_follows(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await first_load(sessionmaker, src, w)
    assert await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=utcnow() + timedelta(minutes=19)) == "nothing due"
    res = await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=utcnow() + timedelta(minutes=21))
    assert res.status == "ok"
    kinds = [r.kind for r in await runs(sessionmaker)]
    assert kinds == ["full", "light"]


async def test_the_nightly_full_pass_runs_with_the_drift_pass_and_the_proof(sessionmaker):
    d = data()
    src, w = FakeSource(d), FakeWriter()
    await first_load(sessionmaker, src, w)
    d["res.partner"] = [p for p in d["res.partner"] if p["id"] != 2]
    night = NOON + timedelta(hours=12, minutes=30)  # half an hour after the nightly time
    res = await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=night)
    last = (await runs(sessionmaker))[-1]
    assert last.kind == "full" and last.status == "ok"
    assert ("res.partner", 2) in w.deleted  # the drift pass saw the deletion
    assert res.counts["res.partner"]["deleted"] == 1 and last.proof["ok"] is True


async def test_the_kill_switch_stops_new_runs(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await put(sessionmaker, "sync", {"enabled": False})
    await put(sessionmaker, REQUEST_KEY, {"kind": "full", "by": str(uuid.uuid4()), "at": NOON.isoformat()})
    hb = Heartbeat(sessionmaker)
    assert await tick(sessionmaker, src, w, CFG, hb, now=NOON) == "disabled" and hb.state == "disabled"
    assert await runs(sessionmaker) == []


async def test_an_old_or_malformed_request_is_dropped_without_a_run(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await put(sessionmaker, REQUEST_KEY, {"kind": "full", "by": None, "at": (NOON - timedelta(hours=7)).isoformat()})
    assert await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=NOON) == "nothing due"
    await put(sessionmaker, REQUEST_KEY, {"kind": "wipe", "at": NOON.isoformat()})
    assert await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=NOON) == "nothing due"
    assert await runs(sessionmaker) == []
    async with sessionmaker() as s:
        assert await s.get(AppSetting, REQUEST_KEY) is None


async def test_a_failed_run_is_retried_after_the_retry_gap_not_at_once(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    w.fail_after = 0  # the mirror is down
    await put(sessionmaker, REQUEST_KEY, {"kind": "full", "by": None, "at": NOON.isoformat()})
    assert (await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=NOON)).status == "failed"
    assert await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=utcnow() + timedelta(minutes=5)) == "nothing due"
    w.fail_after = None
    ok = await tick(sessionmaker, src, w, CFG, Heartbeat(sessionmaker), now=utcnow() + timedelta(minutes=11))
    assert ok.status == "ok"  # after the 10-minute retry gap, well before the 20-minute rhythm
    assert [r.kind for r in await runs(sessionmaker)] == ["full", "full"]  # the load is retried as a full load


# ------------------------------------------------------------------------------------------ crash recovery
async def test_a_run_left_running_by_a_crash_is_marked_failed_when_nobody_else_holds_the_lock(sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="full", status="running"))
        await s.commit()
    assert await recover_orphans(sessionmaker) == 1
    (run,) = await runs(sessionmaker)
    assert run.status == "failed" and "worker stopped" in run.counts["_failure"] and run.finished_at is not None


async def test_recovery_leaves_a_run_alone_while_another_worker_holds_the_lock(sessionmaker):
    async with sessionmaker() as s:
        s.add(SyncRun(kind="full", status="running"))
        await s.commit()
    async with runner.advisory_lock(sessionmaker.kw["bind"]) as held:  # another worker is mid-run (a real lock on Postgres, the set on SQLite)
        assert held
        assert await recover_orphans(sessionmaker) == 0
    assert (await runs(sessionmaker))[0].status == "running"


# ------------------------------------------------------------------------------------------ the API
async def login_as(client, make_user, login, role):
    u = await make_user(role)
    return bearer(await login(u.email))


async def test_sync_now_is_for_the_icx_admin_and_leaves_one_request_for_the_worker(client, make_user, login, sessionmaker):
    reviewer = await login_as(client, make_user, login, Role.REVIEWER)
    assert (await client.post("/sync/now", json={}, headers=reviewer)).status_code == 403
    admin = await login_as(client, make_user, login, Role.ICX_ADMIN)
    r = await client.post("/sync/now", json={"kind": "full"}, headers=admin)
    assert r.status_code == 202 and r.json()["kind"] == "full"
    again = await client.post("/sync/now", json={"kind": "light"}, headers=admin)
    assert again.status_code == 202 and again.json()["kind"] == "full"  # the waiting request, not a second one
    async with sessionmaker() as s:
        row = await s.get(AppSetting, REQUEST_KEY)
        events = [e.event for e in (await s.execute(select(AuditEvent))).scalars()]
    assert row.value["kind"] == "full" and row.value["by"] and events.count("sync_requested") == 1
    status = (await client.get("/sync/status", headers=admin)).json()
    assert status["request"]["kind"] == "full"


async def test_a_light_sync_now_is_refused_until_a_full_load_has_finished(client, make_user, login, sessionmaker):
    admin = await login_as(client, make_user, login, Role.ICX_ADMIN)
    r = await client.post("/sync/now", json={"kind": "light"}, headers=admin)
    assert r.status_code == 409 and "full sync" in r.json()["detail"]
    assert (await client.post("/sync/now", json={"kind": "full"}, headers=admin)).status_code == 202  # a full one is always fine
    async with sessionmaker() as s:
        await s.delete(await s.get(AppSetting, REQUEST_KEY))
        s.add(SyncRun(kind="full", status="ok"))
        await s.commit()
    assert (await client.post("/sync/now", json={"kind": "light"}, headers=admin)).status_code == 202


async def test_sync_now_refuses_bad_kinds_a_switched_off_sync_and_a_run_in_progress(client, make_user, login, sessionmaker):
    admin = await login_as(client, make_user, login, Role.ICX_ADMIN)
    assert (await client.post("/sync/now", json={"kind": "bootstrap"}, headers=admin)).status_code == 422
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="running"))
        await s.commit()
    r = await client.post("/sync/now", json={}, headers=admin)
    assert r.status_code == 409 and "running" in r.json()["detail"]
    async with sessionmaker() as s:
        run = (await s.execute(select(SyncRun))).scalar_one()
        run.status = "ok"
        s.add(AppSetting(key="sync", value={"enabled": False}))
        await s.commit()
    off = await client.post("/sync/now", json={}, headers=admin)
    assert off.status_code == 409 and "off" in off.json()["detail"]


async def test_a_stale_running_row_does_not_block_sync_now_forever(client, make_user, login, sessionmaker):
    admin = await login_as(client, make_user, login, Role.ICX_ADMIN)
    async with sessionmaker() as s:
        s.add(SyncRun(kind="light", status="running", started_at=utcnow() - timedelta(hours=7)))
        await s.commit()
    assert (await client.post("/sync/now", json={"kind": "full"}, headers=admin)).status_code == 202


async def test_status_shows_whether_the_worker_is_alive(client, make_user, login, sessionmaker):
    admin = await login_as(client, make_user, login, Role.ICX_ADMIN)
    none = (await client.get("/sync/status", headers=admin)).json()["worker"]
    assert none == {"seen_at": None, "state": None, "alive": False}
    hb = Heartbeat(sessionmaker)
    hb.state = "running"
    await hb.beat()
    alive = (await client.get("/sync/status", headers=admin)).json()["worker"]
    assert alive["alive"] is True and alive["state"] == "running"
    async with sessionmaker() as s:
        row = await s.get(AppSetting, HEARTBEAT_KEY)
        row.value = {"at": (utcnow() - timedelta(minutes=10)).isoformat(), "state": "idle"}
        await s.commit()
    assert (await client.get("/sync/status", headers=admin)).json()["worker"]["alive"] is False
