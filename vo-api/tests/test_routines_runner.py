"""The routine runner (app/routines/runner.py), driven by tick(now) with a fixed clock: no real sleeps, no network, no model. The mirror is a
FakeMirror that records every call, answering the briefing's seven queries as in tests/test_briefing.py."""

import asyncio
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import select, update

from app.briefing import figures
from app.chat.mirror import FakeMirror, MirrorUnavailable
from app.config import get_settings
from app.control import PAUSE_KEY
from app.main import app
from app.models import AppSetting, AuditEvent, Finding, InboxItem, Job, Schedule, ScheduleRun, SyncRun, User
from app.permissions import Role
from app.routers.dashboards import get_dashboard_mirror, today_local
from app.routines import HEARTBEAT_KEY
from app.routines.clock import DEFAULT_WEEKDAYS
from app.routines import registry, runner
from app.routines.runner import KEEP_DAYS, cleanup, recover, run_forever, run_slot, tick
from tests.conftest import PASSWORD, bearer
from tests.test_briefing import TODAY, books

UTC = dt.UTC
SLOT = dt.datetime(2026, 12, 14, 4, 30, tzinfo=UTC)  # Monday 14 Dec 07:30 in Riyadh (TODAY of the briefing tests)
APPROVED = SLOT - dt.timedelta(days=2)


@pytest.fixture(autouse=True)
def _clean():
    yield
    app.dependency_overrides.pop(get_dashboard_mirror, None)
    app.dependency_overrides.pop(today_local, None)


@pytest.fixture
def people(make_user):
    async def _make():
        boss = await make_user(Role.MANAGEMENT, email="boss@example.com")
        admin = await make_user(Role.ICX_ADMIN, email="admin@example.com")  # sees dashboards, not findings
        reviewer = await make_user(Role.REVIEWER, email="reviewer@example.com")
        return boss, admin, reviewer
    return _make


async def books_synced(sm, *, high_finding=True):
    async with sm() as s:
        s.add(SyncRun(kind="light", status="ok", started_at=SLOT - dt.timedelta(hours=1), finished_at=SLOT - dt.timedelta(hours=1)))
        if high_finding:
            s.add(Finding(source="engine", rule_code="r", layer=1, score=90, reference="JE/1", title_en="Round amount", title_ar="مبلغ",
                          explanation_en="e", explanation_ar="e"))
        await s.commit()


async def a_routine(sm, approver, recipients, *, state="active", active_since=APPROVED, weekdays=DEFAULT_WEEKDAYS) -> int:
    async with sm() as s:
        sch = Schedule(kind="briefing", title="Morning briefing", params={}, weekdays=list(weekdays), at_local="07:30", tz="Asia/Riyadh",
                       recipients=[str(u.id) for u in recipients], mode="act", state=state, created_by=approver.id,
                       approved_by=approver.id, approved_at=active_since, active_since=active_since)
        s.add(sch)
        await s.commit()
        return sch.id


async def rows(sm, model, *where):
    async with sm() as s:
        return (await s.execute(select(model).where(*where))).scalars().all()


def one_briefing_calls() -> int:
    """The mirror calls of one briefing (seven metrics; the aging metric reads one bucket per call)."""
    m = FakeMirror(answer=books)
    figures(m, TODAY)
    return len(m.calls)


# ---- one run per slot ----------------------------------------------------------------------------------------------------

async def test_two_ticks_make_one_run_with_one_report_per_recipient(sessionmaker, people):
    boss, admin, reviewer = await people()
    await books_synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, [boss, admin, reviewer])
    mirror = FakeMirror(answer=books)
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10)) == 1
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=40)) == 0
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.schedule_id, run.trigger, run.state, run.reason, run.error_class) == (sid, "scheduled", "done", None, None)
    assert run.counts == {"recipients": 3, "without_findings": 1, "delivered": 3}
    assert len(mirror.calls) == one_briefing_calls()  # the figures are read once for everybody
    items = await rows(sessionmaker, InboxItem)
    assert sorted(i.user_id for i in items) == sorted([boss.id, admin.id, reviewer.id])
    assert {i.title for i in items} == {"Morning briefing EB-2026-12-14"} and {i.kind for i in items} == {"briefing"}
    (job,) = await rows(sessionmaker, Job)
    assert (job.process, job.agent, job.state, job.ref) == ("routine", "scheduler", "done", f"schedule:{sid}") and run.job_id == job.id
    (ev,) = await rows(sessionmaker, AuditEvent, AuditEvent.event == "routine_run")
    assert ev.detail == {"schedule": sid, "run": str(run.id), "kind": "briefing", "trigger": "scheduled", "state": "done", "reason": None,
                         "error": None, "counts": {"recipients": 3, "without_findings": 1, "delivered": 3}}
    beat = (await rows(sessionmaker, AppSetting, AppSetting.key == HEARTBEAT_KEY))[0]
    assert beat.value == {"at": (SLOT + dt.timedelta(seconds=40)).isoformat()}


