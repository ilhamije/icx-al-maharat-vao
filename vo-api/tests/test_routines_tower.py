"""Routines on the control tower (autonomy rows, the "Routines" health line) and on Agent activity (the scheduler node). No network: the
mirror settings are filled in on the settings object only so that routines count as switched on; nothing here reads the mirror."""

import datetime as dt
import uuid

import pytest
from pydantic import SecretStr

from app.activity_logic import EVENT_NODE, NODES, Signals, audit_result, node_states, process_of
from app.config import get_settings
from app.models import AppSetting, AuditEvent, Mission, Schedule, ScheduleRun, utcnow
from app.permissions import Role
from app.routines import HEARTBEAT_KEY
from tests.conftest import PASSWORD, bearer


@pytest.fixture
def routines_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "routines_enabled", True)
    monkeypatch.setattr(s, "sync_mirror_url", "http://mirror.invalid")
    monkeypatch.setattr(s, "sync_mirror_db", "mirror")
    monkeypatch.setattr(s, "sync_mirror_key", SecretStr("not-a-key"))
    assert s.routines_ready


async def headers(make_user, login, role=Role.MANAGEMENT):
    u = await make_user(role)
    return u, bearer(await login(u.email, PASSWORD))


async def a_routine(sm, user, *, kind="briefing", mode="act", state="active") -> int:
    async with sm() as s:
        sch = Schedule(kind=kind, title="t", params={}, weekdays=[0], at_local="07:30", tz="Asia/Riyadh", recipients=[str(user.id)], mode=mode,
                       state=state, created_by=user.id, approved_by=user.id)
        s.add(sch)
        await s.commit()
        return sch.id


async def a_run(sm, sid, state, *, ago=dt.timedelta(hours=1)):
    async with sm() as s:
        s.add(ScheduleRun(id=uuid.uuid4(), schedule_id=sid, slot_at=utcnow() - ago, trigger="scheduled", state=state, counts={},
                          started_at=utcnow() - ago, error_class="MirrorUnavailable" if state == "failed" else None))
        await s.commit()


async def beat(sm, ago=dt.timedelta(seconds=20)):
    async with sm() as s:
        s.add(AppSetting(key=HEARTBEAT_KEY, value={"at": (utcnow() - ago).isoformat()}))
        await s.commit()


async def tower(client, h):
    body = (await client.get("/control-tower", headers=h)).json()
    return {r["action"]: r for r in body["autonomy"]}, {r["key"]: r for r in body["health"]}


# ---- the control tower ---------------------------------------------------------------------------------------------------

async def test_with_routines_on_the_rows_say_act_and_shadow_with_seven_days_of_evidence(client, make_user, login, sessionmaker, routines_on):
    u, h = await headers(make_user, login)
    sid = await a_routine(sessionmaker, u)
    await a_run(sessionmaker, sid, "done")
    await a_run(sessionmaker, sid, "skipped", ago=dt.timedelta(days=2))
    await a_run(sessionmaker, sid, "done", ago=dt.timedelta(days=8))  # outside the window
    async with sessionmaker() as s:
        s.add(Mission(title="Follow up", department="coll", created_by=u.id, source="routine"))
        s.add(Mission(title="By hand", department="coll", created_by=u.id, source="manual"))
        await s.commit()
    rows, _ = await tower(client, h)
    assert rows["run_routines"]["level"] == "act"
    assert {k: v for k, v in rows["run_routines"]["evidence"].items() if k != "since"} == {"done": 1, "skipped": 1, "failed": 0}
    assert rows["routine_missions"]["level"] == "shadow"  # no collections routine in act mode
    assert {k: v for k, v in rows["routine_missions"]["evidence"].items() if k != "since"} == {"made": 1}


async def test_routine_missions_says_act_only_while_an_active_collections_routine_is_in_act_mode(client, make_user, login, sessionmaker,
                                                                                                   routines_on):
    u, h = await headers(make_user, login)
    await a_routine(sessionmaker, u, kind="collections_followup", mode="act", state="paused")
    await a_routine(sessionmaker, u, kind="collections_followup", mode="shadow")
    assert (await tower(client, h))[0]["routine_missions"]["level"] == "shadow"
    await a_routine(sessionmaker, u, kind="collections_followup", mode="act")
    assert (await tower(client, h))[0]["routine_missions"]["level"] == "act"


