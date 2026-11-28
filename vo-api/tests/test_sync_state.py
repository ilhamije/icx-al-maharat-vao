from sqlalchemy import select

from app.models import IdMapRow, SyncCursor, SyncError, SyncRun


async def test_state_tables_round_trip(sessionmaker):
    async with sessionmaker() as s:
        run = SyncRun(kind="light")
        s.add(run)
        await s.flush()
        s.add_all([
            SyncCursor(model="account.move", write_date="2026-11-01 10:00:00.1", last_id=5, run_id=run.id),
            SyncError(run_id=run.id, model="account.move", source_id=7, reason="account 999 is not in the mirror yet"),
            IdMapRow(model="res.partner", source_id=6, local_id=15),
        ])
        await s.commit()
    async with sessionmaker() as s:
        run = (await s.execute(select(SyncRun))).scalar_one()
        assert run.status == "running" and run.finished_at is None
        assert (await s.get(SyncCursor, "account.move")).last_id == 5
        assert (await s.get(IdMapRow, ("res.partner", 6))).local_id == 15
        err = (await s.execute(select(SyncError))).scalar_one()
        assert err.resolved_at is None