async def test_the_claim_itself_allows_one_run_per_slot_without_the_cheap_look(sessionmaker, people):
    """run_slot is called straight (no tick, so no _taken look): the second claim of the same slot meets the unique key and returns None (the
    test review, 2026-12-18). Not with asyncio.gather: the test database is one shared SQLite connection, where one session's rollback undoes
    the other's claim, so "at the same moment" cannot be shown here; the unique key itself is checked on the migrated schema
    (tests/test_routines_collections.py, the migration test)."""
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, [boss, admin])
    mirror = FakeMirror(answer=books)
    now = SLOT + dt.timedelta(seconds=10)
    first = await run_slot(sessionmaker, lambda: mirror, sid, SLOT, trigger="scheduled", now=now)
    assert first is not None and first.state == "done"
    assert await run_slot(sessionmaker, lambda: mirror, sid, SLOT, trigger="scheduled", now=now) is None
    # the same slot as Run now ("manual") is another claim and runs
    manual = await run_slot(sessionmaker, lambda: mirror, sid, SLOT, trigger="manual", now=now)
    assert manual is not None and manual.state == "done"
    runs = await rows(sessionmaker, ScheduleRun)
    assert sorted(r.trigger for r in runs) == ["manual", "scheduled"] and {r.state for r in runs} == {"done"}
    assert len(await rows(sessionmaker, InboxItem)) == 4  # two runs, two recipients each, never more
    assert len(mirror.calls) == 2 * one_briefing_calls()


async def test_the_findings_block_names_findings_only_for_a_reader_who_may_see_them(sessionmaker, people):
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss, admin])
    await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=10))
    by_user = {i.user_id: i.payload for i in await rows(sessionmaker, InboxItem)}
    assert by_user[boss.id]["kind"] == "briefing"
    assert [d["reference"] for d in by_user[boss.id]["briefing"]["findings"]["decisions"]] == ["JE/1"]
    assert by_user[admin.id]["briefing"]["findings"]["decisions"] is None  # the ICX admin has no view_findings
    assert by_user[admin.id]["briefing"]["findings"]["high"] == 1  # the counts, as on the screen


async def test_a_delivered_briefing_is_exactly_what_get_briefing_answers_that_person(client, login, sessionmaker, people):
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss, admin])
    await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=10))
    app.dependency_overrides[get_dashboard_mirror] = lambda: FakeMirror(answer=books)
    app.dependency_overrides[today_local] = lambda: TODAY
    by_user = {i.user_id: i.payload["briefing"] for i in await rows(sessionmaker, InboxItem)}
    for u in (boss, admin):
        live = (await client.get("/briefing", headers=bearer(await login(u.email, PASSWORD)))).json()
        frozen = dict(by_user[u.id])
        assert frozen.pop("generated_at") and live.pop("generated_at")
        assert frozen == live


async def test_nothing_runs_before_its_time_or_before_active_since(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss], active_since=SLOT + dt.timedelta(hours=3))  # approved at 10:30, after the slot
    mirror = FakeMirror(answer=books)
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(hours=3, minutes=1)) == 0
    assert await rows(sessionmaker, ScheduleRun) == [] and mirror.calls == []


async def test_a_draft_or_paused_routine_does_not_run(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss], state="draft")
    await a_routine(sessionmaker, boss, [boss], state="paused")
    assert await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=10)) == 0
    assert await rows(sessionmaker, ScheduleRun) == []


async def test_a_slot_found_too_late_is_recorded_once_as_missed_and_not_run(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss])
    mirror = FakeMirror(answer=books)
    late = SLOT + dt.timedelta(hours=7)
    assert await tick(sessionmaker, lambda: mirror, late) == 1
    assert await tick(sessionmaker, lambda: mirror, late + dt.timedelta(seconds=30)) == 0
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "missed") and mirror.calls == [] and await rows(sessionmaker, InboxItem) == []


