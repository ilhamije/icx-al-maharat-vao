"""Reading the source Odoo. There is deliberately no write method anywhere in this module."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx

# The only Odoo methods the client may call. Anything else raises before a request is made.
READ_ONLY_METHODS = frozenset({"search_read", "search_count", "fields_get"})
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
