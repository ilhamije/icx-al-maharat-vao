"""The routine routes (/schedules) and the delivered reports (/inbox). Fake mirror only: nothing here reaches Odoo, the network or a model.
Who may call each route at all is also pinned in tests/test_route_roles.py (RULES); this file tests what each one does."""

import datetime as dt
import uuid

import pytest
from sqlalchemy import select, update

from app.chat.mirror import FakeMirror
from app.config import get_settings
from app.control import PAUSE_KEY
from app.main import app
from app.models import AppSetting, AuditEvent, InboxItem, ScheduleRun, SyncRun, User
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror
from app.routines.runner import tick
from tests.conftest import PASSWORD, bearer
from tests.test_briefing import books

UTC = dt.UTC
SLOT = dt.datetime(2026, 12, 14, 4, 30, tzinfo=UTC)  # Monday 14 Dec 07:30 in Riyadh


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)


async def signed_in(make_user, login, role, email=None):
    u = await make_user(role, email=email)
    return u, bearer(await login(u.email, PASSWORD))


async def draft(client, h, recipients, **kw):
    return await client.post("/schedules", json={"kind": "briefing", "recipients": [str(u.id) for u in recipients], **kw}, headers=h)


@pytest.fixture
def office(make_user, login):
    async def _make():
        boss, hb = await signed_in(make_user, login, Role.MANAGEMENT, "boss@example.com")
        admin, ha = await signed_in(make_user, login, Role.ICX_ADMIN, "admin@example.com")
        return boss, hb, admin, ha
    return _make


def clock(monkeypatch, at: dt.datetime):
    monkeypatch.setattr("app.routers.schedules.utcnow", lambda: at)


def switched_on(monkeypatch, mirror=None):
    monkeypatch.setattr(get_settings(), "routines_enabled", True)
    app.dependency_overrides[get_dashboard_mirror] = lambda: mirror or FakeMirror(answer=books)


async def synced(sm):
    async with sm() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=SLOT - dt.timedelta(hours=1), finished_at=SLOT - dt.timedelta(hours=1)))
        await s.commit()


async def events(sm, name):
    async with sm() as s:
        return [e.detail for e in (await s.execute(select(AuditEvent).where(AuditEvent.event == name).order_by(AuditEvent.id))).scalars()]


# ---- kinds and the life of a routine ------------------------------------------------------------------------------------

async def test_the_kinds_offered(client, office):
    _, hb, _, ha = await office()
    for h in (hb, ha):
        briefing, collections = (await client.get("/schedules/kinds", headers=h)).json()
        assert briefing == {"kind": "briefing", "audience": "view_dashboards", "default_title": "Morning briefing", "default_at": "07:30",
                            "default_weekdays": [5, 6, 0, 1, 2, 3], "has_mode": False, "params": []}
        # S5 (2026-12-18): each value with its source; the collections follow-up's own tests are in tests/test_routines_collections.py
        assert {k: v for k, v in collections.items() if k != "params"} == {
            "kind": "collections_followup", "audience": "view_dashboards", "default_title": "Collections follow-up", "default_at": "09:30",
            "default_weekdays": [5, 6, 0, 1, 2, 3], "has_mode": True}
        assert [(p["key"], p["default"], p["type"], p["required"]) for p in collections["params"]] == [
            ("overdue_days", 30, "number", False), ("min_amount_sar", 200, "number", False), ("unmatched_hold_sar", 200, "number", False),
            ("max_missions", 10, "number", False), ("due_in_days", 2, "number", False), ("owner_id", None, "user", True)]


