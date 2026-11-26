"""Source record -> row for the vo_core importer. Pure functions: no network, no database."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.sync.specs import ModelSpec

SYSTEM_KEYS = frozenset({"id", "write_date", "create_date", "display_name", "__last_update"})


class IdResolver(Protocol):
    def get(self, model: str, source_id: int) -> int | None: ...


class DictIdMap:
    """Plain in-memory map; the runner fills it from the id_map table."""

    def __init__(self, data: Mapping[tuple[str, int], int] | None = None):
        self._d: dict[tuple[str, int], int] = dict(data or {})

    def get(self, model, source_id):
        return self._d.get((model, source_id))

    def set(self, model, source_id, local_id):
        self._d[(model, source_id)] = local_id


class Unresolved(Exception):
    def __init__(self, model: str, source_id: int, field_name: str):
        super().__init__(f"{field_name}: {model} {source_id} is not in the mirror yet")
        self.model, self.source_id, self.field_name = model, source_id, field_name


@dataclass
class Mapped:
    row: dict[str, Any]
    pending: list[tuple[str, str, int]] = field(default_factory=list)  # (field, model, source_id) filled in later


def ref_id(value: Any) -> int | None:
    """A many2one as the source prints it: False/None (empty), an id, or [id, display name]."""
    if value in (False, None):
        return None
    if isinstance(value, (list, tuple)):
        return int(value[0]) if value else None
    return int(value)


def _ids(value: Any) -> list[int]:
    return [int(x) for x in (value or [])]


def map_record(
    spec: ModelSpec,
    rec: Mapping[str, Any],
    ids: IdResolver,
    extra_names: Iterable[str] = (),
) -> Mapped:
    values: dict[str, Any] = {}
    pending: list[tuple[str, str, int]] = []

    for name in spec.fields:
        if name in rec:
            values[name] = rec[name]

    for name, target in spec.refs.items():
        if name == spec.parent_field:
            continue  # a line is created through its move; the importer sets the link
        sid = ref_id(rec.get(name))
        if sid is None:
            if name in rec:
                values[name] = False
            continue
        local = ids.get(target, sid)
        if local is None:
            if name in spec.optional_refs:
                pending.append((name, target, sid))
                continue
            raise Unresolved(target, sid, name)
        values[name] = local

    for name, target in spec.refs_many.items():
        if name not in rec:
            continue
        local_ids = []
        for sid in _ids(rec[name]):
            local = ids.get(target, sid)
            if local is None:
                raise Unresolved(target, sid, name)
            local_ids.append(local)
        values[name] = [(6, 0, local_ids)]

    extra = {k: rec[k] for k in extra_names if k in rec and k not in spec.fields and k not in SYSTEM_KEYS}
    row: dict[str, Any] = {
        "source_id": int(rec["id"]),
        "source_write_date": rec["write_date"],
        "values": values,
        "extra": extra or None,
    }
    stored = {k: rec[k] for k in spec.stored if k in rec}
    if stored:
        row["stored"] = stored
    return Mapped(row, pending)


def map_move(
    move_spec: ModelSpec,
    line_spec: ModelSpec,
    move: Mapping[str, Any],
    lines: Sequence[Mapping[str, Any]],
    ids: IdResolver,
    extra_names_move: Iterable[str] = (),
    extra_names_line: Iterable[str] = (),
) -> Mapped:
    """A move with its COMPLETE set of lines (the importer removes lines that are not in the row).
    The mapper does not set move_id on a line: the importer creates the lines through the move."""
    m = map_record(move_spec, move, ids, extra_names_move)
    row = m.row
    # state, number and sequence are applied by the importer after the lines, not as plain values
    for key in ("state", "name", "sequence_prefix", "sequence_number", "posted_before"):
        if key in row["values"]:
            row[key] = row["values"].pop(key)
    row.setdefault("state", "draft")
    pending = list(m.pending)
    out_lines = []
    for line in lines:
        if ref_id(line.get("move_id")) != row["source_id"]:
            raise ValueError(f"line {line.get('id')} does not belong to move {row['source_id']}")
        lm = map_record(line_spec, line, ids, extra_names_line)
        lm.row["values"].pop("move_id", None)
        pending.extend(lm.pending)
        out_lines.append(lm.row)
    row["lines"] = out_lines
    return Mapped(row, pending)
