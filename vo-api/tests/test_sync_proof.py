"""S4: the proof, the stale flag and the sync status API. FakeSource and FakeWriter only: no network, no Odoo."""

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AuditEvent, SyncError, SyncRun
from app.permissions import Role
from app.sync.proof import ProofConfig, compare, run_proof
from app.sync.runner import run_sync
from app.sync.source import FakeSource, SourceError
from app.sync.status import ensure_fresh, freshness
from app.sync.writer import FakeWriter
from tests.conftest import bearer
from tests.test_sync_runner import data

NOW = ProofConfig(settle_retries=0)


def snap(counts=None, tb=None, residual=None):
    return {"counts": counts or {}, "tb": tb or {}, "residual": residual or {}, "names": {"5": "1100 AR"}}


# ------------------------------------------------------------------------------------------ the pure comparison
def test_equal_snapshots_pass():
    a = snap({"account.move": 1}, {"5": [100.0, 100.0]}, {"asset_receivable": 100.0})
    assert compare(a, snap({"account.move": 1}, {"5": [100.0, 100.0]}, {"asset_receivable": 100.0}), open_errors=0)["ok"]


def test_a_count_difference_fails_and_says_which_model():
    r = compare(snap({"account.move": 3}), snap({"account.move": 2}), open_errors=0)
    assert not r["ok"] and r["checks"]["counts"]["mismatches"] == [{"model": "account.move", "source": 3, "mirror": 2}]


def test_a_trial_balance_difference_fails_with_the_account_name_and_a_missing_account_counts_as_zero():
    r = compare(snap(tb={"5": [100.0, 100.0], "6": [10.0, 0.0]}), snap(tb={"5": [100.0, 99.0]}), open_errors=0)
    rows = {m["key"]: m for m in r["checks"]["trial_balance"]["mismatches"]}
    assert not r["ok"] and set(rows) == {"5", "6"} and rows["5"]["account"] == "1100 AR"
    assert rows["6"]["mirror"] == [0.0, 0.0]


def test_a_difference_below_half_a_cent_is_rounding_not_a_mismatch():
    assert compare(snap(tb={"5": [100.004, 0.0]}), snap(tb={"5": [100.0, 0.0]}), open_errors=0)["ok"]
    assert not compare(snap(tb={"5": [100.006, 0.0]}), snap(tb={"5": [100.0, 0.0]}), open_errors=0)["ok"]


def test_a_residual_difference_fails():
    r = compare(snap(residual={"asset_receivable": 50.0}), snap(residual={"asset_receivable": 40.0}), open_errors=0)
    assert not r["ok"] and r["checks"]["residual"]["mismatches"][0]["account_type"] == "asset_receivable"


def test_open_sync_errors_fail_the_proof_even_when_the_numbers_match():
    r = compare(snap(), snap(), open_errors=2)
    assert not r["ok"] and r["checks"]["errors"]["n"] == 2


def test_only_the_first_mismatches_are_kept():
    src = snap(tb={str(i): [1.0, 0.0] for i in range(120)})
    r = compare(src, snap(), open_errors=0)
    assert r["checks"]["trial_balance"]["n"] == 120 and len(r["checks"]["trial_balance"]["mismatches"]) == 50


# ------------------------------------------------------------------------------------------ after a run
async def events(sm):
    async with sm() as s:
        return [e.event for e in (await s.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars()]


async def test_a_clean_run_is_proven_and_the_data_is_fresh(sessionmaker):
    r = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="full", proof=NOW)
    async with sessionmaker() as s:
        run = await s.get(SyncRun, r.run_id)
        assert run.proof["ok"] is True and run.proof["level"] == "full" and run.proof["attempts"] == 1
        f = await freshness(s)
    assert f.state == "ok" and f.data_time is not None and f.stale_since is None
    assert await events(sessionmaker) == []  # nothing changed state: no event


async def test_a_light_run_gets_the_light_proof(sessionmaker):
    r = await run_sync(sessionmaker, FakeSource(data()), FakeWriter(), kind="light", proof=ProofConfig(level="full", settle_retries=0))
    async with sessionmaker() as s:
        assert (await s.get(SyncRun, r.run_id)).proof["level"] == "light"


