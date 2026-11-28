import pytest

from app.sync.mapper import DictIdMap, Unresolved, map_move, map_record, ref_id
from app.sync.specs import ORDERED, SPECS


def test_ref_id_accepts_every_form_the_source_may_use():
    assert ref_id(False) is None and ref_id(None) is None
    assert ref_id(7) == 7 and ref_id([7, "Name"]) == 7 and ref_id((7, "Name")) == 7
    assert ref_id([]) is None


def test_specs_are_loaded_in_dependency_order():
    order = [s.model for s in ORDERED]
    assert order.index("res.partner") < order.index("account.move") < order.index("account.move.line")
    assert order.index("account.move.line") < order.index("account.partial.reconcile")
    # every ref points at a model that is itself synced, and is loaded before this one
    for s in ORDERED:
        for name, target in {**s.refs, **s.refs_many}.items():
            if target not in SPECS or (s.parent_field and target == s.parent):
                continue  # not synced in phase 1, or a line pointing at its own move
            if target == s.model:
                assert name in s.optional_refs, f"{s.model}.{name} refs itself and must be optional"
                continue
            assert SPECS[target].order < s.order, f"{s.model} refs {target} which loads later"


def test_read_fields_include_refs_and_stored_values():
    f = SPECS["account.move"].read_fields()
    assert {"journal_id", "partner_id", "amount_residual", "payment_state", "name"} <= set(f)


def test_map_record_translates_refs_and_keeps_plain_values():
    ids = DictIdMap({("res.partner", 6): 15, ("account.account", 1): 31})
    spec = SPECS["res.partner"]
    m = map_record(spec, {"id": 9, "write_date": "2026-11-01 10:00:00.5", "name": "Acme", "email": False,
                          "parent_id": False, "country_id": False}, ids)
    assert m.row["source_id"] == 9 and m.row["source_write_date"] == "2026-11-01 10:00:00.5"
    assert m.row["values"]["name"] == "Acme" and m.row["values"]["parent_id"] is False
    assert m.row["extra"] is None and m.pending == []


def test_unresolved_required_ref_raises_optional_one_is_queued():
    ids = DictIdMap()
    with pytest.raises(Unresolved) as e:
        map_record(SPECS["account.journal"], {"id": 1, "write_date": "2026-11-01 10:00:00", "name": "J",
                                              "default_account_id": [4, "Bank"]}, ids)
    assert (e.value.model, e.value.source_id, e.value.field_name) == ("account.account", 4, "default_account_id")
    m = map_record(SPECS["res.partner"], {"id": 2, "write_date": "2026-11-01 10:00:00", "name": "Child",
                                          "parent_id": [1, "Parent"], "country_id": False}, ids)
    assert m.pending == [("parent_id", "res.partner", 1)]
    assert "parent_id" not in m.row["values"]


def test_extra_fields_go_to_extra_but_never_system_keys_or_spec_fields():
    ids = DictIdMap()
    m = map_record(SPECS["res.partner"],
                   {"id": 1, "write_date": "2026-11-01 10:00:00", "name": "A", "x_studio_region": "North",
                    "create_date": "x", "parent_id": False, "country_id": False},
                   ids, extra_names=["x_studio_region", "create_date", "name", "x_missing"])
    assert m.row["extra"] == {"x_studio_region": "North"}


def test_many2many_taxes_are_mapped_to_a_replace_command():
    ids = DictIdMap({("account.tax", 5): 55, ("account.tax", 6): 66})
    m = map_record(SPECS["account.move.line"],
                   {"id": 1, "write_date": "2026-11-01 10:00:00", "tax_ids": [5, 6], "move_id": [1, "INV"],
                    "account_id": False, "partner_id": False, "currency_id": False}, ids)
    assert m.row["values"]["tax_ids"] == [(6, 0, [55, 66])]
    assert "move_id" not in m.row["values"]
    with pytest.raises(Unresolved):
        map_record(SPECS["account.move.line"],
                   {"id": 1, "write_date": "2026-11-01 10:00:00", "tax_ids": [99], "move_id": 1}, ids)


def move_rec(**kw):
    base = {"id": 1, "write_date": "2026-11-01 10:00:00.1", "name": "INV/2026/00001", "state": "posted",
            "move_type": "out_invoice", "journal_id": [1, "INV"], "partner_id": [6, "C"], "currency_id": False,
            "sequence_prefix": "INV/2026/", "sequence_number": 1, "amount_total": 230.0, "amount_residual": 230.0,
            "payment_state": "not_paid"}
    base.update(kw)
    return base


def line_rec(i, **kw):
    base = {"id": i, "write_date": "2026-11-01 10:00:00.1", "move_id": [1, "INV"], "account_id": [26, "Sales"],
            "partner_id": [6, "C"], "currency_id": False, "debit": 0.0, "credit": 200.0, "display_type": "product",
            "tax_ids": [], "amount_residual": 0.0, "reconciled": False}
    base.update(kw)
    return base


IDS = DictIdMap({("account.journal", 1): 11, ("res.partner", 6): 15, ("account.account", 26): 36})


def test_map_move_moves_state_and_number_out_of_the_plain_values_and_nests_lines():
    m = map_move(SPECS["account.move"], SPECS["account.move.line"], move_rec(), [line_rec(101), line_rec(102)], IDS)
    row = m.row
    assert row["state"] == "posted" and row["name"] == "INV/2026/00001"
    assert row["sequence_prefix"] == "INV/2026/" and row["sequence_number"] == 1
    for k in ("state", "name", "sequence_prefix", "sequence_number"):
        assert k not in row["values"]
    assert row["values"]["journal_id"] == 11 and row["values"]["partner_id"] == 15
    assert row["stored"] == {"amount_total": 230.0, "amount_residual": 230.0, "payment_state": "not_paid"}
    assert [l["source_id"] for l in row["lines"]] == [101, 102]
    assert row["lines"][0]["values"]["account_id"] == 36 and "move_id" not in row["lines"][0]["values"]
    assert row["lines"][0]["stored"] == {"amount_residual": 0.0, "reconciled": False}


def test_map_move_rejects_a_foreign_line():
    with pytest.raises(ValueError, match="does not belong"):
        map_move(SPECS["account.move"], SPECS["account.move.line"], move_rec(), [line_rec(9, move_id=[2, "X"])], IDS)


def test_map_move_with_unresolved_account_raises():
    with pytest.raises(Unresolved):
        map_move(SPECS["account.move"], SPECS["account.move.line"], move_rec(),
                 [line_rec(1, account_id=[999, "Unknown"])], IDS)
