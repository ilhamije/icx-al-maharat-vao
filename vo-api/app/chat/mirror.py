"""Reading the mirror for the chat. Read-only by construction: it reuses the sync source's call guard, which refuses every
Odoo method except the four read methods, and this module only ever asks for grouped sums (`formatted_read_group`), so no
ledger line is returned to the chat at all."""

from typing import Any, Callable, Protocol

from app.sync.source import Json2Source, SourceError

_ALL = {"active_test": False}


class MirrorUnavailable(Exception):
    pass


class Mirror(Protocol):
    def group(self, model: str, domain: list, groupby: list[str], aggregates: list[str], *, limit: int | None = None,
              order: str | None = None) -> list[dict[str, Any]]: ...


class Json2Mirror:
    def __init__(self, base_url: str, database: str, api_key: str, **kw):
        self._src = Json2Source(base_url, database, api_key, **kw)

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        payload: dict[str, Any] = {"domain": domain, "groupby": groupby, "aggregates": aggregates, "context": _ALL}
        if limit:
            payload["limit"] = limit
        if order:
            payload["order"] = order
        try:
            return self._src._call(model, "formatted_read_group", payload)
        except SourceError as exc:
            raise MirrorUnavailable(str(exc)) from None


class FakeMirror:
    """Tests: answers each (model, groupby) with rows set up by the test, and records the calls."""

    def __init__(self, rows: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] | None = None,
                 answer: Callable[[str, list, tuple[str, ...]], list[dict[str, Any]] | None] | None = None):
        self.rows = rows or {}
        self.answer = answer  # optional: rows chosen by the whole query (a test that needs the domain, such as the aging buckets)
        self.calls: list[tuple] = []

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby), tuple(aggregates), limit, order))
        if self.answer is not None:
            got = self.answer(model, domain, tuple(groupby))
            if got is not None:
                return list(got)
        return list(self.rows.get((model, tuple(groupby)), []))
