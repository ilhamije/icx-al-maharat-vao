"""The sync runner (design sections 3, 6, 7): cursors, overlap, keyset paging, errors, one run at a time.

One pass per model in load order. A page is read from the source, mapped, written to the mirror, and only then are the
id map and the cursor committed in our own Postgres: a crash anywhere re-reads at most one page, and writing is
idempotent (the mirror skips a record whose source write date it already has).
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.jobs import finish_job, start_job, update_job
from app.models import AppSetting, IdMapRow, SyncCursor, SyncError, SyncRun, utcnow
from app.sync.mapper import SYSTEM_KEYS, DictIdMap, Mapped, Unresolved, map_move, map_record, ref_id
from app.sync.proof import ProofConfig, level_for, run_proof
from app.sync.source import Cursor, Source, SourceError, after_key, parse_dt
from app.sync.specs import ORDERED, SPECS, ModelSpec
from app.sync.writer import Writer, WriterRejected, WriterUnavailable

log = logging.getLogger("vo.sync")

OVERLAP = timedelta(minutes=2)
PAGE_SIZE = 500
RETRY_CHUNK = 200  # open errors are read and written this many at a time: one call with thousands of moves failed on the mirror
REFUSAL_LIMIT = 50  # this many refused rows in a row with no write accepted between = the mirror or the setup is wrong, not the data
LOCK_KEY = 7_204_001  # arbitrary, one per deployment
LIGHT_MODELS = frozenset({"res.partner", "account.move", "account.move.line", "account.payment", "account.partial.reconcile"})
RECONCILE_MODEL = "account.partial.reconcile"
SETTING_KEY = "sync"  # app_settings value {"enabled": false} stops the worker without a deploy
# To-dos (mail.activity) are copied by their own pass, outside SPECS: they are an extra, so a problem with them is an error row and
# never fails a run or touches the proof. A to-do on a record the mirror holds (contact, entry, payment) is attached to that record;
# a to-do on any other model (the client's own cash request, shipments, employees...) is attached to a small reference record in
# the mirror (vo.source.record) that carries the name, so it shows in the Activity list with the right "linked to".
ACTIVITY_MODEL = "mail.activity"
ACTIVITY_FIELDS = ("summary", "note", "date_deadline", "res_model", "res_id", "res_name", "user_id", "activity_type_id")
ACTIVITY_PARENTS = frozenset({"res.partner", "account.move", "account.payment"})


@dataclass(frozen=True)
class DriftConfig:
    """The nightly deletion and drift pass (design section 6). It runs at the end of a full or bootstrap run. A light run only
    looks for deletions, and only in a model the mirror holds more of than the source (`_light_deletions`)."""

    max_delete_fraction: float = 0.2  # more soft-deletes than this share of a model is refused (a source that answers
    min_guard: int = 100  # with a partial list must not wipe the mirror); up to this many are always allowed
    page: int = 5000
    chunk: int = 500


@dataclass
class RunResult:
    status: str  # ok | partial | failed | already_running | disabled
    run_id: int | None = None
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    open_errors: int = 0


_local_locks: set[int] = set()  # fallback for databases without advisory locks (the SQLite tests)


@asynccontextmanager
async def advisory_lock(engine: AsyncEngine):
    """Yields True if this process holds the lock. Postgres session lock on its own connection (a pooled session
    connection would hand the lock to whoever gets that connection next)."""
    if engine.dialect.name != "postgresql":
        got = LOCK_KEY not in _local_locks
        if got:
            _local_locks.add(LOCK_KEY)
        try:
            yield got
        finally:
            if got:
                _local_locks.discard(LOCK_KEY)
        return
    async with engine.connect() as conn:
        got = bool((await conn.execute(text("select pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar())
        try:
            yield got
        finally:
            if got:
                await conn.execute(text("select pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            await conn.rollback()


def _shift(write_date: str, delta: timedelta) -> str:
    return (parse_dt(write_date) - delta).strftime("%Y-%m-%d %H:%M:%S.%f")


def _extra_names(known: list[str], spec: ModelSpec) -> list[str]:
    """Custom fields (x_...) the spec does not list: kept in x_source_extra instead of being lost. Only custom names:
    reading every field of a model would also read heavy computed ones."""
    have = set(spec.read_fields()) | set(spec.fields) | SYSTEM_KEYS
    return sorted(n for n in known if n.startswith("x_") and n not in have)


class _Ctx:
    def __init__(self, sm: async_sessionmaker[AsyncSession], source: Source, writer: Writer, run_id: int,
                 ids: DictIdMap, page_size: int):
        self.sm, self.source, self.writer, self.run_id, self.ids, self.page_size = sm, source, writer, run_id, ids, page_size
        self.counts: dict[str, dict[str, int]] = {}
        self.extras: dict[str, list[str]] = {}
        self.stored: list[dict] = []  # values to reapply after the reconciliations of this run were imported
        self.sent_moves: set[int] = set()
        self.refused_streak = 0  # rows refused one after another since the last accepted write
        self.forced_moves: set[int] = set()  # moves the drift pass already resent in this run
        self.src_ids: dict[str, set[int]] = {}  # ids present in the source, per model, from the drift pass
        self.logins: dict[int, str] = {}  # source user id -> login, read once per run for the to-do assignees

    def count(self, model: str, key: str, n: int = 1):
        c = self.counts.setdefault(model, {"created": 0, "updated": 0, "skipped": 0, "errors": 0})
        c[key] = c.get(key, 0) + n  # "deleted" and "repaired" appear only when the drift pass did something


# ---------------------------------------------------------------------------------------------- state helpers
async def _enabled(sm) -> bool:
    async with sm() as s:
        row = await s.get(AppSetting, SETTING_KEY)
        return not (row and row.value.get("enabled") is False)


async def _load_ids(sm) -> DictIdMap:
    # Whole map in memory: fine for phase 1; page it per model if the table passes a few million rows.
    async with sm() as s:
        rows = (await s.execute(select(IdMapRow).where(IdMapRow.deleted_at.is_(None)))).scalars().all()
    return DictIdMap({(r.model, r.source_id): r.local_id for r in rows})


async def _record_error(ctx: _Ctx, model: str, source_id: int, reason: str):
    ctx.count(model, "errors")
    async with ctx.sm() as s:
        row = (await s.execute(select(SyncError).where(
            SyncError.model == model, SyncError.source_id == source_id, SyncError.resolved_at.is_(None)))).scalar_one_or_none()
        if row:
            row.reason, row.run_id, row.at = reason[:500], ctx.run_id, utcnow()
        else:
            s.add(SyncError(run_id=ctx.run_id, model=model, source_id=source_id, reason=reason[:500]))
        await s.commit()


async def _resolve_errors(s: AsyncSession, model: str, source_ids: list[int]):
    if not source_ids:
        return
    rows = (await s.execute(select(SyncError).where(
        SyncError.model == model, SyncError.source_id.in_(source_ids), SyncError.resolved_at.is_(None)))).scalars().all()
    for r in rows:
        r.resolved_at = utcnow()


async def _open_error_ids(sm, model: str) -> list[int]:
    async with sm() as s:
        return list((await s.execute(select(SyncError.source_id).where(
            SyncError.model == model, SyncError.resolved_at.is_(None), SyncError.source_id > 0)
            .order_by(SyncError.source_id))).scalars())  # id 0 = a pass-level error (the drift guard), not a record


async def _get_cursor(sm, model: str) -> Cursor | None:
    async with sm() as s:
        c = await s.get(SyncCursor, model)
    return Cursor(c.write_date, c.last_id) if c and c.write_date else None


# ---------------------------------------------------------------------------------------------- writing a batch
async def _write(ctx: _Ctx, call, rows: list[dict], model: str, guard: bool = True) -> list[tuple[dict, dict]]:
    """Writes rows; a refused batch is retried row by row so one bad record does not block the others.
    Returns [(row, result)] for the rows that went in; refused rows become errors."""
    if not rows:
        return []
    try:
        res = await asyncio.to_thread(call, rows)
        ctx.refused_streak = 0
        return list(zip(rows, res, strict=True))
    except WriterRejected as exc:
        if len(rows) == 1:
            await _record_error(ctx, model, rows[0]["source_id"], f"mirror refused: {exc}")
            ctx.refused_streak += 1
            if guard and ctx.refused_streak >= REFUSAL_LIMIT:  # not in a retry: records that failed before often fail together
                # A wrong database name once made the mirror refuse every row, and the run recorded thousands of errors and
                # moved the cursors on. Stop instead: the errors recorded so far stay open and are retried by the next run.
                raise WriterUnavailable(f"the mirror refused {ctx.refused_streak} rows in a row, last: {model} {exc}")
            return []
    out: list[tuple[dict, dict]] = []
    for row in rows:
        out += await _write(ctx, call, [row], model, guard)
    return out


async def _write_batch(ctx: _Ctx, spec: ModelSpec, recs: list[dict], *, force: bool = False,
                       final: bool = False, guard: bool = True) -> list[dict]:
    """Map, write and record one batch of source records. Returns the records still waiting for an optional reference
    (never when `final`: then an unresolved reference is an error)."""
    if not recs:
        return []
    line_spec = next((s for s in SPECS.values() if s.parent == spec.model), None) if spec.importer == "moves" else None
    lines_by_parent: dict[int, list[dict]] = {}
    if line_spec:
        extra_l = _extra_names_for(ctx, line_spec)
        for ln in await asyncio.to_thread(
            ctx.source.read_children, line_spec.model, line_spec.parent_field, [r["id"] for r in recs],
            sorted({*line_spec.read_fields(), *extra_l}),
        ):
            lines_by_parent.setdefault(ref_id(ln[line_spec.parent_field]), []).append(ln)
    use = replace(spec, optional_refs=frozenset()) if final else spec
    use_line = replace(line_spec, optional_refs=frozenset()) if (line_spec and final) else line_spec
    rows: list[dict] = []
    waiting: list[dict] = []
    for rec in recs:
        try:
            if line_spec:
                m: Mapped = map_move(use, use_line, rec, lines_by_parent.get(rec["id"], []), ctx.ids,
                                     _extra_names_for(ctx, spec), _extra_names_for(ctx, line_spec))
            else:
                m = map_record(use, rec, ctx.ids, _extra_names_for(ctx, spec))
        except Unresolved as exc:
            await _record_error(ctx, spec.model, rec["id"], str(exc))
            continue
        if m.pending:
            waiting.append(rec)
        if force:
            m.row["force"] = True
            for ln in m.row.get("lines", []):
                ln["force"] = True
        rows.append(m.row)

    if spec.importer == "moves":
        results = await _write(ctx, lambda r: ctx.writer.import_moves(r, ctx.run_id), rows, spec.model, guard)
    elif spec.importer == "payments":
        results = await _write(ctx, lambda r: ctx.writer.import_payments(r, ctx.run_id), rows, spec.model, guard)
    else:
        results = await _write(ctx, lambda r: ctx.writer.import_records(spec.model, r, ctx.run_id), rows, spec.model, guard)

    async with ctx.sm() as s:
        for row, res in results:
            ctx.count(spec.model, res["action"])
            ctx.ids.set(spec.model, res["source_id"], res["local_id"])
            await s.merge(IdMapRow(model=spec.model, source_id=res["source_id"], local_id=res["local_id"],
                                   deleted_at=None))
            for lr in res.get("lines", []):
                ctx.ids.set("account.move.line", lr["source_id"], lr["local_id"])
                await s.merge(IdMapRow(model="account.move.line", source_id=lr["source_id"], local_id=lr["local_id"],
                                       deleted_at=None))
            if spec.importer == "moves":
                ctx.sent_moves.add(res["source_id"])
                if row.get("stored"):
                    ctx.stored.append({"model": "account.move", "source_id": row["source_id"], "stored": row["stored"]})
                for ln in row.get("lines", []):
                    if ln.get("stored"):
                        ctx.stored.append({"model": "account.move.line", "source_id": ln["source_id"],
                                           "stored": ln["stored"]})
        # an error is resolved only when the record is written and has nothing left waiting
        waiting_ids = {r["id"] for r in waiting}
        await _resolve_errors(s, spec.model, [res["source_id"] for _, res in results if res["source_id"] not in waiting_ids])
        await s.commit()
    return waiting


def _extra_names_for(ctx: _Ctx, spec: ModelSpec) -> list[str]:
    if spec.model not in ctx.extras:
        known = ctx.source.fields_get(spec.model)
        ctx.extras[spec.model] = _extra_names(known, spec)
    return ctx.extras[spec.model]


def _fields_for(ctx: _Ctx, spec: ModelSpec) -> list[str]:
    return sorted({*spec.read_fields(), *_extra_names_for(ctx, spec)})


# ---------------------------------------------------------------------------------------------- one model
async def _retry_open_errors(ctx: _Ctx, spec: ModelSpec):
    """A record that failed before (a reference was missing, the mirror refused it) is read again by id, because the
    overlap window would not reach it. Records that are gone from the source stop being errors.
    Done in chunks: thousands of moves in one call to the mirror failed (one request, one transaction)."""
    if spec.parent:
        return  # a line's errors are recorded against its move
    ids = await _open_error_ids(ctx.sm, spec.model)
    for i in range(0, len(ids), RETRY_CHUNK):
        if not await _enabled(ctx.sm):
            raise _Stopped()
        chunk = ids[i : i + RETRY_CHUNK]
        recs = await asyncio.to_thread(ctx.source.read_ids, spec.model, _fields_for(ctx, spec), chunk)
        found = {r["id"] for r in recs}
        async with ctx.sm() as s:
            await _resolve_errors(s, spec.model, [x for x in chunk if x not in found])  # deleted in the source
            await s.commit()
        await _write_batch(ctx, spec, recs, force=True, final=True, guard=False)


async def _save_cursor(ctx: _Ctx, model: str, last: Cursor):
    async with ctx.sm() as s:
        row = await s.get(SyncCursor, model)
        if row is None:
            s.add(SyncCursor(model=model, write_date=last.write_date, last_id=last.id, run_id=ctx.run_id))
        elif not row.write_date or after_key(last) > after_key(Cursor(row.write_date, row.last_id)):
            row.write_date, row.last_id, row.run_id, row.updated_at = last.write_date, last.id, ctx.run_id, utcnow()
        await s.commit()


async def _pass_model(ctx: _Ctx, spec: ModelSpec):
    await _retry_open_errors(ctx, spec)
    cur = await _get_cursor(ctx.sm, spec.model)
    after = Cursor(_shift(cur.write_date, OVERLAP), 0) if cur else None
    fields = _fields_for(ctx, spec)
    waiting: list[dict] = []
    while True:
        if not await _enabled(ctx.sm):
            raise _Stopped()
        recs = await asyncio.to_thread(ctx.source.page, spec.model, fields, after, ctx.page_size)
        if not recs:
            break
        if spec.parent:
            await _lines_changed(ctx, spec, recs)
        else:
            waiting += await _write_batch(ctx, spec, recs)
        last = Cursor(recs[-1]["write_date"], recs[-1]["id"])
        await _save_cursor(ctx, spec.model, last)
        after = last
        if len(recs) < ctx.page_size:
            break
    if waiting:  # optional references (a partner's parent) that were not there yet: now the model is complete
        await _write_batch(ctx, spec, waiting, force=True, final=True)


async def _lines_changed(ctx: _Ctx, line_spec: ModelSpec, recs: list[dict]):
    """Lines travel inside their move. A changed line makes the worker resend its whole move (unless this run already did)."""
    move_spec = SPECS[line_spec.parent]
    parents = sorted({ref_id(r.get(line_spec.parent_field)) for r in recs} - {None} - ctx.sent_moves)
    if not parents:
        return
    moves = await asyncio.to_thread(ctx.source.read_ids, move_spec.model, _fields_for(ctx, move_spec), parents)
    await _write_batch(ctx, move_spec, moves)


class _Stopped(Exception):
    pass


# ---------------------------------------------------------------------------------------------- the run
async def run_sync(
    sm: async_sessionmaker[AsyncSession],
    source: Source,
    writer: Writer,
    *,
    kind: str = "light",
    triggered_by=None,
    page_size: int = PAGE_SIZE,
    proof: ProofConfig | None = None,
    drift: DriftConfig | None = DriftConfig(),
    activities: bool = False,
) -> RunResult:
    """kind: light (the models that change all day) | full | bootstrap (all models). One run at a time.
    proof: if given, the mirror is compared with the source after the run (see app/sync/proof.py); a failed proof makes
    the data stale. The scheduler must pass it; None is for tests that do not care.
    drift: the deletion and drift pass that closes a full or bootstrap run (a light run: deletions only); None switches it off.
    activities: also copy the to-dos (off by default: needs the mirror's vo_core with import_activities)."""
    engine = sm.kw["bind"]
    async with advisory_lock(engine) as got:
        if not got:
            return RunResult("already_running")
        if not await _enabled(sm):
            return RunResult("disabled")
        async with sm() as s:
            run = SyncRun(kind=kind, triggered_by=triggered_by)
            s.add(run)
            await s.commit()
            run_id = run.id
        ctx = _Ctx(sm, source, writer, run_id, await _load_ids(sm), page_size)
        status, failure = "ok", None
        todo = [spec for spec in ORDERED if not (kind == "light" and spec.model not in LIGHT_MODELS)]
        # one job row per run for the Office floor: the total is the number of models this run reads, which it really knows
        job_id = await start_job(sm, process="sync", agent="worker", tool="odoo_read", total=len(todo) + (0 if kind == "light" else 1),
                                 ref=f"sync_run:{run_id}", requested_by=triggered_by)
        try:
            for n, spec in enumerate(todo):
                await update_job(sm, job_id, step=spec.model, done=n)
                await _pass_model(ctx, spec)
                if spec.model == RECONCILE_MODEL:
                    await _restore(ctx)
            if activities:
                await update_job(sm, job_id, step=ACTIVITY_MODEL, done=len(todo))
                await _activities_step(ctx, kind, drift)
            if kind == "light" and drift is not None:
                await _light_deletions(ctx, drift)
            elif drift is not None:
                await update_job(sm, job_id, step="drift_check", done=len(todo))
                await _drift_pass(ctx, drift)
                await _restore(ctx)  # moves the pass resent
        except _Stopped:
            status, failure = "failed", "stopped by the kill switch"
        except (SourceError, WriterUnavailable) as exc:
            status, failure = "failed", str(exc)
        except Exception as exc:  # noqa: BLE001 - a bug must end the run visibly, not leave it "running"
            log.exception("sync run %s crashed", run_id)
            status, failure = "failed", f"{type(exc).__name__}: {exc}"[:300]
        async with sm() as s:
            open_errors = len((await s.execute(select(SyncError.id).where(SyncError.resolved_at.is_(None)))).all())
            row = await s.get(SyncRun, run_id)
            if status == "ok" and open_errors:
                status = "partial"
            counts: dict[str, Any] = dict(ctx.counts)
            if failure:
                counts["_failure"] = failure
            row.status, row.finished_at, row.counts = status, utcnow(), counts
            await s.commit()
        await finish_job(sm, job_id, ok=status in ("ok", "partial"), error=failure and failure.split(":")[0])
        if proof is not None and status in ("ok", "partial"):  # a failed run is "behind", not "wrong": no proof
            await run_proof(sm, source, writer, run_id=run_id, config=replace(proof, level=level_for(kind)))
        return RunResult(status, run_id, ctx.counts, open_errors)


async def _restore(ctx: _Ctx):
    """Importing reconciliations makes Odoo recompute residuals: put the source's stored values back (design section 12)."""
    for i in range(0, len(ctx.stored), 500):
        await asyncio.to_thread(ctx.writer.restore_stored, ctx.stored[i : i + 500])
    ctx.stored.clear()


# ---------------------------------------------------------------------------------------------- to-dos
def _ref_name(value: Any) -> str:
    """The display name of a many2one as the source prints it ([id, name]); empty if there is none."""
    if isinstance(value, (list, tuple)) and len(value) > 1 and value[1]:
        return str(value[1])
    return ""


async def _logins(ctx: _Ctx, user_ids: set[int]) -> dict[int, str]:
    need = sorted(i for i in user_ids if i not in ctx.logins)
    for i in range(0, len(need), 200):
        for r in await asyncio.to_thread(ctx.source.read_ids, "res.users", ["login"], need[i : i + 200]):
            ctx.logins[r["id"]] = r.get("login") or ""
    for i in need:
        ctx.logins.setdefault(i, "")
    return ctx.logins


async def _write_activities(ctx: _Ctx, recs: list[dict], *, force: bool = False, guard: bool = True) -> None:
    """Maps and writes a batch of source to-dos. The assignee travels as a login: the mirror matches it to its own user
    (to-dos of people without a mirror user are skipped there). A to-do on a record the mirror holds carries its LOCAL id; any
    other carries `ref` (model, source id, name) and the mirror attaches it to a reference record."""
    if not recs:
        return
    logins = await _logins(ctx, {u for u in (ref_id(r.get("user_id")) for r in recs) if u is not None})
    rows: list[dict] = []
    for rec in recs:
        model, res_id = rec.get("res_model"), rec.get("res_id")
        if not model or not res_id:
            ctx.count(ACTIVITY_MODEL, "skipped")  # a to-do that is not linked to any record
            continue
        ref = None
        if model in ACTIVITY_PARENTS:
            local = ctx.ids.get(model, int(res_id))
            if local is None:
                await _record_error(ctx, ACTIVITY_MODEL, rec["id"], f"{model} {res_id} is not in the mirror yet")
                continue
        else:
            local = None
            ref = {"model": model, "id": int(res_id), "name": rec.get("res_name") or f"{model},{res_id}"}
        uid = ref_id(rec.get("user_id"))
        row = {
            "source_id": int(rec["id"]),
            "source_write_date": rec["write_date"],
            "values": {"summary": rec.get("summary") or False, "note": rec.get("note") or False,
                       "date_deadline": rec.get("date_deadline") or False, "res_model": model, "res_id": local},
            "ref": ref,
            "user_login": logins.get(uid, "") if uid is not None else "",
            "user_name": _ref_name(rec.get("user_id")),
            "type_name": _ref_name(rec.get("activity_type_id")),
        }
        if force:
            row["force"] = True
        rows.append(row)
    results = await _write(ctx, lambda r: ctx.writer.import_activities(r, ctx.run_id), rows, ACTIVITY_MODEL, guard)
    async with ctx.sm() as s:
        for _, res in results:
            ctx.count(ACTIVITY_MODEL, res["action"])
        await _resolve_errors(s, ACTIVITY_MODEL, [res["source_id"] for _, res in results])
        await s.commit()


async def _pass_activities(ctx: _Ctx) -> None:
    cur = await _get_cursor(ctx.sm, ACTIVITY_MODEL)
    after = Cursor(_shift(cur.write_date, OVERLAP), 0) if cur else None
    fields = sorted(ACTIVITY_FIELDS)
    while True:
        if not await _enabled(ctx.sm):
            raise _Stopped()
        recs = await asyncio.to_thread(ctx.source.page, ACTIVITY_MODEL, fields, after, ctx.page_size)
        if not recs:
            break
        await _write_activities(ctx, recs)
        last = Cursor(recs[-1]["write_date"], recs[-1]["id"])
        await _save_cursor(ctx, ACTIVITY_MODEL, last)
        after = last
        if len(recs) < ctx.page_size:
            break


async def _activities_drift(ctx: _Ctx, cfg: DriftConfig, *, resend: bool) -> None:
    """A to-do that was done or cancelled in the source disappears there; here it is removed from the mirror, so nobody sees an
    open to-do that is closed. Every run does this (it is cheap); a full run also sends again the ones the mirror lacks."""
    src = await asyncio.to_thread(_collect_source, ctx.source, ACTIVITY_MODEL, cfg.page)
    mir = await asyncio.to_thread(_collect_mirror, ctx.writer, ACTIVITY_MODEL, cfg.page)
    live = {i for i, m in mir.items() if not m["deleted"]}
    gone = sorted(live - src.keys())
    if gone:
        await _soft_delete(ctx, ACTIVITY_MODEL, gone, len(live), cfg)
    else:
        async with ctx.sm() as s:
            await _resolve_errors(s, ACTIVITY_MODEL, [0])
            await s.commit()
    if resend:
        again = sorted(i for i in src if i not in mir or not _same_second(src[i], mir[i]["write_date"]))
        for i in range(0, len(again), cfg.chunk):
            recs = await asyncio.to_thread(ctx.source.read_ids, ACTIVITY_MODEL, sorted(ACTIVITY_FIELDS), again[i : i + cfg.chunk])
            await _write_activities(ctx, recs, force=True, guard=False)


async def _activities_step(ctx: _Ctx, kind: str, drift: DriftConfig | None) -> None:
    """Never lets the to-dos fail the run: a problem is one error row (source id 0) that a later good run resolves."""
    try:
        await _pass_activities(ctx)
        await _activities_drift(ctx, drift or DriftConfig(), resend=kind != "light")
    except _Stopped:
        raise
    except Exception as exc:  # noqa: BLE001 - the books come first; the to-dos are retried by the next run
        log.warning("to-do sync failed: %s", exc)
        await _record_error(ctx, ACTIVITY_MODEL, 0, f"to-dos not copied: {type(exc).__name__}: {exc}")


# ---------------------------------------------------------------------------------------------- deletion and drift (S5)
def _same_second(a: str, b: str) -> bool:
    return (a or "")[:19] == (b or "")[:19]


def _collect_source(source: Source, model: str, page: int) -> dict[int, str]:
    out: dict[int, str] = {}
    after = 0
    while True:
        rows = source.versions(model, after, page)
        out.update(rows)
        if len(rows) < page:
            return out
        after = rows[-1][0]


def _collect_mirror(writer: Writer, model: str, page: int) -> dict[int, dict]:
    out: dict[int, dict] = {}
    after = 0
    while True:
        rows = writer.versions(model, after, page)
        out.update({r["source_id"]: r for r in rows})
        if len(rows) < page:
            return out
        after = rows[-1]["source_id"]


async def _resend(ctx: _Ctx, spec: ModelSpec, ids: list[int], chunk: int) -> int:
    """Reads these records again and writes them with `force`, so the mirror rewrites them even if it thinks it has the version."""
    done = 0
    for i in range(0, len(ids), chunk):
        recs = await asyncio.to_thread(ctx.source.read_ids, spec.model, _fields_for(ctx, spec), ids[i : i + chunk])
        await _write_batch(ctx, spec, recs, force=True, final=True, guard=False)
        done += len(recs)
        if spec.importer == "moves" and not spec.parent:
            ctx.forced_moves.update(r["id"] for r in recs)
    return done


def _too_many(gone: int, live: int, cfg: DriftConfig) -> bool:
    return gone > max(cfg.min_guard, cfg.max_delete_fraction * live)


async def _soft_delete(ctx: _Ctx, model: str, gone: list[int], live: int, cfg: DriftConfig) -> None:
    """Flags records that are no longer in the source. Refuses a suspiciously large batch: that is an error row, not a purge."""
    if _too_many(len(gone), live, cfg):
        await _record_error(ctx, model, 0, f"drift pass refused to soft-delete {len(gone)} of {live} records "
                            "(the source may have answered with a partial list); nothing was deleted")
        return
    await asyncio.to_thread(ctx.writer.mark_deleted, model, gone)
    async with ctx.sm() as s:
        for sid in gone:
            row = await s.get(IdMapRow, (model, sid))
            if row:
                row.deleted_at = utcnow()
        await _resolve_errors(s, model, [0])
        await s.commit()
    ctx.count(model, "deleted", len(gone))


async def _drift_model(ctx: _Ctx, spec: ModelSpec, cfg: DriftConfig) -> None:
    src = await asyncio.to_thread(_collect_source, ctx.source, spec.model, cfg.page)
    mir = await asyncio.to_thread(_collect_mirror, ctx.writer, spec.model, cfg.page)
    ctx.src_ids[spec.model] = set(src)
    live = {i for i, m in mir.items() if not m["deleted"]}
    gone = sorted(live - src.keys())
    again = sorted(i for i in src if i not in mir or mir[i]["deleted"]  # never arrived, or flagged deleted and back
                   or not _same_second(src[i], mir[i]["write_date"]))  # a version the incremental pass missed

    if spec.parent:  # a line: the move carries its lines, so every difference becomes "send that move again"
        parents = ctx.src_ids.get(spec.parent, set())
        move_ids = {mir[i]["parent"] for i in gone if mir[i].get("parent")}  # lines that are gone: the mirror knows the move
        if again:
            for i in range(0, len(again), cfg.chunk):
                rows = await asyncio.to_thread(ctx.source.read_ids, spec.model, [spec.parent_field], again[i : i + cfg.chunk])
                move_ids.update(ref_id(r[spec.parent_field]) for r in rows)
        todo = sorted(m for m in move_ids if m in parents and m not in ctx.forced_moves)
        n = await _resend(ctx, SPECS[spec.parent], todo, cfg.chunk)
        if n:
            ctx.count(spec.parent, "repaired", n)
        # lines of a move that is gone from the source go with it: flagged, so the mirror's counts match the source's.
        # (A line removed from a live move was removed by the resend above.)
        orphans = [i for i in gone if mir[i].get("parent") not in parents]
        if orphans:
            await _soft_delete(ctx, spec.model, orphans, len(live), cfg)
        return

    if gone:
        await _soft_delete(ctx, spec.model, gone, len(live), cfg)
    else:
        async with ctx.sm() as s:
            await _resolve_errors(s, spec.model, [0])
            await s.commit()
    todo = [i for i in again if not (spec.importer == "moves" and i in ctx.forced_moves)]
    n = await _resend(ctx, spec, todo, cfg.chunk)
    if n:
        ctx.count(spec.model, "repaired", n)


async def _light_deletions(ctx: _Ctx, cfg: DriftConfig) -> None:
    """Deletions between two nightly passes. A deleted record never shows up in a page (there is nothing left to read), so without
    this one deleted payment kept the proof red, and its money in the mirror, until the next full run (seen 14 and 15 Dec 2026).
    The ids are compared only for a model the mirror holds MORE of than the source; with equal counts this costs one count per
    model. Missing records and missed versions stay the nightly pass's work."""
    specs = [s for s in ORDERED if s.model in LIGHT_MODELS and not s.parent]
    held = (await asyncio.to_thread(ctx.writer.proof_snapshot, "light", [s.model for s in specs]))["counts"]
    for spec in specs:
        if not await _enabled(ctx.sm):
            raise _Stopped()
        if held.get(spec.model, 0) <= await asyncio.to_thread(ctx.source.count, spec.model):
            async with ctx.sm() as s:  # a refused deletion (id 0) is over once the source answers in full again
                await _resolve_errors(s, spec.model, [0])
                await s.commit()
            continue
        src = await asyncio.to_thread(_collect_source, ctx.source, spec.model, cfg.page)
        mir = await asyncio.to_thread(_collect_mirror, ctx.writer, spec.model, cfg.page)
        live = {i for i, m in mir.items() if not m["deleted"]}
        gone = sorted(live - src.keys())
        if not gone:
            continue
        line_spec = next((s for s in SPECS.values() if s.parent == spec.model), None)
        if line_spec and not _too_many(len(gone), len(live), cfg):
            # the lines go first: if the run breaks in between, the move still counts as extra and the next run does both again
            lines = await asyncio.to_thread(_collect_mirror, ctx.writer, line_spec.model, cfg.page)
            live_lines = {i for i, m in lines.items() if not m["deleted"]}
            gone_moves = set(gone)
            orphans = sorted(i for i in live_lines if lines[i].get("parent") in gone_moves)
            if orphans:
                await _soft_delete(ctx, line_spec.model, orphans, len(live_lines), cfg)
        await _soft_delete(ctx, spec.model, gone, len(live), cfg)


async def _drift_pass(ctx: _Ctx, cfg: DriftConfig) -> None:
    """Compares the id and version of every record in the source with what the mirror holds (design section 6):
    gone from the source -> soft-deleted; missing, flagged deleted, or a different version -> read again and rewritten.
    Lines are compared too; a difference sends the whole move again."""
    for spec in ORDERED:
        if not await _enabled(ctx.sm):
            raise _Stopped()
        await _drift_model(ctx, spec, cfg)
