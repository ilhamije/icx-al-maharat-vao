"""Writing the mirror. The mirror is our own Odoo Community with the vo_core module; only this module talks to it."""

import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

PAID_STATES = ("in_process", "paid")  # a payment counts in the proof once it is posted


class WriterRejected(Exception):
    """The mirror refused these rows (a bad record). The runner retries them one by one and records an error."""


class WriterUnavailable(Exception):
    """The mirror could not be reached or failed: the run stops, nothing is recorded against a record."""


class Writer(Protocol):
    def import_records(self, model: str, rows: list[dict], batch_id: int) -> list[dict]: ...
    def import_moves(self, rows: list[dict], batch_id: int) -> list[dict]: ...
    def import_payments(self, rows: list[dict], batch_id: int) -> list[dict]: ...
    def import_activities(self, rows: list[dict], batch_id: int) -> list[dict]: ...
    def restore_stored(self, items: list[dict]) -> int: ...
    def proof_snapshot(self, level: str, models: list[str]) -> dict: ...
    def versions(self, model: str, after_id: int, limit: int) -> list[dict]:
        """What the mirror holds per source id, ordered by source id: {source_id, write_date, deleted, parent}.
        `parent` is the source id of the move for a line, else None. For the nightly deletion and drift pass."""
        ...

    def mark_deleted(self, model: str, source_ids: list[int]) -> int:
        """Soft delete: flag the records, never remove them. Returns how many were flagged."""
        ...


class FakeWriter:
    """In-memory mirror for tests. Mimics vo_core: same source_write_date (to the second) is a skip unless `force`."""

    def __init__(self):
        self.records: dict[tuple[str, int], dict] = {}
        self.local_ids: dict[tuple[str, int], int] = {}
        self.calls: list[tuple] = []
        self.restored: list[dict] = []
        self.reject: set[tuple[str, int]] = set()  # (model, source_id) the mirror refuses
        self.fail_after: int | None = None  # raise WriterUnavailable once this many write calls were made
        self.deleted: set[tuple[str, int]] = set()  # soft-deleted (model, source_id)
        self.drift_calls: list[tuple] = []  # versions / mark_deleted, kept apart from `calls`
        self._next = 100

    def _local(self, model, source_id):
        key = (model, source_id)
        if key not in self.local_ids:
            self._next += 1
            self.local_ids[key] = self._next
        return self.local_ids[key]

    def _guard(self):
        writes = sum(1 for c in self.calls if c[0] in ("import_records", "import_moves", "import_payments", "import_activities"))
        if self.fail_after is not None and writes >= self.fail_after:
            raise WriterUnavailable("mirror down")

    def _one(self, model, row):
        if (model, row["source_id"]) in self.reject:
            raise WriterRejected(f"{model} {row['source_id']} refused")
        key = (model, row["source_id"])
        old = self.records.get(key)
        same = old and old["source_write_date"][:19] == row["source_write_date"][:19] and not row.get("force")
        action = "skipped" if same else ("updated" if old else "created")
        if action != "skipped":
            self.records[key] = row
            self.deleted.discard(key)  # a record that is written again is not deleted
        return {"source_id": row["source_id"], "local_id": self._local(model, row["source_id"]), "action": action}

    def import_records(self, model, rows, batch_id):
        self._guard()
        self.calls.append(("import_records", model, [r["source_id"] for r in rows], batch_id))
        if any((model, r["source_id"]) in self.reject for r in rows):
            raise WriterRejected("batch refused")
        return [self._one(model, r) for r in rows]

    def import_moves(self, rows, batch_id):
        self._guard()
        self.calls.append(("import_moves", [r["source_id"] for r in rows], batch_id))
        if any(("account.move", r["source_id"]) in self.reject for r in rows):
            raise WriterRejected("batch refused")
        out = []
        for r in rows:
            res = self._one("account.move", r)
            if res["action"] == "skipped" and any(  # like vo_core: a line with a new version makes the move a change
                (self.records.get(("account.move.line", l["source_id"])) or {}).get("source_write_date", "")[:19]
                != l["source_write_date"][:19]
                for l in r.get("lines", [])
            ):
                res["action"] = "updated"
                self.records[("account.move", r["source_id"])] = r
            res["lines"] = [
                {"source_id": l["source_id"], "local_id": self._local("account.move.line", l["source_id"])}
                for l in r.get("lines", [])
            ]
            if res["action"] != "skipped":  # like vo_core: a same-version move leaves its lines alone
                keep = {l["source_id"] for l in r.get("lines", [])}
                for k in [k for k, v in self.records.items()
                          if k[0] == "account.move.line" and v.get("_move") == r["source_id"] and k[1] not in keep]:
                    del self.records[k]  # the complete line set: a line that is not in the row was removed in the source
                for l in r.get("lines", []):
                    self.records[("account.move.line", l["source_id"])] = {**l, "_move": r["source_id"]}
            out.append(res)
        return out

    def import_payments(self, rows, batch_id):
        self._guard()
        self.calls.append(("import_payments", [r["source_id"] for r in rows], batch_id))
        if any(("account.payment", r["source_id"]) in self.reject for r in rows):
            raise WriterRejected("batch refused")
        return [self._one("account.payment", r) for r in rows]

    def import_activities(self, rows, batch_id):
        """Like vo_core: a to-do whose assignee has no user in the mirror is skipped (no id), the rest behave like any record."""
        self._guard()
        self.calls.append(("import_activities", [r["source_id"] for r in rows], batch_id))
        if any(("mail.activity", r["source_id"]) in self.reject for r in rows):
            raise WriterRejected("batch refused")
        out = []
        for r in rows:
            if not r.get("user_login"):
                out.append({"source_id": r["source_id"], "local_id": None, "action": "skipped"})
            else:
                out.append(self._one("mail.activity", r))
        return out

    def restore_stored(self, items):
        self.calls.append(("restore_stored", len(items)))
        self.restored += items
        return len(items)


    def proof_snapshot(self, level, models):
        from app.sync.proof import accumulate  # local: proof imports the models

        by_local = {local: key[1] for key, local in self.local_ids.items() if key[0] == "account.account"}
        types = {sid: self.records[("account.account", sid)]["values"].get("account_type")
                 for (model, sid) in self.records if model == "account.account"}
        posted = {sid for (model, sid), r in self.records.items()
                  if model == "account.move" and r.get("state") == "posted" and (model, sid) not in self.deleted}
        lines = [
            (by_local.get(r["values"].get("account_id")), r["values"].get("date"), r["values"].get("debit", 0.0),
             r["values"].get("credit", 0.0), (r.get("stored") or {}).get("amount_residual", 0.0),
             bool((r.get("stored") or {}).get("reconciled")), None)
            for (model, _), r in self.records.items() if model == "account.move.line" and r.get("_move") in posted
        ]
        tb, residual = accumulate(level, lines, types)
        payments: dict[str, float] = {}
        for (model, sid), r in self.records.items():
            v = r.get("values", {})
            if model == "account.payment" and (model, sid) not in self.deleted and v.get("state") in PAID_STATES:
                payments[v.get("payment_type")] = payments.get(v.get("payment_type"), 0.0) + float(v.get("amount", 0) or 0)
        return {"counts": {m: sum(1 for k in self.records if k[0] == m and k not in self.deleted) for m in models},
                "tb": tb, "residual": residual, "payments": payments}

    def versions(self, model, after_id, limit):
        self.drift_calls.append(("versions", model, after_id))
        rows = sorted(((k[1], r) for k, r in self.records.items() if k[0] == model and k[1] > after_id),
                      key=lambda t: t[0])
        return [{"source_id": sid, "write_date": r["source_write_date"][:19], "deleted": (model, sid) in self.deleted,
                 "parent": r.get("_move")} for sid, r in rows[:limit]]

    def mark_deleted(self, model, source_ids):
        self.drift_calls.append(("mark_deleted", model, tuple(source_ids)))
        fresh = {(model, i) for i in source_ids if (model, i) in self.records} - self.deleted
        self.deleted |= fresh
        return len(fresh)


