"""The job table: what the sync run reports, what the queue endpoint says, and that reporting never breaks the work."""

import datetime as dt

from sqlalchemy import select

from app import jobs as jobs_mod
from app.jobs import fail_orphans, finish_job, percent, start_job, update_job
from app.models import Job, utcnow
from app.permissions import Role
from app.sync.runner import run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter
from tests.conftest import bearer
from tests.test_sync_runner import data


async def all_jobs(sm):
    async with sm() as s:
        return (await s.execute(select(Job).order_by(Job.created_at))).scalars().all()


def test_percent_only_where_the_total_is_known():
    assert percent(3, None) is None and percent(3, 0) is None
    assert percent(0, 4) == 0 and percent(1, 4) == 25 and percent(9, 4) == 100  # never above 100


async def test_a_full_sync_run_leaves_one_finished_job_with_its_real_total(sessionmaker):
    r = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="full", page_size=1)
    (j,) = await all_jobs(sessionmaker)
    assert (j.process, j.agent, j.state, j.ref) == ("sync", "worker", "done", f"sync_run:{r.run_id}")
    assert j.total and j.done == j.total and j.tool is None and j.finished_at and j.error is None


async def test_a_light_run_counts_only_the_models_it_reads(sessionmaker):
    full = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="full")
    light = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="light")
    assert full.status == light.status == "ok"
    first, second = await all_jobs(sessionmaker)
    assert second.total < first.total  # light skips models and has no drift step


async def test_a_failed_run_fails_its_job_with_a_short_class_not_a_message_with_content(sessionmaker):
    class Boom(FakeSource):
        def page(self, *a, **k):
            raise RuntimeError("secret customer 123 owes 99.00")

    r = await run_sync(sessionmaker, Boom(data()), FakeWriter(), kind="light")
    assert r.status == "failed"
    (j,) = await all_jobs(sessionmaker)
    assert j.state == "failed" and j.error == "RuntimeError" and "secret" not in j.error


async def test_a_job_that_cannot_be_written_never_stops_the_work(sessionmaker, monkeypatch):
    class Broken:
        def __call__(self):
            raise RuntimeError("database for jobs is down")

    assert await start_job(Broken(), process="sync", agent="worker") is None
    await update_job(Broken(), None, step="x")  # None id: nothing to do
    await finish_job(Broken(), None, ok=True)
    # and the sync run itself still succeeds when the job writer fails inside it
    async def boom(*a, **k):
        return None
    monkeypatch.setattr("app.sync.runner.start_job", boom)
    r = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="full")
    assert r.status == "ok" and await all_jobs(sessionmaker) == []


async def test_progress_moves_forward_and_a_finished_job_is_not_reopened(sessionmaker):
    jid = await start_job(sessionmaker, process="sync", agent="worker", tool="odoo_read", total=4)
    await update_job(sessionmaker, jid, step="res.partner", done=1)
    (j,) = await all_jobs(sessionmaker)
    assert (j.step, j.done, j.state) == ("res.partner", 1, "running")
    await finish_job(sessionmaker, jid, ok=False, error="SourceError")
    await update_job(sessionmaker, jid, step="late", done=3)  # a late update must not change a finished job
    await finish_job(sessionmaker, jid, ok=True)
    (j,) = await all_jobs(sessionmaker)
    assert (j.state, j.step, j.done, j.error) == ("failed", "res.partner", 1, "SourceError")


async def test_orphans_of_a_crash_are_failed_only_for_their_process(sessionmaker):
    a = await start_job(sessionmaker, process="sync", agent="worker")
    await start_job(sessionmaker, process="other", agent="analyst")
    assert await fail_orphans(sessionmaker, process="sync") == 1
    states = {j.process: j.state for j in await all_jobs(sessionmaker)}
    assert states == {"sync": "failed", "other": "running"} and a


async def test_the_queue_endpoint_groups_jobs_and_gives_a_percent_only_when_known(client, make_user, login, sessionmaker):
    await make_user(Role.AUDITOR, "aud@example.com")
    h = bearer(await login("aud@example.com"))
    known = await start_job(sessionmaker, process="sync", agent="worker", tool="odoo_read", total=4)
    await update_job(sessionmaker, known, step="account.move", done=1)
    await start_job(sessionmaker, process="sync", agent="worker")  # no total: no percent
    bad = await start_job(sessionmaker, process="sync", agent="worker")
    await finish_job(sessionmaker, bad, ok=False, error="SourceError")
    ok = await start_job(sessionmaker, process="sync", agent="worker")
    await finish_job(sessionmaker, ok, ok=True)
    async with sessionmaker() as s:  # a job that ended two days ago is outside the window
        old = Job(process="sync", agent="worker", state="done", created_at=utcnow() - dt.timedelta(days=2),
                  finished_at=utcnow() - dt.timedelta(days=2))
        s.add(old)
        await s.commit()
    body = (await client.get("/jobs", headers=h)).json()
    assert [j["percent"] for j in body["running"]] == [25, None]
    assert body["running"][0]["step"] == "account.move" and body["running"][0]["tool"] == "odoo_read"
    assert len(body["failed"]) == 1 and body["failed"][0]["percent"] is None and body["failed"][0]["error"] == "SourceError"
    assert len(body["done"]) == 1 and body["queued"] == []


async def test_who_may_read_the_queue(client, make_user, login):
    assert (await client.get("/jobs")).status_code == 401
    for role in (Role.MANAGEMENT, Role.REVIEWER, Role.AUDITOR, Role.ICX_ADMIN):
        await make_user(role)
        assert (await client.get("/jobs", headers=bearer(await login(f"{role.value}@example.com")))).status_code == 200, role
