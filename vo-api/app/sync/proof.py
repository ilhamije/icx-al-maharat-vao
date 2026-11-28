"""S4: the proof (design section 6) and the stale flag.

After a run, the same numbers are read from the source and from the mirror and compared:
  * record counts per model (the mirror counts only records that came from the source and are not soft-deleted),
  * the trial balance: debit and credit per account (per account and month at level "full"), posted entries only,
  * at level "full": the open receivable and payable balance per account type,
  * open sync errors (a record that could not be written means the copy is not complete).
Both sides return the same shape (a "snapshot", see `Snapshot`), so the comparison is a pure function.

The stale flag is NOT stored: it is derived from the newest run that has a proof (status.py). A failed proof makes the data
stale, a later passing proof clears it, and there is no second place that could disagree.
A proof that could not be taken (the source or the mirror was unreachable) is recorded with ok = null and changes nothing.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.deps import audit
from app.models import SyncError, SyncRun, utcnow
from app.sync.specs import ORDERED
from app.sync.status import is_stale

log = logging.getLogger("vo.sync")

TOLERANCE = 0.005  # half a cent: both sides sum stored two-decimal amounts
MAX_LISTED = 50  # mismatches kept in the proof row (never the whole ledger)
RECEIVABLE_PAYABLE = ("asset_receivable", "liability_payable")
LIGHT_PROOF_MODELS = ("res.partner", "account.move", "account.move.line", "account.payment", "account.partial.reconcile")

# Snapshot = {
#   "counts":   {model: int},
#   "tb":       {"<account source id>" or "<account source id>|<YYYY-MM>": [debit, credit]},
#   "residual": {account_type: amount}          # level "full" only
#   "payments": {payment_type: amount}          # posted payments (in_process, paid): the same sum on both sides
#   "names":    {"<account source id>": "1100 Receivables"}   # source side only, for readable mismatches
# }
Snapshot = dict[str, Any]


@dataclass(frozen=True)
class ProofConfig:
    level: str = "light"  # light | full
    settle_retries: int = 1  # a second look before declaring a mismatch (an edit may have landed between the two reads)
    settle_seconds: float = 20.0
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep  # replaced in tests


def proof_models(level: str) -> list[str]:
    if level == "light":
        return list(LIGHT_PROOF_MODELS)
    return [s.model for s in ORDERED]


def level_for(kind: str) -> str:
    """A light run gets the cheap proof; full and bootstrap runs get the whole one."""
    return "light" if kind == "light" else "full"


def accumulate(level: str, lines: Iterable[tuple[int, str | None, float, float, float, bool, str | None]],
               account_types: dict[int, str]) -> tuple[dict[str, list[float]], dict[str, float]]:
    """Shared by the fakes: (account source id, date, debit, credit, residual, reconciled, account_type) of every POSTED line
    to the trial balance and the open receivable/payable totals. The real sides do this with a grouped query."""
    tb: dict[str, list[float]] = {}
    residual: dict[str, float] = {}
    for acc, date, debit, credit, res, reconciled, _ in lines:
        key = str(acc) if level == "light" else f"{acc}|{(date or 'none')[:7]}"
        cell = tb.setdefault(key, [0.0, 0.0])
        cell[0] += debit
        cell[1] += credit
        atype = account_types.get(acc)
        if atype in RECEIVABLE_PAYABLE and not reconciled:
            residual[atype] = residual.get(atype, 0.0) + res
    return tb, (residual if level == "full" else {})


def _differs(a: float, b: float) -> bool:
    return abs(a - b) > TOLERANCE


def _check(rows: list[dict], total: int) -> dict:
    return {"ok": total == 0, "n": total, "mismatches": rows[:MAX_LISTED]}


def compare(src: Snapshot, mir: Snapshot, *, open_errors: int) -> dict:
    """Pure comparison. `ok` is true only when every check passes."""
    count_rows = [
        {"model": m, "source": n, "mirror": mir["counts"].get(m)}
        for m, n in sorted(src["counts"].items())
        if mir["counts"].get(m) != n
    ]
    names = src.get("names", {})
    tb_rows = []
    for key in sorted(set(src["tb"]) | set(mir["tb"])):
        s = src["tb"].get(key, [0.0, 0.0])
        m = mir["tb"].get(key, [0.0, 0.0])
        if _differs(s[0], m[0]) or _differs(s[1], m[1]):
            acc = key.split("|")[0]
            tb_rows.append({"key": key, "account": names.get(acc, acc), "source": [round(s[0], 2), round(s[1], 2)],
                            "mirror": [round(m[0], 2), round(m[1], 2)]})
    res_rows = []
    for t in sorted(set(src.get("residual", {})) | set(mir.get("residual", {}))):
        s, m = src["residual"].get(t, 0.0), mir["residual"].get(t, 0.0)
        if _differs(s, m):
            res_rows.append({"account_type": t, "source": round(s, 2), "mirror": round(m, 2)})
    pay_rows = []
    for t in sorted(set(src.get("payments", {})) | set(mir.get("payments", {}))):
        s_, m_ = src.get("payments", {}).get(t, 0.0), mir.get("payments", {}).get(t, 0.0)
        if _differs(s_, m_):
            pay_rows.append({"payment_type": t, "source": round(s_, 2), "mirror": round(m_, 2)})
    checks = {
        "counts": _check(count_rows, len(count_rows)),
        "payments": _check(pay_rows, len(pay_rows)),
        "trial_balance": _check(tb_rows, len(tb_rows)),
        "residual": _check(res_rows, len(res_rows)),
        "errors": {"ok": open_errors == 0, "n": open_errors, "mismatches": []},
    }
    return {"ok": all(c["ok"] for c in checks.values()), "checks": checks,
            "totals": {"models": len(src["counts"]), "tb_cells": len(src["tb"])}}


async def _open_errors(sm: async_sessionmaker[AsyncSession]) -> int:
    async with sm() as s:
        return len((await s.execute(select(SyncError.id).where(SyncError.resolved_at.is_(None)))).all())


async def run_proof(sm: async_sessionmaker[AsyncSession], source, writer, *, run_id: int,
                    config: ProofConfig = ProofConfig()) -> dict:
    """Takes the proof, stores it on the run row, and writes an audit event when the data turns stale or recovers.
    Never raises for an unreachable side: the proof is then recorded with ok = null."""
    models = proof_models(config.level)
    attempts = 0
    try:
        while True:
            attempts += 1
            src = await asyncio.to_thread(source.proof_snapshot, config.level, models)
            mir = await asyncio.to_thread(writer.proof_snapshot, config.level, models)
            result = compare(src, mir, open_errors=await _open_errors(sm))
            if result["ok"] or attempts > config.settle_retries:
                break
            await config.sleep(config.settle_seconds)
    except Exception as exc:  # noqa: BLE001 - SourceError, WriterUnavailable, or a bug: the proof is "not taken", never "failed"
        log.warning("proof for run %s could not be taken: %s", run_id, type(exc).__name__)
        result = {"ok": None, "error": f"{type(exc).__name__}: {exc}"[:200], "checks": {}}
    result.update(level=config.level, attempts=attempts, checked_at=utcnow().isoformat())

    async with sm() as s:
        before = await is_stale(s)
        run = await s.get(SyncRun, run_id)
        run.proof = result
        await s.flush()
        after = await is_stale(s)
        if result["ok"] is not None and before != after:
            summary = {c: v["n"] for c, v in result["checks"].items() if not v["ok"]}
            audit(s, "sync_stale" if after else "sync_recovered",
                  detail={"run_id": run_id, "level": config.level, "failed_checks": summary})
        await s.commit()
    return result