class Json2Writer:
    """vo_core methods over Odoo JSON-2 (POST {base}/json/2/vo.importer/{method}). UNPROVEN against a running mirror:
    the call shape is from Odoo's documentation. A 4xx answer is taken as 'the mirror refused these rows'
    (Odoo's UserError), anything else that is not 200 as 'unavailable'."""

    def __init__(self, base_url: str, database: str, api_key: str, *, client: httpx.Client | None = None,
                 retries: int = 3, sleep: Callable[[float], None] = time.sleep, timeout: float = 300.0):
        self.base_url = base_url.rstrip("/")
        self.database = database
        self._api_key = api_key
        self.retries = retries
        self._sleep = sleep
        self._client = client or httpx.Client(timeout=timeout)

    def _call(self, method: str, payload: dict[str, Any]) -> Any:
        url = f"{self.base_url}/json/2/vo.importer/{method}"
        headers = {"Authorization": f"bearer {self._api_key}", "X-Odoo-Database": self.database,
                   "Content-Type": "application/json"}
        delay = 1.0
        for attempt in range(self.retries + 1):
            try:
                resp = self._client.post(url, json=payload, headers=headers)
            except httpx.TransportError as exc:
                if attempt == self.retries:
                    raise WriterUnavailable(f"{method}: {type(exc).__name__}") from None
            else:
                if resp.status_code == 200:
                    return resp.json()
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    raise WriterRejected(f"{method}: HTTP {resp.status_code}")  # body not echoed: it holds records
                if attempt == self.retries:
                    raise WriterUnavailable(f"{method}: HTTP {resp.status_code}")
            self._sleep(delay)
            delay = min(delay * 2, 30.0)
        raise WriterUnavailable("unreachable")

    def import_records(self, model, rows, batch_id):
        return self._call("import_records", {"model": model, "rows": rows, "batch_id": batch_id})

    def import_moves(self, rows, batch_id):
        return self._call("import_moves", {"rows": rows, "batch_id": batch_id})

    def import_payments(self, rows, batch_id):
        return self._call("import_payments", {"rows": rows, "batch_id": batch_id})

    def import_activities(self, rows, batch_id):
        return self._call("import_activities", {"rows": rows, "batch_id": batch_id})

    def restore_stored(self, items):
        return int(self._call("restore_stored", {"items": items}))

    def proof_snapshot(self, level, models):
        return self._call("proof_snapshot", {"level": level, "models": models})

    def versions(self, model, after_id, limit):
        return self._call("versions", {"model": model, "after_id": after_id, "limit": limit})

    def mark_deleted(self, model, source_ids):
        return int(self._call("mark_deleted", {"model": model, "source_ids": source_ids}))
