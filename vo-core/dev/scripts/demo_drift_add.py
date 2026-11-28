# Runs inside `odoo shell -d demo_src`: a partner and a DRAFT invoice for it (a draft can be deleted later).
# Synthetic demo data only. Used to watch the drift pass soft-delete in the mirror.
env = env  # noqa: F821
partner = env["res.partner"].create({"name": "Drift Temp"})
income = env["account.account"].search([("account_type", "=", "income")], limit=1)
move = env["account.move"].create({"move_type": "out_invoice", "partner_id": partner.id, "invoice_date": "2026-11-21",
    "invoice_line_ids": [(0, 0, {"name": "Temp item", "quantity": 1, "price_unit": 10.0, "account_id": income.id})]})
env.cr.commit()
print("DRIFT_ADDED partner", partner.id, "move", move.id)