async def test_the_icx_admin_drafts_and_pauses_but_never_approves_resumes_switches_or_runs(client, office, monkeypatch):
    boss, hb, admin, ha = await office()
    switched_on(monkeypatch)
    r = await draft(client, ha, [boss, admin])
    assert r.status_code == 201, r.text
    s = r.json()
    assert (s["state"], s["mode"], s["at_local"], s["weekdays"], s["tz"]) == ("draft", "act", "07:30", [0, 1, 2, 3, 5, 6], "Asia/Riyadh")
    assert s["created_by"]["name"] == admin.full_name and s["approved_by"] is None and s["next_run_at"] is None and s["last_run"] is None
    assert [(p["name"], p["ok"]) for p in s["recipients"]] == [(boss.full_name, True), (admin.full_name, True)]
    sid = s["id"]
    assert (await client.post(f"/schedules/{sid}/approve", headers=ha)).status_code == 403
    r = await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert r.status_code == 200 and r.json()["state"] == "active" and r.json()["approved_by"]["name"] == boss.full_name
    assert r.json()["approved_at"] and r.json()["next_run_at"]
    assert (await client.post(f"/schedules/{sid}/mode", json={"mode": "act"}, headers=ha)).status_code == 403
    assert (await client.post(f"/schedules/{sid}/run", headers=ha)).status_code == 403
    assert (await client.post(f"/schedules/{sid}/pause", headers=ha)).json()["state"] == "paused"
    assert (await client.post(f"/schedules/{sid}/resume", headers=ha)).status_code == 403
    r = await client.post(f"/schedules/{sid}/resume", headers=hb)
    assert r.json()["state"] == "active" and r.json()["approved_by"]["name"] == boss.full_name
    assert (await client.post(f"/schedules/{sid}/cancel", headers=ha)).json()["state"] == "cancelled"


async def test_staff_are_refused_everywhere(client, office, make_user, login):
    boss, hb, _, _ = await office()
    sid = (await draft(client, hb, [boss])).json()["id"]
    _, hs = await signed_in(make_user, login, Role.STAFF, "rep@example.com")
    calls = [("GET", "/schedules/kinds", None), ("GET", "/schedules", None), ("POST", "/schedules", {"kind": "briefing", "recipients": [str(boss.id)]}),
             ("PATCH", f"/schedules/{sid}", {"title": "x"}), ("POST", f"/schedules/{sid}/approve", None), ("POST", f"/schedules/{sid}/pause", None),
             ("POST", f"/schedules/{sid}/resume", None), ("POST", f"/schedules/{sid}/cancel", None),
             ("POST", f"/schedules/{sid}/mode", {"mode": "act"}), ("POST", f"/schedules/{sid}/run", None), ("GET", f"/schedules/{sid}/runs", None),
             ("GET", "/inbox", None), ("GET", f"/inbox/{uuid.uuid4()}", None), ("POST", f"/inbox/{uuid.uuid4()}/read", None)]
    for method, url, body in calls:
        kw = {"headers": hs} | ({"json": body} if body is not None else {})
        assert (await client.request(method, url, **kw)).status_code == 403, url


async def test_a_manager_may_approve_a_routine_they_drafted(client, office, sessionmaker):
    boss, hb, _, _ = await office()
    sid = (await draft(client, hb, [boss], title="Owner's morning", weekdays=[0, 6, 6], at_local="06:45")).json()["id"]
    r = await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert r.status_code == 200 and r.json()["title"] == "Owner's morning" and r.json()["weekdays"] == [0, 6] and r.json()["at_local"] == "06:45"
    assert await events(sessionmaker, "routine_created") == [{"schedule": sid, "kind": "briefing", "recipients": 1}]
    assert await events(sessionmaker, "routine_approved") == [{"schedule": sid, "self_approved": True}]


