"""Reading the source Odoo. There is deliberately no write method anywhere in this module."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx

# The only Odoo methods the client may call. Anything else raises before a request is made.
READ_ONLY_METHODS = frozenset({"search_read", "search_count", "fields_get", "formatted_read_group"})
_ID_CHUNK = 200  # ids per request when reading by id list


@dataclass(frozen=True)
class Cursor:
    """Keyset position: records strictly after (write_date, id) in (write_date asc, id asc) order."""

    write_date: str  # as the source prints it: "2026-11-26 07:55:37.474108"
    id: int


def parse_dt(value: str) -> datetime:
    """Source datetimes come with or without a fraction."""
    value = value.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    raise ValueError(f"not a source datetime: {value!r}")


def after_key(c: Cursor) -> tuple[datetime, int]:
    return (parse_dt(c.write_date), c.id)


# Archived records are part of the books (inactive partners, accounts, taxes): never let Odoo hide them.
_ALL = {"active_test": False}


class SourceError(Exception):
    pass


class Source(Protocol):
    def fields_get(self, model: str) -> list[str]: ...
    def count(self, model: str) -> int: ...
    def page(self, model: str, fields: list[str], after: Cursor | None, limit: int) -> list[dict[str, Any]]:
        """Up to `limit` records after the cursor, ordered by write_date then id."""
        ...

    def versions(self, model: str, after_id: int, limit: int) -> list[tuple[int, str]]:
        """(id, write_date) pairs ordered by id, for the nightly deletion and drift pass."""
        ...

    def read_ids(self, model: str, fields: list[str], ids: list[int]) -> list[dict[str, Any]]:
        """The records with these ids (ids that no longer exist are simply absent), ordered by id."""
        ...

    def read_children(self, model: str, parent_field: str, parent_ids: list[int], fields: list[str]) -> list[dict[str, Any]]:
        """Every record of `model` whose many2one `parent_field` is one of `parent_ids` (a move's complete line set)."""
        ...

    def proof_snapshot(self, level: str, models: list[str]) -> dict[str, Any]:
        """Counts, trial balance and (level "full") open receivable/payable totals for the proof (app/sync/proof.py)."""
        ...


class FakeSource:
    """In-memory source for tests. `data[model]` is a list of dicts with at least id and write_date."""

    def __init__(self, data: dict[str, list[dict[str, Any]]], known_fields: dict[str, list[str]] | None = None):
        self.data = data
        self.known_fields = known_fields or {}
        self.calls: list[tuple] = []

    def fields_get(self, model):
        self.calls.append(("fields_get", model))
        if model in self.known_fields:
            return list(self.known_fields[model])
        rows = self.data.get(model, [])
        return sorted({k for r in rows for k in r})

    def count(self, model):
        self.calls.append(("count", model))
        return len(self.data.get(model, []))

    def page(self, model, fields, after, limit):
        self.calls.append(("page", model, after, limit))
        rows = sorted(self.data.get(model, []), key=lambda r: (parse_dt(r["write_date"]), r["id"]))
        if after is not None:
            key = after_key(after)
            rows = [r for r in rows if (parse_dt(r["write_date"]), r["id"]) > key]
        wanted = set(fields) | {"id", "write_date"}
        return [{k: v for k, v in r.items() if k in wanted} for r in rows[:limit]]

    def versions(self, model, after_id, limit):
        self.calls.append(("versions", model, after_id, limit))
        rows = sorted((r for r in self.data.get(model, []) if r["id"] > after_id), key=lambda r: r["id"])
        return [(r["id"], r["write_date"]) for r in rows[:limit]]

    def read_ids(self, model, fields, ids):
        self.calls.append(("read_ids", model, tuple(ids)))
        wanted = set(fields) | {"id", "write_date"}
        rows = sorted((r for r in self.data.get(model, []) if r["id"] in set(ids)), key=lambda r: r["id"])
        return [{k: v for k, v in r.items() if k in wanted} for r in rows]

    def read_children(self, model, parent_field, parent_ids, fields):
        self.calls.append(("read_children", model, parent_field, tuple(parent_ids)))
        wanted = set(fields) | {"id", "write_date", parent_field}
        parents = set(parent_ids)

        def pid(v):
            return v[0] if isinstance(v, (list, tuple)) else v

        rows = sorted((r for r in self.data.get(model, []) if pid(r.get(parent_field)) in parents),
                      key=lambda r: r["id"])
        return [{k: v for k, v in r.items() if k in wanted} for r in rows]


    def proof_snapshot(self, level, models):
        self.calls.append(("proof_snapshot", level))
        from app.sync.proof import accumulate  # local: proof imports the models, source must stay importable alone

        def pid(v):
            return v[0] if isinstance(v, (list, tuple)) else v

        posted = {m["id"] for m in self.data.get("account.move", []) if m.get("state") == "posted"}
        accounts = self.data.get("account.account", [])
        types = {a["id"]: a.get("account_type") for a in accounts}
        lines = [
            (pid(ln["account_id"]), ln.get("date"), ln.get("debit", 0.0), ln.get("credit", 0.0),
             ln.get("amount_residual", 0.0), bool(ln.get("reconciled")), None)
            for ln in self.data.get("account.move.line", []) if pid(ln.get("move_id")) in posted
        ]
        tb, residual = accumulate(level, lines, types)
        payments: dict[str, float] = {}
        for p in self.data.get("account.payment", []):
            if p.get("state") in ("in_process", "paid"):
                payments[p.get("payment_type")] = payments.get(p.get("payment_type"), 0.0) + float(p.get("amount", 0) or 0)
        return {"counts": {m: len(self.data.get(m, [])) for m in models}, "tb": tb, "residual": residual, "payments": payments,
                "names": {str(a["id"]): f'{a.get("code", "")} {a.get("name", "")}'.strip() for a in accounts}}


class Json2Source:
    """Odoo 19 JSON-2 over HTTPS: POST {base}/json/2/{model}/{method}, bearer API key, database header.
    UNPROVEN against a real instance (see the design notes): the call shape is from Odoo's documentation, the tests
    use a mock transport. Many2one values may arrive as an id or as [id, name]; the mapper accepts both."""

    def __init__(
        self,
        base_url: str,
        database: str,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.database = database
        self._api_key = api_key
        self.retries = retries
        self._sleep = sleep
        self._client = client or httpx.Client(timeout=timeout)

    def _call(self, model: str, method: str, payload: dict[str, Any]) -> Any:
        if method not in READ_ONLY_METHODS:
            raise SourceError(f"method {method!r} is not allowed: the source is read-only")
        url = f"{self.base_url}/json/2/{model}/{method}"
        headers = {
            "Authorization": f"bearer {self._api_key}",
            "X-Odoo-Database": self.database,
            "Content-Type": "application/json",
        }
        delay = 1.0
        for attempt in range(self.retries + 1):
            try:
                resp = self._client.post(url, json=payload, headers=headers)
            except httpx.TransportError as exc:
                if attempt == self.retries:
                    raise SourceError(f"{model}.{method}: {type(exc).__name__}") from None
            else:
                if resp.status_code == 200:
                    return resp.json()
                retryable = resp.status_code == 429 or resp.status_code >= 500
                if not retryable or attempt == self.retries:
                    # never echo the response body: it can contain records
                    raise SourceError(f"{model}.{method}: HTTP {resp.status_code}")
            self._sleep(delay)
            delay = min(delay * 2, 30.0)
        raise SourceError("unreachable")

    def fields_get(self, model):
        return sorted(self._call(model, "fields_get", {"attributes": ["type"]}))

    def count(self, model):
        return int(self._call(model, "search_count", {"domain": [], "context": _ALL}))

    def page(self, model, fields, after, limit):
        domain: list[Any] = []
        if after is not None:
            domain = ["|", ["write_date", ">", after.write_date], "&", ["write_date", "=", after.write_date],
                      ["id", ">", after.id]]
        return self._call(
            model,
            "search_read",
            {"domain": domain, "fields": sorted(set(fields) | {"id", "write_date"}),
             "order": "write_date asc, id asc", "limit": limit, "context": _ALL},
        )

    def versions(self, model, after_id, limit):
        rows = self._call(
            model,
            "search_read",
            {"domain": [["id", ">", after_id]], "fields": ["id", "write_date"], "order": "id asc", "limit": limit,
             "context": _ALL},
        )
        return [(r["id"], r["write_date"]) for r in rows]

    def read_ids(self, model, fields, ids):
        out: list[dict[str, Any]] = []
        for i in range(0, len(ids), _ID_CHUNK):
            out += self._call(
                model,
                "search_read",
                {"domain": [["id", "in", ids[i : i + _ID_CHUNK]]], "fields": sorted(set(fields) | {"id", "write_date"}),
                 "order": "id asc", "context": _ALL},
            )
        return out

    def read_children(self, model, parent_field, parent_ids, fields):
        out: list[dict[str, Any]] = []
        for i in range(0, len(parent_ids), _ID_CHUNK):
            out += self._call(
                model,
                "search_read",
                {"domain": [[parent_field, "in", parent_ids[i : i + _ID_CHUNK]]],
                 "fields": sorted(set(fields) | {"id", "write_date", parent_field}), "order": "id asc",
                 "context": _ALL},
            )
        return out

    def proof_snapshot(self, level, models):
        """Counts plus grouped sums of posted lines. Grouping is done by Odoo (`formatted_read_group`), so no ledger line
        travels. UNPROVEN on the client's instance: the result shape was checked on a local Odoo 19 only."""
        counts = {m: self.count(m) for m in models}
        posted = [["parent_state", "=", "posted"]]
        by_month = level != "light"
        groupby = ["account_id", "date:month"] if by_month else ["account_id"]
        rows = self._call("account.move.line", "formatted_read_group",
                          {"domain": posted, "groupby": groupby, "aggregates": ["debit:sum", "credit:sum"],
                           "context": _ALL})
        tb: dict[str, list[float]] = {}
        names: dict[str, str] = {}
        for r in rows:
            acc = r["account_id"]
            if not acc:
                continue  # a posted line always has an account
            key = str(acc[0])
            names[key] = acc[1]
            if by_month:
                key = f"{key}|{_month_key(r['date:month'])}"
            cell = tb.setdefault(key, [0.0, 0.0])
            cell[0] += float(r["debit:sum"] or 0)
            cell[1] += float(r["credit:sum"] or 0)
        residual: dict[str, float] = {}
        if by_month:
            from app.sync.proof import RECEIVABLE_PAYABLE  # local: proof imports the models

            res_rows = self._call("account.move.line", "formatted_read_group", {
                "domain": posted + [["account_id.account_type", "in", list(RECEIVABLE_PAYABLE)], ["reconciled", "=", False]],
                "groupby": ["account_type"], "aggregates": ["amount_residual:sum"], "context": _ALL})
            for r in res_rows:
                residual[r["account_type"]] = residual.get(r["account_type"], 0.0) + float(r["amount_residual:sum"] or 0)
        pay_rows = self._call("account.payment", "formatted_read_group", {
            "domain": [["state", "in", ["in_process", "paid"]]], "groupby": ["payment_type"], "aggregates": ["amount:sum"],
            "context": _ALL})
        payments = {r["payment_type"]: float(r["amount:sum"] or 0) for r in pay_rows}
        return {"counts": counts, "tb": tb, "residual": residual, "payments": payments, "names": names}


def _month_key(value: Any) -> str:
    """`date:month` comes back from Odoo 19 as a pair [first-of-month date, label] (proven locally); accept a plain
    date string too. A line without a date groups as None."""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    return str(value)[:7] if value else "none"