async def test_the_routines_health_line(client, make_user, login, sessionmaker, routines_on):
    u, h = await headers(make_user, login)
    assert (await tower(client, h))[1]["routines"] == {"key": "routines", "state": "bad", "at": None, "value": 0}  # never beat
    await beat(sessionmaker)
    line = (await tower(client, h))[1]["routines"]
    assert line["state"] == "ok" and line["at"] and line["value"] == 0
    sid = await a_routine(sessionmaker, u)
    await a_run(sessionmaker, sid, "failed", ago=dt.timedelta(hours=2))
    await a_run(sessionmaker, sid, "failed", ago=dt.timedelta(hours=30))  # older than a day: not counted
    line = (await tower(client, h))[1]["routines"]
    assert line["state"] == "warn" and line["value"] == 1
    assert abs(dt.datetime.fromisoformat(line["at"]) - (utcnow() - dt.timedelta(hours=2))) < dt.timedelta(minutes=1)  # the failure


async def test_a_silent_runner_is_bad(client, make_user, login, sessionmaker, routines_on):
    _, h = await headers(make_user, login)
    await beat(sessionmaker, ago=dt.timedelta(minutes=3))
    assert (await tower(client, h))[1]["routines"]["state"] == "bad"


# ---- agent activity ------------------------------------------------------------------------------------------------------

def sig(**kw):
    base = dict(worker_seen=True, worker_alive=True, worker_state="idle", last_run_status="ok", last_run_recent=True,
                freshness="ok", proof_recent=True, open_review=0, counts={})
    base.update(kw)
    return Signals(**base)


def test_the_scheduler_is_a_built_node_lit_only_by_real_signals():
    assert ("scheduler", True) in NODES
    assert node_states(sig())["scheduler"] == "off"  # routines switched off
    on = dict(routines_ready=True, routines_alive=True)
    assert node_states(sig(**on))["scheduler"] == "quiet"
    assert node_states(sig(**on, counts={"scheduler": 2}))["scheduler"] == "ok"
    assert node_states(sig(**on, routine_running=True))["scheduler"] == "running"
    assert node_states(sig(**on, last_routine_failed=True))["scheduler"] == "attention"
    assert node_states(sig(routines_ready=True, routines_alive=False))["scheduler"] == "attention"  # silent


def test_routine_events_belong_to_the_scheduler_and_a_run_carries_its_result():
    names = ("routine_run", "routine_created", "routine_updated", "routine_approved", "routine_paused", "routine_resumed", "routine_cancelled",
             "routine_mode_changed", "routine_run_now")
    assert {EVENT_NODE[n] for n in names} == {"scheduler"} and {process_of(n) for n in names} == {"routine"}
    assert audit_result("routine_run", {"state": "done"}) == "ok"
    assert audit_result("routine_run", {"state": "failed"}) == "failed"
    assert audit_result("routine_run", {"state": "skipped"}) == "info"
    assert audit_result("routine_approved", {"schedule": 1}) == "info"


async def test_the_activity_screen_shows_the_scheduler(client, make_user, login, sessionmaker, routines_on):
    u, h = await headers(make_user, login, Role.ICX_ADMIN)
    sid = await a_routine(sessionmaker, u)
    await beat(sessionmaker)
    await a_run(sessionmaker, sid, "done")
    async with sessionmaker() as s:
        s.add(AuditEvent(event="routine_run", detail={"schedule": sid, "state": "done", "counts": {"delivered": 1}}))
        await s.commit()
    body = (await client.get("/activity", headers=h)).json()
    node = {n["key"]: n for n in body["nodes"]}["scheduler"]
    assert node["built"] is True and node["state"] == "ok" and node["count"] == 1
    (ev,) = [e for e in body["events"] if e["type"] == "routine_run"]
    assert (ev["node"], ev["process"], ev["result"]) == ("scheduler", "routine", "ok")
    assert body["running"] is False  # a routine never animates the sync's edges