# ---- the checks before every run ---------------------------------------------------------------------------------------

async def test_while_the_office_is_paused_a_due_slot_is_skipped_without_reading_the_mirror(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss])
    async with sessionmaker() as s:
        s.add(AppSetting(key=PAUSE_KEY, value={"paused": True, "by": "x", "at": SLOT.isoformat()}))
        await s.commit()
    mirror = FakeMirror(answer=books)
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10)) == 1
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "paused")
    assert mirror.calls == [] and await rows(sessionmaker, InboxItem) == [] and await rows(sessionmaker, Job) == []
    # the slot is recorded: resuming the office later does not run it again
    async with sessionmaker() as s:
        await s.execute(update(AppSetting).where(AppSetting.key == PAUSE_KEY).values(value={"paused": False}))
        await s.commit()
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(minutes=5)) == 0 and mirror.calls == []


async def _office_paused(s):
    s.add(AppSetting(key=PAUSE_KEY, value={"paused": True, "by": "x", "at": SLOT.isoformat()}))


async def _routine_paused(s, sid, boss):
    await s.execute(update(Schedule).where(Schedule.id == sid).values(state="paused"))


async def _routine_cancelled(s, sid, boss):
    await s.execute(update(Schedule).where(Schedule.id == sid).values(state="cancelled"))


async def _approver_off(s, sid, boss):
    await s.execute(update(User).where(User.id == boss.id).values(is_active=False))


@pytest.mark.parametrize("change, reason, state_after", [
    (lambda s, sid, boss: _office_paused(s), "paused", "active"),
    (_routine_paused, "not_active", "paused"),
    (_routine_cancelled, "not_active", "cancelled"),
    (_approver_off, "approver_not_allowed", "draft"),
])
async def test_a_change_made_while_the_run_reads_the_mirror_stops_it_before_anything_is_delivered(sessionmaker, people, monkeypatch, change,
                                                                                                   reason, state_after):
    """The pause, the routine's state and the approver are read again just before the run commits (the bug-hunter's review, 2026-12-18):
    here they change while the figures are read, and nothing is delivered."""
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, [boss, admin])
    real = registry.read_figures

    async def meanwhile(session, mirror, today):
        async with sessionmaker() as other:  # another person, in another transaction, while the mirror is read
            await change(other, sid, boss)
            await other.commit()
        return await real(session, mirror, today)

    monkeypatch.setattr(registry, "read_figures", meanwhile)
    assert await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=10)) == 1
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason, run.error_class) == ("skipped", reason, None)
    assert await rows(sessionmaker, InboxItem) == []
    (sch,) = await rows(sessionmaker, Schedule, Schedule.id == sid)
    assert sch.state == state_after
    if state_after == "draft":
        assert (sch.approved_by, sch.active_since) == (None, None)
    (job,) = await rows(sessionmaker, Job)
    assert job.state == "done" and run.job_id == job.id  # a skip is not a failure of the runner
    (ev,) = await rows(sessionmaker, AuditEvent, AuditEvent.event == "routine_run")
    assert (ev.detail["state"], ev.detail["reason"]) == ("skipped", reason)


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": Role.REVIEWER.value}, {"role": Role.ICX_ADMIN.value}])
async def test_an_approver_deactivated_or_demoted_sends_the_routine_back_to_draft(sessionmaker, people, change):
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, [admin])
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == boss.id).values(**change))
        await s.commit()
    mirror = FakeMirror(answer=books)
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10)) == 1
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "approver_not_allowed")
    (sch,) = await rows(sessionmaker, Schedule, Schedule.id == sid)
    assert (sch.state, sch.approved_by, sch.approved_at, sch.active_since) == ("draft", None, None, None)
    assert mirror.calls == [] and await rows(sessionmaker, InboxItem) == []
    # a draft is not run again the next morning
    assert await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(days=1, seconds=10)) == 0


async def test_a_recipient_who_lost_the_dashboards_or_was_switched_off_gets_nothing(sessionmaker, people, make_user):
    boss, admin, reviewer = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss, admin, reviewer])
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == admin.id).values(role=Role.STAFF.value))  # staff: no view_dashboards
        await s.execute(update(User).where(User.id == reviewer.id).values(is_active=False))
        await s.commit()
    await tick(sessionmaker, lambda: FakeMirror(answer=books), SLOT + dt.timedelta(seconds=10))
    assert [i.user_id for i in await rows(sessionmaker, InboxItem)] == [boss.id]
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert run.state == "done" and run.counts["delivered"] == 1


