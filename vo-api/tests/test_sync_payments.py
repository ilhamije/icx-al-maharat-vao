"""S1b: payments through the runner, the proof and the drift pass. FakeSource and FakeWriter only."""

from sqlalchemy import select

from app.models import SyncError, SyncRun
from app.sync.proof import ProofConfig
from app.sync.runner import DriftConfig, run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter
from tests.test_sync_runner import data

NOW = ProofConfig(settle_retries=0)
LOOSE = DriftConfig(min_guard=10)


def with_payments():
    d = data()
    d["account.payment"] = [
        {"id": 30, "write_date": "2026-11-01 12:00:00", "name": "P/1", "state": "paid", "payment_type": "inbound",
         "partner_type": "customer", "amount": 100.0, "date": "2026-11-01", "move_id": [10, "INV/1"], "journal_id": [8, "S"],
         "partner_id": [1, "A"], "is_reconciled": False, "is_matched": False},
        {"id": 31, "write_date": "2026-11-01 12:00:01", "name": "P/2", "state": "draft", "payment_type": "outbound",
         "partner_type": "supplier", "amount": 40.0, "date": "2026-11-01", "move_id": [10, "INV/1"], "journal_id": [8, "S"],
         "partner_id": [1, "A"]},
    ]
    return d


async def proof(sm, run_id):
    async with sm() as s:
        return (await s.get(SyncRun, run_id)).proof


async def test_payments_are_loaded_after_their_entry_with_every_reference_translated(sessionmaker):
    src, w = FakeSource(with_payments()), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", proof=NOW, drift=LOOSE)
    assert r.status == "ok" and r.counts["account.payment"]["created"] == 2
    row = w.records[("account.payment", 30)]["values"]
    assert row["move_id"] == w.local_ids[("account.move", 10)]  # the payment points at the LOCAL entry
    assert row["journal_id"] == w.local_ids[("account.journal", 8)] and row["partner_id"] == w.local_ids[("res.partner", 1)]
    assert row["amount"] == 100.0 and row["state"] == "paid"
    order = [c[0] if c[0] != "import_records" else c[1] for c in w.calls if c[0].startswith("import")]
    assert order.index("import_moves") < order.index("import_payments")
    p = await proof(sessionmaker, r.run_id)
    assert p["ok"] is True and p["checks"]["payments"]["ok"] is True


async def test_the_proof_compares_posted_payment_totals_and_ignores_drafts(sessionmaker):
    src, w = FakeSource(with_payments()), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", proof=NOW, drift=LOOSE)
    s = src.proof_snapshot("light", ["account.payment"])
    assert s["payments"] == {"inbound": 100.0}  # the draft outbound payment is not a posted payment
    w.records[("account.payment", 30)]["values"]["amount"] = 90.0  # someone edits the mirror
    r = await run_sync(sessionmaker, src, w, kind="light", proof=NOW)
    p = await proof(sessionmaker, r.run_id)
    assert p["ok"] is False
    assert p["checks"]["payments"]["mismatches"] == [{"payment_type": "inbound", "source": 100.0, "mirror": 90.0}]


async def test_a_payment_whose_entry_is_not_in_the_mirror_becomes_an_error_row_not_a_crash(sessionmaker):
    d = with_payments()
    d["account.payment"][0]["move_id"] = [999, "ghost"]
    r = await run_sync(sessionmaker, FakeSource(d), FakeWriter(), kind="full", drift=LOOSE)
    assert r.status == "partial" and r.counts["account.payment"]["errors"] >= 1  # counted per attempt; the row below is one
    async with sessionmaker() as s:
        err = (await s.execute(select(SyncError).where(SyncError.resolved_at.is_(None)))).scalar_one()
    assert (err.model, err.source_id) == ("account.payment", 30) and "account.move" in err.reason


async def test_a_light_run_brings_a_new_payment_and_a_changed_one(sessionmaker):
    d = with_payments()
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", drift=LOOSE)
    d["account.payment"][1].update(state="paid", write_date="2026-11-02 08:00:00")  # the draft was posted
    d["account.payment"].append({**d["account.payment"][0], "id": 32, "name": "P/3", "write_date": "2026-11-02 09:00:00"})
    r = await run_sync(sessionmaker, src, w, kind="light")
    assert r.counts["account.payment"]["created"] == 1 and r.counts["account.payment"]["updated"] == 1
    assert w.records[("account.payment", 31)]["values"]["state"] == "paid"


async def test_a_payment_deleted_in_the_source_is_soft_deleted_by_the_drift_pass_and_the_proof_still_passes(sessionmaker):
    d = with_payments()
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", drift=LOOSE)
    d["account.payment"] = [p for p in d["account.payment"] if p["id"] != 30]
    r = await run_sync(sessionmaker, src, w, kind="full", proof=NOW, drift=LOOSE)
    assert ("account.payment", 30) in w.deleted and r.counts["account.payment"]["deleted"] == 1
    assert (await proof(sessionmaker, r.run_id))["ok"] is True


async def test_a_paired_transfer_payment_is_patched_once_both_exist(sessionmaker):
    d = with_payments()
    d["account.payment"][0]["paired_internal_transfer_payment_id"] = [31, "P/2"]  # points at a payment that loads later in the pass
    src, w = FakeSource(d), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", drift=LOOSE)
    assert r.status == "ok"
    assert w.records[("account.payment", 30)]["values"]["paired_internal_transfer_payment_id"] == w.local_ids[("account.payment", 31)]