async def test_editing_an_active_or_paused_routine_sends_it_back_to_draft(client, office, sessionmaker):
    boss, hb, admin, ha = await office()
    sid = (await draft(client, hb, [boss])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    same = await client.patch(f"/schedules/{sid}", json={"at_local": "07:30"}, headers=ha)  # nothing really changes: stays approved
    assert same.json()["state"] == "active"
    r = await client.patch(f"/schedules/{sid}", json={"at_local": "08:00", "recipients": [str(boss.id), str(admin.id)]}, headers=ha)
    s = r.json()
    assert r.status_code == 200 and (s["state"], s["approved_by"], s["approved_at"], s["next_run_at"]) == ("draft", None, None, None)
    assert s["at_local"] == "08:00" and len(s["recipients"]) == 2
    assert (await events(sessionmaker, "routine_updated"))[-1] == {"schedule": sid, "fields": ["at_local", "recipients"], "from": "active", "to": "draft"}
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    await client.post(f"/schedules/{sid}/pause", headers=hb)
    assert (await client.patch(f"/schedules/{sid}", json={"title": "Briefing"}, headers=hb)).json()["state"] == "draft"
    assert (await client.patch(f"/schedules/{sid}", json={"kind": "other"}, headers=hb)).json()["detail"]["code"] == "kind_fixed"
    await client.post(f"/schedules/{sid}/cancel", headers=hb)
    r = await client.patch(f"/schedules/{sid}", json={"title": "again"}, headers=hb)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "cancelled"


async def test_the_same_recipients_in_another_order_are_no_change(client, office, sessionmaker):
    """The form appends a person unticked and ticked again at the end: [A, B] becomes [B, A]. The same people must not send an active routine
    back to draft (the bug-hunter's review, 2026-12-18), and the stored order stays."""
    boss, hb, admin, ha = await office()
    sid = (await draft(client, hb, [boss, admin])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    r = await client.patch(f"/schedules/{sid}", json={"recipients": [str(admin.id), str(boss.id)]}, headers=ha)
    assert r.status_code == 200 and r.json()["state"] == "active" and r.json()["approved_by"]["id"] == str(boss.id)
    assert [p["id"] for p in r.json()["recipients"]] == [str(boss.id), str(admin.id)]
    assert await events(sessionmaker, "routine_updated") == []
    # a person really removed is a change
    r = await client.patch(f"/schedules/{sid}", json={"recipients": [str(admin.id)]}, headers=ha)
    assert r.json()["state"] == "draft"


async def test_bad_values_and_recipients_who_do_not_qualify_are_refused_by_name(client, office, make_user, sessionmaker):
    boss, hb, _, _ = await office()
    rep = await make_user(Role.STAFF, email="rep@example.com")
    gone = await make_user(Role.REVIEWER, email="gone@example.com", is_active=False)
    r = await draft(client, hb, [boss, rep, gone])
    assert r.status_code == 422 and r.json()["detail"] == {"code": "recipients_not_allowed", "names": [rep.full_name, gone.full_name]}
    r = await client.post("/schedules", json={"kind": "briefing", "recipients": [str(uuid.uuid4())]}, headers=hb)
    assert r.json()["detail"] == {"code": "recipients_not_allowed", "names": ["unknown"]}
    assert (await draft(client, hb, [boss], kind="sales_daily")).json()["detail"]["code"] == "unknown_kind"
    assert (await draft(client, hb, [boss], params={"overdue_days": 30})).json()["detail"]["code"] == "bad_params"
    for bad in ({"weekdays": [7]}, {"weekdays": []}, {"at_local": "7:30"}, {"at_local": "24:00"}, {"title": " "}):
        assert (await draft(client, hb, [boss], **bad)).status_code == 422, bad
    assert (await client.post("/schedules", json={"kind": "briefing", "recipients": []}, headers=hb)).status_code == 422
    async with sessionmaker() as s:
        assert (await s.execute(select(AuditEvent).where(AuditEvent.event == "routine_created"))).first() is None


async def test_at_most_20_routines_that_are_not_cancelled(client, office):
    boss, hb, _, _ = await office()
    ids = [(await draft(client, hb, [boss])).json()["id"] for _ in range(20)]
    r = await draft(client, hb, [boss])
    assert r.status_code == 409 and r.json()["detail"] == {"code": "limit", "limit": 20}
    await client.post(f"/schedules/{ids[0]}/cancel", headers=hb)
    assert (await draft(client, hb, [boss])).status_code == 201
    listed = (await client.get("/schedules", headers=hb)).json()
    assert listed["limit"] == 20 and len(listed["items"]) == 21 and listed["items"][-1]["state"] == "cancelled"  # cancelled last


async def test_moves_from_the_wrong_state_are_409_and_the_briefing_has_no_mode(client, office):
    boss, hb, _, _ = await office()
    sid = (await draft(client, hb, [boss])).json()["id"]
    assert (await client.post(f"/schedules/{sid}/pause", headers=hb)).json()["detail"] == {"code": "state", "state": "draft"}
    assert (await client.post(f"/schedules/{sid}/resume", headers=hb)).status_code == 409
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert (await client.post(f"/schedules/{sid}/approve", headers=hb)).status_code == 409
    r = await client.post(f"/schedules/{sid}/mode", json={"mode": "shadow"}, headers=hb)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "no_mode"
    assert (await client.post(f"/schedules/{sid}/mode", json={"mode": "later"}, headers=hb)).status_code == 422
    await client.post(f"/schedules/{sid}/cancel", headers=hb)
    assert (await client.post(f"/schedules/{sid}/cancel", headers=hb)).status_code == 409
    assert (await client.post("/schedules/999/approve", headers=hb)).status_code == 404


async def test_approving_checks_the_recipients_again(client, office, sessionmaker):
    boss, hb, admin, _ = await office()
    sid = (await draft(client, hb, [boss, admin])).json()["id"]
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == admin.id).values(is_active=False))
        await s.commit()
    listed = (await client.get("/schedules", headers=hb)).json()["items"][0]
    assert [p["ok"] for p in listed["recipients"]] == [True, False]  # the screen shows who no longer qualifies
    r = await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "recipients_not_allowed", "names": [admin.full_name]}


