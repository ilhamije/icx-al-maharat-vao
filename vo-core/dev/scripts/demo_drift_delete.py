# Runs inside `odoo shell -d demo_src`: deletes what demo_drift_add.py created (demo databases only).
env = env  # noqa: F821
partner = env["res.partner"].search([("name", "=", "Drift Temp")])
moves = env["account.move"].search([("partner_id", "in", partner.ids), ("state", "=", "draft")])
moves.unlink()
partner.unlink()
env.cr.commit()
print("DRIFT_DELETED")