async def test_a_corrupted_mirror_flips_to_stale_and_a_repair_clears_it(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", proof=NOW)
    # someone changes a line in the mirror behind the worker's back
    w.records[("account.move.line", 100)]["values"]["debit"] = 90.0
    r = await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    async with sessionmaker() as s:
        proof = (await s.get(SyncRun, r.run_id)).proof
        f = await freshness(s)
    assert proof["ok"] is False
    assert proof["checks"]["trial_balance"]["n"] == 1
    assert proof["checks"]["trial_balance"]["mismatches"][0]["account"] == "1100 AR"
    assert f.state == "stale" and f.stale_since is not None and f.data_time is not None
    assert await events(sessionmaker) == ["sync_stale"]
    # a second failing proof keeps it stale, with no second event, and the streak start does not move
    await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    async with sessionmaker() as s:
        assert (await freshness(s)).stale_since == f.stale_since
    assert await events(sessionmaker) == ["sync_stale"]
    # repair: the worker resends the line (forced, as a nightly drift pass will) and the next proof passes
    w.records[("account.move.line", 100)]["values"]["debit"] = 100.0
    await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    async with sessionmaker() as s:
        assert (await freshness(s)).state == "ok"
    assert await events(sessionmaker) == ["sync_stale", "sync_recovered"]


async def test_a_record_the_mirror_refused_makes_the_data_stale(sessionmaker):
    w = FakeWriter()
    w.reject.add(("res.partner", 1))
    r = await run_sync(sessionmaker, FakeSource(data()), w, kind="full", proof=NOW)
    assert r.status == "partial"
    async with sessionmaker() as s:
        proof = (await s.get(SyncRun, r.run_id)).proof
        assert (await freshness(s)).state == "stale"
    assert proof["checks"]["errors"]["n"] >= 1 and proof["checks"]["counts"]["n"] >= 1


async def test_an_unreachable_source_during_the_proof_records_no_verdict_and_changes_nothing(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", proof=NOW)

    class Down(FakeSource):
        def proof_snapshot(self, level, models):
            raise SourceError("account.move.line.formatted_read_group: HTTP 503")

    r = await run_sync(sessionmaker, Down(data()), w, kind="full", proof=NOW)
    async with sessionmaker() as s:
        proof = (await s.get(SyncRun, r.run_id)).proof
        f = await freshness(s)
    assert proof["ok"] is None and "503" in proof["error"]
    assert f.state == "ok"  # the earlier verdict stands
    assert await events(sessionmaker) == []


async def test_a_failed_run_is_not_proven(sessionmaker):
    w = FakeWriter()
    w.fail_after = 0
    r = await run_sync(sessionmaker, FakeSource(data()), w, kind="full", proof=NOW)
    assert r.status == "failed"
    async with sessionmaker() as s:
        assert (await s.get(SyncRun, r.run_id)).proof is None
        assert (await freshness(s)).state == "unproven"


async def test_a_second_look_forgives_an_edit_that_landed_between_the_two_reads(sessionmaker):
    d = data()
    w = FakeWriter()
    await run_sync(sessionmaker, FakeSource(d), w, kind="full")
    d["account.move.line"][0]["debit"] = 120.0  # the source moved on after the sync

    class CatchesUp(FakeWriter):
        """The mirror has the edit by the time of the second look."""

        looks = 0

        def proof_snapshot(self, level, models):
            self.looks += 1
            if self.looks == 2:
                self.records[("account.move.line", 100)]["values"]["debit"] = 120.0
            return super().proof_snapshot(level, models)

    m = CatchesUp()
    m.records, m.local_ids = w.records, w.local_ids
    async with sessionmaker() as s:
        run = SyncRun(kind="full", status="ok")
        s.add(run)
        await s.commit()
        run_id = run.id
    sleeps = []

    async def fake_sleep(n):
        sleeps.append(n)

    cfg = ProofConfig(level="full", settle_retries=1, settle_seconds=7, sleep=fake_sleep)
    result = await run_proof(sessionmaker, FakeSource(d), m, run_id=run_id, config=cfg)
    assert result["ok"] is True and result["attempts"] == 2 and sleeps == [7]


async def test_a_mismatch_that_persists_is_reported_after_the_second_look(sessionmaker):
    d = data()
    w = FakeWriter()
    await run_sync(sessionmaker, FakeSource(d), w, kind="full")
    w.records[("account.move.line", 100)]["values"]["debit"] = 1.0
    async with sessionmaker() as s:
        run = SyncRun(kind="full", status="ok")
        s.add(run)
        await s.commit()
        run_id = run.id

    async def no_wait(n):
        pass

    result = await run_proof(sessionmaker, FakeSource(d), w, run_id=run_id,
                             config=ProofConfig(level="full", settle_retries=1, sleep=no_wait))
    assert result["ok"] is False and result["attempts"] == 2


# ------------------------------------------------------------------------------------------ the pause helper
async def test_ensure_fresh_refuses_only_while_stale(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    async with sessionmaker() as s:
        await ensure_fresh(s)  # no data yet: not stale
    await run_sync(sessionmaker, src, w, kind="full", proof=NOW)
    w.records[("account.move.line", 100)]["values"]["debit"] = 1.0
    await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    async with sessionmaker() as s:
        with pytest.raises(HTTPException) as e:
            await ensure_fresh(s)
    assert e.value.status_code == 409


# ------------------------------------------------------------------------------------------ the API
async def test_freshness_is_open_to_every_role_and_status_only_to_the_icx_admin_and_the_owner(client, make_user, login, sessionmaker):
    users = {role: await make_user(role) for role in Role}
    for role in Role:
        h = bearer(await login(users[role].email))
        r = await client.get("/sync/freshness", headers=h)
        assert r.status_code == 200 and r.json()["state"] == "no_data"
        assert (await client.get("/sync/status", headers=h)).status_code == (200 if role in (Role.ICX_ADMIN, Role.OWNER) else 403)
    assert (await client.get("/sync/freshness")).status_code == 401


async def test_status_shows_runs_errors_cursors_and_the_stale_proof(client, make_user, login, sessionmaker):
    admin = await make_user(Role.ICX_ADMIN)
    src, w = FakeSource(data()), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", proof=NOW)
    w.records[("account.move.line", 100)]["values"]["debit"] = 90.0
    w.reject.add(("res.partner", 99))
    await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    body = (await client.get("/sync/status", headers=bearer(await login(admin.email)))).json()
    assert body["freshness"]["state"] == "stale" and body["enabled"] is True
    assert [r["kind"] for r in body["runs"]] == ["light", "full"] and body["runs"][0]["proof_ok"] is False
    assert body["proof"]["checks"]["trial_balance"]["n"] == 1
    assert any(c["model"] == "account.move" for c in body["cursors"])
    assert body["open_errors"] == len(body["errors"]) == 0
