env = env  # noqa: F821
inv5 = env["account.move"].search([("name", "=", "INV/2026/00005")])
bank_j = env["account.journal"].search([("type", "=", "bank")], limit=1)
env["account.payment.register"].with_context(active_model="account.move", active_ids=inv5.ids).create(
    {"journal_id": bank_j.id}).action_create_payments()
income = env["account.account"].search([("account_type", "=", "income")], limit=1)
tax = env["account.tax"].search([("type_tax_use", "=", "sale"), ("amount_type", "=", "percent")], limit=1)
c0 = env["res.partner"].search([("name", "=", "Demo Customer 0")])
new = env["account.move"].create({"move_type": "out_invoice", "partner_id": c0.id, "invoice_date": "2026-11-20",
    "invoice_line_ids": [(0, 0, {"name": "Late item", "quantity": 1, "price_unit": 1000.0, "account_id": income.id,
                                 "tax_ids": [(6, 0, tax.ids)]})]})
new.action_post()
env["res.partner"].search([("name", "=", "Demo Customer 3")]).write({"name": "Demo Customer 3 (renamed)"})
env.cr.commit()
print("CHANGED", new.name, new.amount_total, inv5.payment_state)
