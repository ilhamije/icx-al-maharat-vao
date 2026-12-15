"""A record deleted in the source is flagged by the next light run, not only by the nightly pass. Fakes only: no network, no Odoo."""

from sqlalchemy import select

from app.models import IdMapRow, SyncError, SyncRun
from app.sync.proof import ProofConfig
from app.sync.runner import DriftConfig, run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter, WriterUnavailable
from tests.test_sync_drift import bigger

NOW = ProofConfig(settle_retries=0)
LOOSE = DriftConfig(min_guard=10)


def books():
    """Two entries, each with a customer payment, and one reconciliation that belongs to the second."""
    d = bigger()
    pay = {"write_date": "2026-11-01 12:00:00", "state": "paid", "payment_type": "inbound", "partner_type": "customer",
           "date": "2026-11-01", "journal_id": [8, "S"], "partner_id": [1, "A"]}
    d["account.payment"] = [{**pay, "id": 30, "name": "P/1", "amount": 100.0, "move_id": [10, "INV/1"]},
                            {**pay, "id": 31, "name": "P/2", "amount": 50.0, "move_id": [11, "INV/2"]}]
    d["account.partial.reconcile"] = [{"id": 40, "write_date": "2026-11-01 12:00:00", "debit_move_id": [110, "x"],
                                       "credit_move_id": [111, "x"], "amount": 50.0}]
    return d


def delete_second(d):
    d["account.payment"] = [p for p in d["account.payment"] if p["id"] != 31]
    d["account.move"] = [m for m in d["account.move"] if m["id"] != 11]
    d["account.move.line"] = [ln for ln in d["account.move.line"] if ln["move_id"][0] != 11]
    d["account.partial.reconcile"] = []


GONE = {("account.payment", 31), ("account.move", 11), ("account.move.line", 110), ("account.move.line", 111),
        ("account.partial.reconcile", 40)}


async def loaded(sm):
    d = books()
    src, w = FakeSource(d), FakeWriter()
    r = await run_sync(sm, src, w, kind="full", proof=NOW, drift=LOOSE)
    assert r.status == "ok" and (await proof_of(sm, r.run_id))["ok"] is True
    return d, src, w


async def light(sm, src, w, drift=LOOSE):
    return await run_sync(sm, src, w, kind="light", proof=NOW, drift=drift)


async def proof_of(sm, run_id):
    async with sm() as s:
        return (await s.get(SyncRun, run_id)).proof


async def test_without_the_pass_a_deleted_payment_keeps_the_proof_red(sessionmaker):
    """The situation of 15 Dec 2026: the same deletion with the pass switched off."""
    d, src, w = await loaded(sessionmaker)
    delete_second(d)
    r = await light(sessionmaker, src, w, drift=None)
    p = await proof_of(sessionmaker, r.run_id)
    assert p["ok"] is False and w.deleted == set()
    assert p["checks"]["payments"]["mismatches"] == [{"payment_type": "inbound", "source": 100.0, "mirror": 150.0}]


async def test_a_deleted_payment_with_its_entry_lines_and_reconciliation_is_flagged_by_a_light_run(sessionmaker):
    d, src, w = await loaded(sessionmaker)
    delete_second(d)
    r = await light(sessionmaker, src, w)
    assert r.status == "ok" and w.deleted == GONE
    assert all(k in w.records for k in GONE)  # flagged, never removed
    assert {m: c["deleted"] for m, c in r.counts.items() if "deleted" in c} == {
        "account.payment": 1, "account.move": 1, "account.move.line": 2, "account.partial.reconcile": 1}
    async with sessionmaker() as s:
        assert (await s.get(IdMapRow, ("account.payment", 31))).deleted_at is not None
        assert (await s.get(IdMapRow, ("account.payment", 30))).deleted_at is None
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True
    # and the next run has nothing left to do
    w.drift_calls.clear()
    again = await light(sessionmaker, src, w)
    assert w.drift_calls == [] and (await proof_of(sessionmaker, again.run_id))["ok"] is True


async def test_a_new_record_in_the_same_run_is_kept(sessionmaker):
    d, src, w = await loaded(sessionmaker)
    d["account.payment"] = [p for p in d["account.payment"] if p["id"] == 30] + [
        {**d["account.payment"][0], "id": 32, "name": "P/3", "amount": 7.0, "write_date": "2026-11-02 09:00:00"}]
    r = await light(sessionmaker, src, w)
    assert w.deleted == {("account.payment", 31)} and ("account.payment", 32) in w.records
    assert (await proof_of(sessionmaker, r.run_id))["ok"] is True


async def test_a_large_deletion_is_refused_whole_and_clears_when_the_source_answers_again(sessionmaker):
    d, src, w = await loaded(sessionmaker)
    strict = DriftConfig(max_delete_fraction=0.2, min_guard=0)
    moves, d["account.move"] = d["account.move"], []  # a partial answer: the entries are not really gone
    r = await light(sessionmaker, src, w, drift=strict)
    assert w.deleted == set()  # not the lines either
    assert r.status == "partial"
    async with sessionmaker() as s:
        err = (await s.execute(select(SyncError).where(SyncError.resolved_at.is_(None)))).scalar_one()
    assert (err.model, err.source_id) == ("account.move", 0) and "refused" in err.reason
    d["account.move"] = moves
    ok = await light(sessionmaker, src, w, drift=strict)
    assert ok.open_errors == 0 and w.deleted == set() and (await proof_of(sessionmaker, ok.run_id))["ok"] is True


async def test_a_run_that_breaks_after_the_lines_is_finished_by_the_next_one(sessionmaker):
    d, src, w = await loaded(sessionmaker)
    delete_second(d)
    real = w.mark_deleted

    def breaks(model, ids):
        if model == "account.move":
            raise WriterUnavailable("mirror down")
        return real(model, ids)

    w.mark_deleted = breaks
    assert (await light(sessionmaker, src, w)).status == "failed"
    w.mark_deleted = real
    r = await light(sessionmaker, src, w)
    assert r.status == "ok" and w.deleted == GONE and (await proof_of(sessionmaker, r.run_id))["ok"] is True
