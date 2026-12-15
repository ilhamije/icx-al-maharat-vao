"""S5: the nightly deletion and drift pass. FakeSource and FakeWriter only: no network, no Odoo."""

import copy

from sqlalchemy import select

from app.models import IdMapRow, SyncError, SyncRun
from app.sync.proof import ProofConfig
from app.sync.runner import DriftConfig, run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter
from tests.test_sync_runner import T0, data

NOW = ProofConfig(settle_retries=0)


def bigger():
    """data() plus a second partner, a second move with two lines, so that deleting one thing leaves most of the books."""
    d = data()
    d["res.partner"].append({"id": 3, "write_date": "2026-10-30 09:00:00", "name": "C"})  # older than the overlap window
    d["account.move"].append(
        {"id": 11, "write_date": "2026-11-01 12:00:00", "name": "INV/2", "state": "posted", "journal_id": [8, "S"],
         "partner_id": [3, "C"], "amount_total": 50.0, "amount_residual": 50.0})
    d["account.move.line"] += [
        {"id": 110, "write_date": "2026-11-01 12:00:00", "move_id": [11, "INV/2"], "account_id": [5, "AR"],
         "debit": 50.0, "credit": 0.0, "amount_residual": 50.0, "reconciled": False},
        {"id": 111, "write_date": "2026-11-01 12:00:00", "move_id": [11, "INV/2"], "account_id": [5, "AR"],
         "debit": 0.0, "credit": 50.0, "amount_residual": 0.0, "reconciled": False},
    ]
    return d


LOOSE = DriftConfig(min_guard=10)  # small test books: allow a few soft-deletes


async def full(sm, src, w, **kw):
    return await run_sync(sm, src, w, kind="full", proof=NOW, drift=kw.pop("drift", LOOSE), **kw)


async def proof_of(sm, run_id):
    async with sm() as s:
        return (await s.get(SyncRun, run_id)).proof


async def test_a_record_deleted_in_the_source_is_soft_deleted_and_the_proof_still_passes(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    d["res.partner"] = [p for p in d["res.partner"] if p["id"] != 3]
    r = await full(sessionmaker, src, w)
    assert w.deleted == {("res.partner", 3)} and ("res.partner", 3) in w.records  # flagged, never removed
    assert r.counts["res.partner"]["deleted"] == 1
    async with sessionmaker() as s:
        assert (await s.get(IdMapRow, ("res.partner", 3))).deleted_at is not None
        assert (await s.get(IdMapRow, ("res.partner", 1))).deleted_at is None
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True


async def test_a_deleted_move_leaves_the_trial_balance_with_its_lines(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    d["account.move"] = [m for m in d["account.move"] if m["id"] != 11]
    d["account.move.line"] = [ln for ln in d["account.move.line"] if ln["move_id"][0] != 11]
    r = await full(sessionmaker, src, w)
    assert ("account.move", 11) in w.deleted
    assert r.counts["account.move"]["deleted"] == 1 and "repaired" not in r.counts["account.move"]
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True  # without the pass the mirror would still add 50 to the balance


async def test_a_version_the_incremental_pass_missed_is_repaired_and_a_light_run_does_not_look(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    # the entry is reset to draft in the source, but its write date is OLDER than the move cursor (out-of-order commit)
    for m in d["account.move"]:
        if m["id"] == 10:
            m.update(state="draft", write_date="2026-11-01 10:30:00")
    light = await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    assert w.records[("account.move", 10)]["state"] == "posted"  # the cursor is past it: not seen
    assert (await proof_of(sessionmaker, light.run_id))["ok"] is False  # the proof notices, and the data is stale
    r = await full(sessionmaker, src, w)
    assert w.records[("account.move", 10)]["state"] == "draft"
    assert r.counts["account.move"]["repaired"] == 1
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True  # and the full run repairs it


async def test_a_record_that_never_arrived_is_loaded(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    del w.records[("res.partner", 3)]  # lost in the mirror, the source did not change
    r = await full(sessionmaker, src, w)
    assert ("res.partner", 3) in w.records and r.counts["res.partner"]["repaired"] == 1


async def test_a_deleted_record_that_comes_back_is_unflagged(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    gone = d["res.partner"].pop()
    await full(sessionmaker, src, w)
    assert ("res.partner", 3) in w.deleted
    d["res.partner"].append(gone)
    r = await full(sessionmaker, src, w)
    assert w.deleted == set() and r.counts["res.partner"]["repaired"] == 1
    async with sessionmaker() as s:
        assert (await s.get(IdMapRow, ("res.partner", 3))).deleted_at is None


async def test_a_line_removed_in_the_source_resends_its_move_even_if_the_move_did_not_change(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    # a third line of move 11 was removed in the source; the header kept its version
    d["account.move.line"].append({"id": 112, "write_date": "2026-11-01 12:00:00", "move_id": [11, "INV/2"],
                                   "account_id": [5, "AR"], "debit": 5.0, "credit": 0.0})
    d["account.move"][1]["write_date"] = "2026-11-01 12:00:01"
    await full(sessionmaker, src, w)
    assert ("account.move.line", 112) in w.records
    d["account.move.line"] = [ln for ln in d["account.move.line"] if ln["id"] != 112]
    r = await full(sessionmaker, src, w)
    assert ("account.move.line", 112) not in w.records
    assert r.counts["account.move"]["repaired"] == 1
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True


async def test_a_suspiciously_large_deletion_is_refused_and_recorded_not_executed(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    strict = DriftConfig(max_delete_fraction=0.2, min_guard=0)
    await full(sessionmaker, src, w, drift=strict)
    d["res.partner"] = []  # the source answers with an empty list
    r = await full(sessionmaker, src, w, drift=strict)
    assert w.deleted == set()  # nothing was flagged
    assert r.status == "partial" and r.open_errors == 1
    async with sessionmaker() as s:
        err = (await s.execute(select(SyncError).where(SyncError.resolved_at.is_(None)))).scalar_one()
    assert err.model == "res.partner" and err.source_id == 0 and "refused" in err.reason
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is False  # an open error keeps the data stale
    # an ordinary run does not clear it by "re-reading the record" (id 0 is not a record) ...
    light = await run_sync(sessionmaker, src, w, kind="light", drift=strict)
    assert light.open_errors == 1 and w.deleted == set()
    # ... and the next pass that finds a normal picture does
    d["res.partner"] = [{"id": 1, "write_date": T0, "name": "A"}, {"id": 2, "write_date": "2026-11-01 10:00:01", "name": "B"},
                        {"id": 3, "write_date": "2026-10-30 09:00:00", "name": "C"}]
    ok = await full(sessionmaker, src, w, drift=strict)
    assert ok.open_errors == 0 and (await proof_of(sessionmaker, ok.run_id))["ok"] is True


async def test_nothing_changed_means_nothing_is_written_by_the_pass(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await full(sessionmaker, src, w)
    before = copy.deepcopy(w.calls)
    r = await full(sessionmaker, src, w)
    assert all("repaired" not in c and "deleted" not in c for c in r.counts.values())
    new_writes = [c for c in w.calls[len(before):] if c[0] != "restore_stored"]
    assert all(c[-1] == r.run_id for c in new_writes)  # only the incremental overlap re-read, none from a forced resend
    assert w.deleted == set()


async def test_a_light_run_with_equal_counts_and_a_run_without_drift_do_not_compare_ids(sessionmaker):
    d = bigger()
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="light")
    await run_sync(sessionmaker, src, w, kind="full", drift=None)
    assert w.drift_calls == []