async def test_with_no_recipient_left_the_run_is_skipped_and_the_routine_stays_active(sessionmaker, people):
    boss, admin, _ = await people()
    await books_synced(sessionmaker)
    sid = await a_routine(sessionmaker, boss, [admin])
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == admin.id).values(is_active=False))
        await s.commit()
    mirror = FakeMirror(answer=books)
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.reason) == ("skipped", "no_recipients") and mirror.calls == []
    assert (await rows(sessionmaker, Schedule, Schedule.id == sid))[0].state == "active"


# ---- failures ------------------------------------------------------------------------------------------------------------

async def test_a_mirror_that_is_down_fails_the_run_with_the_class_name_only(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss])

    class Down(FakeMirror):
        def group(self, *a, **k):
            raise MirrorUnavailable("account.move.formatted_read_group: HTTP 500 for customer Al Noor owing 52,300")

    await tick(sessionmaker, lambda: Down(), SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class, run.reason) == ("failed", "MirrorUnavailable", None)
    (job,) = await rows(sessionmaker, Job)
    assert (job.state, job.error) == ("failed", "MirrorUnavailable")
    (ev,) = await rows(sessionmaker, AuditEvent, AuditEvent.event == "routine_run")
    assert ev.detail["state"] == "failed" and ev.detail["error"] == "MirrorUnavailable" and "Al Noor" not in str(ev.detail)
    assert await rows(sessionmaker, InboxItem) == []  # nothing half-delivered
    # a failed slot is not retried every 30 seconds
    assert await tick(sessionmaker, lambda: Down(), SLOT + dt.timedelta(seconds=40)) == 0


async def test_before_the_first_sync_the_run_fails_as_no_data(sessionmaker, people):
    boss, _, _ = await people()
    await a_routine(sessionmaker, boss, [boss])
    mirror = FakeMirror(answer=books)
    await tick(sessionmaker, lambda: mirror, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class) == ("failed", "NoData") and mirror.calls == []


async def test_no_mirror_configured_fails_the_run(sessionmaker, people):
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss])
    await tick(sessionmaker, lambda: None, SLOT + dt.timedelta(seconds=10))
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class) == ("failed", "MirrorNotConfigured")


async def test_the_heartbeat_goes_on_while_a_slow_run_reads_the_mirror(sessionmaker, people, monkeypatch):
    """A run that reads a slow mirror for minutes must not make the runner look dead (the bug-hunter's review, 2026-12-18). The mirror's
    first call waits until a beat was made during the run; BEAT_EVERY is made tiny so no test waits 30 seconds. The beat is recorded, not
    written: the test database is one shared connection, and a write from beside the run's own session would collide on it (on Postgres
    each session has its own connection). Writing a beat is tested through tick above."""
    boss, _, _ = await people()
    await books_synced(sessionmaker)
    await a_routine(sessionmaker, boss, [boss])
    monkeypatch.setattr(runner, "BEAT_EVERY", 0.001)
    beaten = threading.Event()
    beats: list[dt.datetime] = []

    async def recorded(sm, now):
        beats.append(now)
        if len(beats) > 1:  # the first is the tick's own, before the run
            beaten.set()

    class Slow(FakeMirror):
        def group(self, *a, **k):
            if not self.calls:
                assert beaten.wait(timeout=10), "no heartbeat while the run was busy"
            return super().group(*a, **k)

    monkeypatch.setattr(runner, "beat", recorded)
    tick_now = SLOT + dt.timedelta(seconds=10)
    assert await tick(sessionmaker, lambda: Slow(answer=books), tick_now) == 1
    assert beaten.is_set() and beats[0] == tick_now and beats[1] > tick_now  # the run's beats carry the real clock
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert run.state == "done"
    n = len(beats)
    await asyncio.sleep(0.01)
    assert len(beats) == n  # the beating stops with the run


# ---- start, stop and cleanup ---------------------------------------------------------------------------------------------

