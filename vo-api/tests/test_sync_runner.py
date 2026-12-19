"""S3: the runner with FakeSource and FakeWriter. No network, no Odoo."""

import copy

from sqlalchemy import select

from app.models import AppSetting, IdMapRow, SyncCursor, SyncError, SyncRun
from app.sync import runner
from app.sync.runner import run_sync
from app.sync.source import FakeSource
from app.sync.writer import FakeWriter

T0 = "2026-11-01 10:00:00"


def data():
    return {
        "res.partner": [
            {"id": 1, "write_date": T0, "name": "A"},
            {"id": 2, "write_date": "2026-11-01 10:00:01", "name": "B", "parent_id": [1, "A"]},
        ],
        "account.account": [{"id": 5, "write_date": T0, "code": "1100", "name": "AR"}],
        "account.journal": [{"id": 8, "write_date": T0, "name": "Sales", "code": "INV", "type": "sale"}],
        "account.move": [
            {"id": 10, "write_date": "2026-11-01 11:00:00", "name": "INV/1", "state": "posted", "journal_id": [8, "S"],
             "partner_id": [1, "A"], "amount_total": 100.0, "amount_residual": 100.0},
        ],
        "account.move.line": [
            {"id": 100, "write_date": "2026-11-01 11:00:00", "move_id": [10, "INV/1"], "account_id": [5, "AR"],
             "debit": 100.0, "credit": 0.0, "amount_residual": 100.0, "reconciled": False},
            {"id": 101, "write_date": "2026-11-01 11:00:00", "move_id": [10, "INV/1"], "account_id": [5, "AR"],
             "debit": 0.0, "credit": 100.0, "amount_residual": 0.0, "reconciled": False},
        ],
    }


async def states(sm):
    async with sm() as s:
        runs = (await s.execute(select(SyncRun).order_by(SyncRun.id))).scalars().all()
        errs = (await s.execute(select(SyncError))).scalars().all()
    return runs, errs


