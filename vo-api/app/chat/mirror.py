"""Reading the mirror for the chat and the screens. Read-only by construction: it reuses the sync source's call guard, which refuses
every Odoo method except the four read methods. The figures ask only for grouped sums (`formatted_read_group`). Since 2026-12-18 single
documents are read too (`search_read` and `search_count`, plans/invoices-design.md): an invoice with its lines and payments, and a statement's
lines, for app/documents.py. Every read, grouped or not, passes `live_only`."""

from typing import Any, Callable, Protocol

from app.sync.source import Json2Source, SourceError

_ALL = {"active_test": False}

# A record deleted in the client's Odoo stays in the mirror and is only flagged (vo_core: x_source_deleted_at), so every figure must
# leave it out, as the sync proof does. A ledger line follows its entry. Added here, where all queries pass, so no figure can forget it.
# res.partner and account.partial.reconcile added 2026-12-18 for the documents: the deletion passes flag them too (app/sync/proof.py
# LIGHT_PROOF_MODELS), so a contact deleted in the source would stay in the statement's picker, and an undone matching would still show a
# payment against an invoice that is open again. account.tax is left alone on purpose: it is read only by id, for the names of a line's taxes.
# A ledger line has its own flag as well (2026-12-18, review): a line removed from an entry that stays live (reset to draft, a line deleted,
# posted again) is flagged on its own by the drift pass (app/sync/runner.py _soft_delete), and vo_core leaves it out the same way
# (security/hide_deleted.xml rule_hide_deleted_account_move_line, models/hide_deleted.py). Both leaves, or an invoice listed the old line
# beside the new one and a statement counted it.
_LIVE: dict[str, list[list]] = {
    "account.move": [["x_source_deleted_at", "=", False]],
    "account.payment": [["x_source_deleted_at", "=", False]],
    "account.move.line": [["x_source_deleted_at", "=", False], ["move_id.x_source_deleted_at", "=", False]],
    "account.partial.reconcile": [["x_source_deleted_at", "=", False]],
    "res.partner": [["x_source_deleted_at", "=", False]],
}


def live_only(model: str, domain: list) -> list:
    """The domain plus "not deleted in the source" (leaves side by side are and-ed by Odoo). A leaf already there is not added again."""
    return [*domain, *(leaf for leaf in _LIVE.get(model, []) if leaf not in domain)]


class MirrorUnavailable(Exception):
    pass


class Mirror(Protocol):
    def group(self, model: str, domain: list, groupby: list[str], aggregates: list[str], *, limit: int | None = None,
              order: str | None = None) -> list[dict[str, Any]]: ...

    def read(self, model: str, domain: list, fields: list[str], *, limit: int | None = None, offset: int = 0,
             order: str | None = None) -> list[dict[str, Any]]:
        """Records (Odoo `search_read`). Many2one values come as [id, name] pairs."""
        ...

    def count(self, model: str, domain: list) -> int:
        """How many records match (Odoo `search_count`)."""
        ...


class Json2Mirror:
    def __init__(self, base_url: str, database: str, api_key: str, **kw):
        self._src = Json2Source(base_url, database, api_key, **kw)

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        payload: dict[str, Any] = {"domain": live_only(model, domain), "groupby": groupby, "aggregates": aggregates, "context": _ALL}
        if limit:
            payload["limit"] = limit
        if order:
            payload["order"] = order
        return self._ask(model, "formatted_read_group", payload)

    # UNPROVEN against the mirror (2026-12-18): search_read and search_count are called with the keys the sync source already sends to the
    # client's Odoo (app/sync/source.py), checked with a mock transport only.
    def read(self, model, domain, fields, *, limit=None, offset=0, order=None):
        payload: dict[str, Any] = {"domain": live_only(model, domain), "fields": list(fields), "context": _ALL}
        if limit:
            payload["limit"] = limit
        if offset:
            payload["offset"] = offset
        if order:
            payload["order"] = order
        return self._ask(model, "search_read", payload)

    def count(self, model, domain):
        return int(self._ask(model, "search_count", {"domain": live_only(model, domain), "context": _ALL}))

    def _ask(self, model: str, method: str, payload: dict[str, Any]) -> Any:
        try:
            return self._src._call(model, method, payload)
        except SourceError as exc:
            raise MirrorUnavailable(str(exc)) from None


class FakeMirror:
    """Tests: answers each (model, groupby) with rows set up by the test, and records the calls.
    Reads (`read`, `count`) answer from `records[model]`, or from `answer_read` when it returns a list (a test that needs the domain). The
    fake does not evaluate domains itself. Calls are recorded in order: a grouped query as (model, domain, groupby, aggregates, limit,
    order) as before, a read as ("read", model, domain, fields, limit, offset, order), a count as ("count", model, domain)."""

    def __init__(self, rows: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] | None = None,
                 answer: Callable[[str, list, tuple[str, ...]], list[dict[str, Any]] | None] | None = None,
                 records: dict[str, list[dict[str, Any]]] | None = None,
                 answer_read: Callable[[str, list, tuple[str, ...]], list[dict[str, Any]] | None] | None = None):
        self.rows = rows or {}
        self.answer = answer  # optional: rows chosen by the whole query (a test that needs the domain, such as the aging buckets)
        self.records = records or {}
        self.answer_read = answer_read
        self.calls: list[tuple] = []

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        self.calls.append((model, domain, tuple(groupby), tuple(aggregates), limit, order))
        if self.answer is not None:
            got = self.answer(model, domain, tuple(groupby))
            if got is not None:
                return list(got)
        return list(self.rows.get((model, tuple(groupby)), []))

    def _found(self, model: str, domain: list, fields) -> list[dict[str, Any]]:
        if self.answer_read is not None:
            got = self.answer_read(model, domain, tuple(fields))
            if got is not None:
                return list(got)
        return list(self.records.get(model, []))

    def read(self, model, domain, fields, *, limit=None, offset=0, order=None):
        self.calls.append(("read", model, domain, tuple(fields), limit, offset, order))
        found = self._found(model, domain, fields)
        return found[offset: offset + limit] if limit else found[offset:]

    def count(self, model, domain):
        self.calls.append(("count", model, domain))
        return len(self._found(model, domain, ()))
