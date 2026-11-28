"""Local demo: the real sync runner reads Odoo `demo_src` and writes Odoo `demo_mirror` (both throwaway, synthetic).
Run from /Users/ilham/Runway/Work/al-maharat-vao/vao/vao-api:
    .venv/bin/python demo/demo_sync.py run [light|full]     one run, prints what happened
    .venv/bin/python demo/demo_sync.py state                the runner's own state tables
    .venv/bin/python demo/demo_sync.py proof [light|full]   take the proof only (source vs mirror), print the verdict
    .venv/bin/python demo/demo_sync.py reset                forget the state (cursors, id map)
State lives in a local SQLite file, not Postgres. API keys are read from files and never printed.
"""

import asyncio
import os
from dataclasses import replace
import sys
from pathlib import Path

os.environ.setdefault("VAO_DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("VAO_JWT_SECRET", "demo-secret-demo-secret-demo-secret-0123456789")

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.db import Base  # noqa: E402
from app.models import IdMapRow, SyncCursor, SyncError, SyncRun  # noqa: E402
from app.sync.proof import ProofConfig, run_proof  # noqa: E402
from app.sync.runner import run_sync  # noqa: E402
from app.sync.status import freshness  # noqa: E402
from app.sync.source import Json2Source  # noqa: E402
from app.sync.writer import Json2Writer  # noqa: E402

DIR = Path("/private/tmp/claude-501/demo")
BASE = "http://127.0.0.1:8169"


async def make_sm():
    engine = create_async_engine(f"sqlite+aiosqlite:///{DIR}/state.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def state(sm):
    async with sm() as s:
        runs = (await s.execute(select(SyncRun).order_by(SyncRun.id))).scalars().all()
        print("\nRUNS")
        for r in runs:
            print(f"  #{r.id} {r.kind:5} {r.status:8} {r.started_at:%H:%M:%S}")
        print("CURSORS")
        for c in (await s.execute(select(SyncCursor).order_by(SyncCursor.model))).scalars():
            print(f"  {c.model:28} up to {c.write_date} id {c.last_id}")
        ids = (await s.execute(select(IdMapRow.model))).scalars().all()
        print("ID MAP", {m: ids.count(m) for m in sorted(set(ids))})
        errs = (await s.execute(select(SyncError))).scalars().all()
        print("ERRORS", len(errs))
        for e in errs:
            print(f"  {e.model} {e.source_id} {'resolved' if e.resolved_at else 'OPEN'}: {e.reason}")


async def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "reset":
        (DIR / "state.db").unlink(missing_ok=True)
        print("state forgotten")
        return
    sm = await make_sm()
    if cmd == "state":
        await state(sm)
        return
    kind = sys.argv[2] if len(sys.argv) > 2 else "full"
    src = Json2Source(BASE, "demo_src", (DIR / "demo_src.key").read_text().strip())
    wr = Json2Writer(BASE, "demo_mirror", (DIR / "demo_mirror.key").read_text().strip())
    cfg = ProofConfig(settle_retries=0)
    if cmd == "proof":
        async with sm() as s:
            run = SyncRun(kind="proof", status="ok")
            s.add(run)
            await s.commit()
            run_id = run.id
        await show_proof(sm, await run_proof(sm, src, wr, run_id=run_id, config=replace(cfg, level=kind)))
        return
    res = await run_sync(sm, src, wr, kind=kind, page_size=int(os.environ.get("PAGE", "5")), proof=cfg)
    print(f"RUN #{res.run_id}: {res.status}  open errors: {res.open_errors}")
    for model, c in res.counts.items():
        print(f"  {model:28} created {c['created']:3}  updated {c['updated']:3}  skipped {c['skipped']:3}  errors {c['errors']}")
    await state(sm)
    async with sm() as s:
        run = await s.get(SyncRun, res.run_id)
    await show_proof(sm, run.proof)


async def show_proof(sm, proof):
    print("\nPROOF", {k: proof.get(k) for k in ("ok", "level", "attempts", "error")})
    for name, c in (proof.get("checks") or {}).items():
        print(f"  {name:14} {'ok' if c['ok'] else 'FAILED'} ({c['n']})", c["mismatches"][:3] if not c["ok"] else "")
    async with sm() as s:
        f = await freshness(s)
    print("FRESHNESS", f.state, "data_time", f.data_time, "stale_since", f.stale_since)


asyncio.run(main())