async def test_full_run_loads_everything_in_order_and_fills_state(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    assert r.status == "ok" and r.open_errors == 0
    assert set(w.records) >= {("res.partner", 1), ("account.move", 10), ("account.move.line", 100)}
    order = [c[1] if c[0] == "import_records" else "account.move" for c in w.calls if c[0] != "restore_stored"]
    assert order.index("res.partner") < order.index("account.account") < order.index("account.journal") < order.index("account.move")
    async with sessionmaker() as s:
        assert (await s.get(IdMapRow, ("account.move", 10))).local_id == w.local_ids[("account.move", 10)]
        assert (await s.get(IdMapRow, ("account.move.line", 101))) is not None  # lines are mapped through their move
        assert (await s.get(SyncCursor, "account.move")).last_id == 10
    runs, _ = await states(sessionmaker)
    assert runs[0].status == "ok" and runs[0].counts["account.move"]["created"] == 1


async def test_second_run_is_a_noop_and_the_overlap_rereads_without_rewriting(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full")
    n = len(w.records)
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "ok" and len(w.records) == n
    assert r.counts["account.move"] == {"created": 0, "updated": 0, "skipped": 1, "errors": 0}  # re-read in the overlap, skipped


async def test_changed_record_is_picked_up_and_changed_line_resends_its_move(sessionmaker):
    d = data()
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full")
    d["res.partner"][0].update(name="A2", write_date="2026-11-02 08:00:00")
    d["account.move.line"][0].update(debit=90.0, write_date="2026-11-02 09:00:00")  # the move itself did not change
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert w.records[("res.partner", 1)]["values"]["name"] == "A2"
    assert r.counts["res.partner"]["updated"] == 1
    # the move was re-sent because of its line; the writer saw the line's new value
    assert w.records[("account.move.line", 100)]["values"]["debit"] == 90.0


async def test_record_changed_while_the_run_is_reading_is_not_lost(sessionmaker):
    d = data()
    src = FakeSource(d)
    real_page = src.page
    state = {"done": False}

    def page(model, fields, after, limit):
        out = real_page(model, fields, after, limit)
        if model == "res.partner" and not state["done"]:
            state["done"] = True  # someone edits partner 1 right after we read the first page
            d["res.partner"][0].update(name="A-late", write_date="2026-11-03 00:00:00")
        return out

    src.page = page
    w = FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    # page 1 held partner 1 (old name); the later page of the same run or the next run must bring the new one
    await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    assert w.records[("res.partner", 1)]["values"]["name"] == "A-late"


async def test_crash_mid_run_keeps_the_cursor_and_the_next_run_resumes(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    w.fail_after = 2  # partners page 1 and 2 go in, the third write call fails
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    assert r.status == "failed"
    runs, _ = await states(sessionmaker)
    assert runs[0].status == "failed" and "mirror down" in runs[0].counts["_failure"]
    async with sessionmaker() as s:
        assert (await s.get(SyncCursor, "res.partner")).last_id == 2  # advanced only after the writes
    w.fail_after = None
    before = len(w.calls)
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    assert r.status == "ok" and ("account.move", 10) in w.records
    partner_writes = [c for c in w.calls[before:] if c[0] == "import_records" and c[1] == "res.partner"]
    assert all(c[2] == [2] or c[2] == [1] for c in partner_writes)  # only the overlap was re-read, nothing before it


async def test_source_outage_fails_the_run_without_touching_the_mirror(sessionmaker):
    from app.sync.source import SourceError

    src, w = FakeSource(data()), FakeWriter()

    def boom(*a, **k):
        raise SourceError("res.partner.search_read: HTTP 503")

    src.page = boom
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "failed" and w.calls == []


async def test_unresolved_reference_is_an_error_row_and_is_fixed_by_a_later_run(sessionmaker):
    d = data()
    d["account.account"] = []  # the account the lines point at is not in the source yet
    src, w = FakeSource(d), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "partial" and r.open_errors == 1
    _, errs = await states(sessionmaker)
    assert errs[0].model == "account.move" and errs[0].source_id == 10 and "account.account" in errs[0].reason
    assert ("account.move", 10) not in w.records
    # the account appears. Its write_date is old, but the account pass finds it; the failed move is read again by id.
    d["account.account"] = [{"id": 5, "write_date": T0, "code": "1100", "name": "AR"}]
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "ok" and ("account.move", 10) in w.records
    _, errs = await states(sessionmaker)
    assert len(errs) == 1 and errs[0].resolved_at is not None  # the same row, now resolved


async def test_bad_record_is_isolated_and_the_rest_of_the_page_goes_in(sessionmaker):
    d = data()
    d["res.partner"].append({"id": 3, "write_date": "2026-11-01 10:00:02", "name": "C"})
    src, w = FakeSource(d), FakeWriter()
    w.reject = {("res.partner", 2)}
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "partial"
    assert ("res.partner", 1) in w.records and ("res.partner", 3) in w.records and ("res.partner", 2) not in w.records
    _, errs = await states(sessionmaker)
    assert [(e.model, e.source_id) for e in errs] == [("res.partner", 2)] and "refused" in errs[0].reason
    w.reject = set()
    r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "ok" and ("res.partner", 2) in w.records


async def test_optional_parent_reference_is_patched_at_the_end_of_the_model(sessionmaker):
    d = data()
    d["res.partner"] = [  # the child sorts BEFORE its parent (older write_date)
        {"id": 2, "write_date": T0, "name": "B", "parent_id": [1, "A"]},
        {"id": 1, "write_date": "2026-11-01 10:00:05", "name": "A"},
    ]
    src, w = FakeSource(d), FakeWriter()
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "ok" and r.open_errors == 0
    assert w.records[("res.partner", 2)]["values"]["parent_id"] == w.local_ids[("res.partner", 1)]


async def test_light_run_skips_masters_and_reconcile_triggers_restore_stored(sessionmaker):
    d = data()
    d["account.partial.reconcile"] = [
        {"id": 900, "write_date": "2026-11-01 12:00:00", "amount": 100.0, "debit_move_id": [100, "x"],
         "credit_move_id": [101, "y"]},
    ]
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full")
    assert w.restored, "stored values must be reapplied after the reconciliations were imported"
    assert {i["model"] for i in w.restored} == {"account.move", "account.move.line"}
    seen = [c[1] for c in w.calls if c[0] == "import_records"]
    w2, d2 = FakeWriter(), copy.deepcopy(d)
    await run_sync(sessionmaker, FakeSource(d2), w2, kind="light")
    assert "account.account" not in [c[1] for c in w2.calls if c[0] == "import_records"]
    assert "account.account" in seen


async def test_only_one_run_at_a_time(sessionmaker):
    src, w = FakeSource(data()), FakeWriter()
    # Another holder of the lock, taken through the same function: a real advisory lock on Postgres (VO_TEST_PG_URL), the in-process set on
    # SQLite. Adding to _local_locks by hand only worked on SQLite (found 2026-12-18 running the suite on Postgres).
    async with runner.advisory_lock(sessionmaker.kw["bind"]) as held:
        assert held
        r = await run_sync(sessionmaker, src, w, kind="full")
    assert r.status == "already_running" and w.calls == []
    assert (await states(sessionmaker))[0] == []  # no run row for a refused start
    assert (await run_sync(sessionmaker, src, w, kind="full")).status == "ok"  # and the lock was released


async def test_kill_switch_stops_a_new_run_and_a_running_one(sessionmaker):
    async with sessionmaker() as s:
        s.add(AppSetting(key="sync", value={"enabled": False}))
        await s.commit()
    src, w = FakeSource(data()), FakeWriter()
    assert (await run_sync(sessionmaker, src, w)).status == "disabled" and w.calls == []
    async with sessionmaker() as s:
        row = await s.get(AppSetting, "sync")
        row.value = {"enabled": True}
        await s.commit()


async def test_kill_switch_thrown_between_pages_stops_the_run_and_keeps_the_cursor(sessionmaker, monkeypatch):
    src, w = FakeSource(data()), FakeWriter()
    real = runner._enabled

    async def enabled(sm):  # on until the first page is written, then the switch is thrown
        return not w.calls and await real(sm)

    monkeypatch.setattr(runner, "_enabled", enabled)
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=1)
    assert r.status == "failed"
    runs, _ = await states(sessionmaker)
    assert "kill switch" in runs[0].counts["_failure"]
    async with sessionmaker() as s:
        assert (await s.get(SyncCursor, "res.partner")).last_id == 1  # page 1 was committed, page 2 never started
    assert ("res.partner", 2) not in w.records


async def test_custom_fields_go_to_extra(sessionmaker):
    d = data()
    d["res.partner"][0]["x_studio_region"] = "West"
    src, w = FakeSource(d), FakeWriter()
    await run_sync(sessionmaker, src, w, kind="full")
    assert w.records[("res.partner", 1)]["extra"] == {"x_studio_region": "West"}


def _partners(n):
    return {"res.partner": [{"id": i, "write_date": f"2026-11-01 10:00:{i:02d}", "name": f"P{i}"} for i in range(1, n + 1)]}


async def test_open_errors_are_retried_in_chunks_not_in_one_call(sessionmaker, monkeypatch):
    # 5 moves went wrong once; the retry used to send all of them in ONE call (5,500 moves failed on the real mirror)
    monkeypatch.setattr(runner, "RETRY_CHUNK", 2)
    src, w = FakeSource(_partners(6)), FakeWriter()
    w.reject = {("res.partner", i) for i in range(1, 6)}
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "partial" and r.open_errors == 5
    w.reject = set()
    before = len(w.calls)
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "ok" and r.open_errors == 0
    retry_calls = [c for c in w.calls[before:] if c[0] == "import_records" and c[1] == "res.partner"][:3]
    assert [len(c[2]) for c in retry_calls] == [2, 2, 1] and [c[2] for c in retry_calls][0] == [1, 2]
    assert all(("res.partner", i) in w.records for i in range(1, 7))


async def test_a_mirror_that_refuses_everything_stops_the_run_instead_of_filling_the_error_list(sessionmaker, monkeypatch):
    # a wrong database name made every write fail: the run kept going, recorded thousands of errors and moved the cursors
    monkeypatch.setattr(runner, "REFUSAL_LIMIT", 3)
    src, w = FakeSource(_partners(10)), FakeWriter()
    w.reject = {("res.partner", i) for i in range(1, 11)}
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "failed"
    _, errs = await states(sessionmaker)
    assert len(errs) == 3  # it stopped at the limit
    async with sessionmaker() as s:
        assert await s.get(SyncCursor, "res.partner") is None  # nothing was skipped past
    w.reject = set()  # the setup is fixed: the next run loads everything
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "ok" and all(("res.partner", i) in w.records for i in range(1, 11))


async def test_refusals_with_accepted_writes_between_them_do_not_stop_the_run(sessionmaker, monkeypatch):
    monkeypatch.setattr(runner, "REFUSAL_LIMIT", 2)
    src, w = FakeSource(_partners(6)), FakeWriter()
    w.reject = {("res.partner", 1), ("res.partner", 3), ("res.partner", 5)}  # never two in a row
    r = await run_sync(sessionmaker, src, w, kind="full", page_size=10)
    assert r.status == "partial" and r.open_errors == 3
    assert {("res.partner", 2), ("res.partner", 4), ("res.partner", 6)} <= set(w.records)