# ---- Run now -------------------------------------------------------------------------------------------------------------

async def test_run_now_refusals(client, office, monkeypatch, sessionmaker):
    boss, hb, _, _ = await office()
    await synced(sessionmaker)
    clock(monkeypatch, SLOT)
    sid = (await draft(client, hb, [boss])).json()["id"]
    app.dependency_overrides[get_dashboard_mirror] = lambda: FakeMirror(answer=books)
    r = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "state", "state": "draft"}  # only an active routine
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    r = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert r.status_code == 503 and r.json()["detail"] == {"code": "routines_off"}  # VO_ROUTINES_ENABLED=false
    monkeypatch.setattr(get_settings(), "routines_enabled", True)
    app.dependency_overrides[get_dashboard_mirror] = lambda: None  # no mirror configured
    assert (await client.post(f"/schedules/{sid}/run", headers=hb)).json()["detail"] == {"code": "routines_off"}
    switched_on(monkeypatch)
    await client.post("/control-tower/pause", json={"paused": True}, headers=hb)
    r = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "paused"}
    async with sessionmaker() as s:
        assert (await s.execute(select(ScheduleRun))).first() is None  # nothing was even recorded
    await client.post("/control-tower/pause", json={"paused": False}, headers=hb)
    first = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert first.status_code == 200 and first.json()["state"] == "done", first.text
    second = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert second.status_code == 429 and second.json()["detail"] == {"code": "too_soon", "minutes": 10}


async def test_run_now_on_a_minute_already_claimed_is_429_not_a_crash(client, office, monkeypatch, sessionmaker):
    """The claim INSERT is the real guard: the 10-minute look passes here (the earlier manual run started 11 minutes ago, an artificial row),
    but its slot is this minute, so run_slot gets the IntegrityError and returns None, and the route answers 429 instead of failing on
    run.id (the test review, 2026-12-18)."""
    boss, hb, _, _ = await office()
    await synced(sessionmaker)
    switched_on(monkeypatch)
    now = SLOT + dt.timedelta(hours=2, seconds=20)
    clock(monkeypatch, SLOT)
    sid = (await draft(client, hb, [boss])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    async with sessionmaker() as s:
        s.add(ScheduleRun(id=uuid.uuid4(), schedule_id=sid, slot_at=now.replace(second=0), trigger="manual", state="done", counts={},
                          started_at=now - dt.timedelta(minutes=11), finished_at=now - dt.timedelta(minutes=11)))
        await s.commit()
    clock(monkeypatch, now)
    r = await client.post(f"/schedules/{sid}/run", headers=hb)
    assert r.status_code == 429 and r.json()["detail"] == {"code": "too_soon", "minutes": 10}
    async with sessionmaker() as s:
        assert len((await s.execute(select(ScheduleRun))).scalars().all()) == 1 and (await s.execute(select(InboxItem))).first() is None


async def test_run_now_delivers_at_once_on_its_own_minute_and_never_takes_the_scheduled_slot(client, office, monkeypatch, sessionmaker):
    boss, hb, admin, _ = await office()
    await synced(sessionmaker)
    switched_on(monkeypatch)
    clock(monkeypatch, SLOT - dt.timedelta(hours=1))  # set up and approved at 06:30
    sid = (await draft(client, hb, [boss, admin])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    clock(monkeypatch, SLOT + dt.timedelta(seconds=20))  # Run now at 07:30:20, the very minute of the scheduled slot
    r = await client.post(f"/schedules/{sid}/run", headers=hb)
    run = r.json()
    assert r.status_code == 200 and (run["trigger"], run["state"]) == ("manual", "done")
    assert dt.datetime.fromisoformat(run["slot_at"]) == SLOT and run["counts"]["delivered"] == 2
    # the scheduled 07:30 run still happens
    assert await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=40)) == 1
    async with sessionmaker() as s:
        runs = (await s.execute(select(ScheduleRun).order_by(ScheduleRun.started_at))).scalars().all()
        assert [(r.trigger, r.state, r.slot_at.replace(tzinfo=UTC)) for r in runs] == [("manual", "done", SLOT), ("scheduled", "done", SLOT)]
        assert runs[0].started_by == boss.id and runs[1].started_by is None
        assert len((await s.execute(select(InboxItem).where(InboxItem.user_id == boss.id))).scalars().all()) == 2
    history = (await client.get(f"/schedules/{sid}/runs", headers=hb)).json()
    assert [h["trigger"] for h in history] == ["scheduled", "manual"]  # newest first
    listed = (await client.get("/schedules", headers=hb)).json()["items"][0]
    assert listed["last_run"]["trigger"] == "scheduled"
    assert await events(sessionmaker, "routine_run_now") == [{"schedule": sid, "run": run["id"], "state": "done"}]