async def test_jobs_and_runs_left_running_are_failed_at_start(sessionmaker, people):
    boss, _, _ = await people()
    sid = await a_routine(sessionmaker, boss, [boss])
    async with sessionmaker() as s:
        s.add(Job(process="routine", agent="scheduler", state="running"))
        s.add(Job(process="sync", agent="worker", state="running"))  # not the runner's
        s.add(ScheduleRun(schedule_id=sid, slot_at=SLOT, trigger="scheduled", state="running", counts={}, started_at=SLOT))
        await s.commit()
    stop = asyncio.Event()
    stop.set()  # run_forever recovers, sees the stop and returns: no tick, no sleep
    await run_forever(sessionmaker, lambda: FakeMirror(answer=books), stop)
    (run,) = await rows(sessionmaker, ScheduleRun)
    assert (run.state, run.error_class) == ("failed", "Interrupted") and run.finished_at is not None
    jobs = {j.process: j.state for j in await rows(sessionmaker, Job)}
    assert jobs == {"routine": "failed", "sync": "running"}
    assert await recover(sessionmaker) == 0  # nothing left


async def test_reports_older_than_90_days_are_deleted(sessionmaker, people):
    boss, _, _ = await people()
    sid = await a_routine(sessionmaker, boss, [boss])
    now = SLOT
    async with sessionmaker() as s:
        for age in (KEEP_DAYS + 1, KEEP_DAYS - 1):
            run = ScheduleRun(id=uuid.uuid4(), schedule_id=sid, slot_at=now - dt.timedelta(days=age), trigger="scheduled", state="done",
                              counts={}, started_at=now - dt.timedelta(days=age))
            s.add(run)
            await s.flush()
            s.add(InboxItem(user_id=boss.id, run_id=run.id, schedule_id=sid, kind="briefing", title=f"{age} days", payload={},
                            created_at=now - dt.timedelta(days=age)))
        await s.commit()
    assert await cleanup(sessionmaker, now) == 1
    assert [i.title for i in await rows(sessionmaker, InboxItem)] == [f"{KEEP_DAYS - 1} days"]


async def test_the_api_starts_the_runner_only_when_switched_on_and_the_mirror_is_configured(monkeypatch):
    from pydantic import SecretStr

    from app.main import lifespan

    started = []

    async def fake_run_forever(sm, mirror_factory, stop):
        started.append(mirror_factory)
        await stop.wait()

    monkeypatch.setattr("app.routines.runner.run_forever", fake_run_forever)
    s = get_settings()
    monkeypatch.setattr(s, "routines_enabled", True)  # but no mirror
    async with lifespan(app):
        await asyncio.sleep(0)
    assert started == []
    for key, value in (("sync_mirror_url", "http://mirror.invalid"), ("sync_mirror_db", "m"), ("sync_mirror_key", SecretStr("k"))):
        monkeypatch.setattr(s, key, value)
    async with lifespan(app):
        await asyncio.sleep(0)  # let the task start; leaving the block sets the stop event and waits for it
    assert started == [get_dashboard_mirror]


async def test_switched_off_with_the_mirror_configured_nothing_starts_and_the_tower_says_off(client, login, people, monkeypatch):
    """Production always has the mirror configured: VO_ROUTINES_ENABLED=false alone must keep the loop from starting (the staged roll-out in
    the RUNBOOK; the test review, 2026-12-18)."""
    from pydantic import SecretStr

    from app.main import lifespan

    started = []

    async def fake_run_forever(sm, mirror_factory, stop):
        started.append(mirror_factory)
        await stop.wait()

    monkeypatch.setattr("app.routines.runner.run_forever", fake_run_forever)
    s = get_settings()
    for key, value in (("sync_mirror_url", "http://mirror.invalid"), ("sync_mirror_db", "m"), ("sync_mirror_key", SecretStr("k"))):
        monkeypatch.setattr(s, key, value)
    assert s.mirror_ready and s.routines_enabled is False and s.routines_ready is False
    async with lifespan(app):
        await asyncio.sleep(0)
    assert started == []
    boss, _, _ = await people()
    body = (await client.get("/control-tower", headers=bearer(await login(boss.email, PASSWORD)))).json()
    autonomy = {r["action"]: r["level"] for r in body["autonomy"]}
    assert (autonomy["run_routines"], autonomy["routine_missions"]) == ("off", "off")
    assert {r["key"]: r["state"] for r in body["health"]}["routines"] == "off"


def test_settings_are_not_changed_by_these_tests():
    assert get_settings().routines_enabled is False
