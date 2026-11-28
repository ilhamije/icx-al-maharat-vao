# Runs inside `odoo shell -d demo_mirror`: can an account.payment be created that points at an ALREADY synced entry
# without Odoo touching the entry? Everything happens inside a savepoint that is rolled back. (demo databases only)
env = env  # noqa: F821
M, P = env["account.move"], env["account.payment"]
F = M._fields["origin_payment_id"]
print("PROBE origin_payment_id:", type(F).__name__, "store", F.store, "inverse", getattr(F, "inverse_name", None), "related", F.related)
print("PROBE payment.move_id:", type(P._fields["move_id"]).__name__, "required", P._fields["move_id"].required, "compute", P._fields["move_id"].compute)
move = M.search([("x_source_id", "=", 17)])
print("PROBE target move", move.id, move.name, move.state, "lines", len(move.line_ids), "debit", sum(move.line_ids.mapped("debit")))
before = {"moves": M.search_count([]), "lines": env["account.move.line"].search_count([]),
          "state": move.state, "name": move.name, "lines_ids": move.line_ids.ids, "debit": sum(move.line_ids.mapped("debit"))}
partner = move.line_ids.mapped("partner_id")[:1]
try:
    with env.cr.savepoint():
        pay = P.with_context(tracking_disable=True, mail_notrack=True).create({
            "move_id": move.id, "journal_id": move.journal_id.id, "payment_type": "inbound", "partner_type": "customer",
            "partner_id": partner.id, "amount": 100.0, "date": move.date, "currency_id": move.currency_id.id,
            "payment_reference": "probe",
        })
        move.invalidate_recordset()
        after = {"moves": M.search_count([]), "lines": env["account.move.line"].search_count([]),
                 "state": move.state, "name": move.name, "lines_ids": move.line_ids.ids, "debit": sum(move.line_ids.mapped("debit"))}
        print("PROBE created payment", pay.id, "-> its move", pay.move_id.id, "(target was", move.id, ")")
        print("PROBE before", before)
        print("PROBE after ", after)
        print("PROBE entry untouched:", before == after, "| a second entry was created:", after["moves"] != before["moves"])
        raise RuntimeError("rollback")
except RuntimeError as e:
    if str(e) != "rollback":
        raise
except Exception as e:  # noqa: BLE001
    print("PROBE create failed:", type(e).__name__, str(e)[:300])
print("PROBE after rollback payments:", P.search_count([]), "moves:", M.search_count([]))