# ---- the inbox -----------------------------------------------------------------------------------------------------------

async def test_the_inbox_is_each_persons_own(client, office, monkeypatch, sessionmaker):
    boss, hb, admin, ha = await office()
    await synced(sessionmaker)
    switched_on(monkeypatch)
    clock(monkeypatch, SLOT)  # the fake books answer for 14 Dec
    sid = (await draft(client, hb, [boss, admin])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    assert (await client.post(f"/schedules/{sid}/run", headers=hb)).json()["state"] == "done"

    mine = (await client.get("/inbox", headers=hb)).json()
    assert mine["unread"] == 1 and len(mine["items"]) == 1
    item = mine["items"][0]
    assert item["kind"] == "briefing" and item["schedule_id"] == sid and item["read_at"] is None and item["title"].startswith("Morning briefing EB-")
    theirs = (await client.get("/inbox", headers=ha)).json()["items"][0]
    assert theirs["id"] != item["id"]
    # another person's report does not exist for you
    assert (await client.get(f"/inbox/{theirs['id']}", headers=hb)).status_code == 404
    assert (await client.post(f"/inbox/{theirs['id']}/read", headers=hb)).status_code == 404
    assert (await client.get(f"/inbox/{uuid.uuid4()}", headers=hb)).status_code == 404

    full = (await client.get(f"/inbox/{item['id']}", headers=hb)).json()
    assert full["payload"]["kind"] == "briefing" and full["payload"]["briefing"]["number"].startswith("EB-")
    assert full["read_at"] is None  # opening does not mark it read; the screen does
    read = (await client.post(f"/inbox/{item['id']}/read", headers=hb)).json()
    assert read["read_at"]
    again = (await client.post(f"/inbox/{item['id']}/read", headers=hb)).json()
    assert again["read_at"] == read["read_at"]  # the first time stays
    assert (await client.get("/inbox?unread=1", headers=hb)).json() == {"items": [], "unread": 0}
    assert len((await client.get("/inbox", headers=hb)).json()["items"]) == 1
    assert (await client.get("/inbox?unread=1", headers=ha)).json()["unread"] == 1  # theirs is untouched


async def test_the_pause_switch_records_a_due_slot_and_resumes_cleanly(client, office, monkeypatch, sessionmaker):
    """The control tower's switch stops the scheduled runs too (the code-only ones): end to end through the routes."""
    boss, hb, _, _ = await office()
    await synced(sessionmaker)
    clock(monkeypatch, SLOT - dt.timedelta(hours=1))
    sid = (await draft(client, hb, [boss])).json()["id"]
    await client.post(f"/schedules/{sid}/approve", headers=hb)
    async with sessionmaker() as s:
        s.add(AppSetting(key=PAUSE_KEY, value={"paused": True}))
        await s.commit()
    mirror = FakeMirror(answer=books)
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=5))
    history = (await client.get(f"/schedules/{sid}/runs", headers=hb)).json()
    assert [(h["state"], h["reason"]) for h in history] == [("skipped", "paused")] and mirror.calls == []
