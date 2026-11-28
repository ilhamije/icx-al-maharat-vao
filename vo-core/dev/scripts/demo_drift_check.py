# Runs inside `odoo shell -d demo_mirror`: shows the soft-deleted records (demo databases only).
env = env  # noqa: F821
for model in ("res.partner", "account.move", "account.move.line"):
    recs = env[model].with_context(active_test=False).search([("x_source_deleted_at", "!=", False)])
    print("DELETED_FLAG", model, len(recs), sorted(recs.mapped("x_source_id")))
