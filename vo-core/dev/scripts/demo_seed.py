# Runs inside `odoo shell -d demo_src`. Synthetic ledger for the sync demo: partners (one parent/child), a tax,
# 12 posted customer invoices, 4 payments reconciled with invoices. Synthetic data only.
env = env  # noqa: F821
Account = env["account.account"]
income = Account.search([("account_type", "=", "income")], limit=1)
bank_j = env["account.journal"].search([("type", "=", "bank")], limit=1)
sale_j = env["account.journal"].search([("type", "=", "sale")], limit=1)
tax = env["account.tax"].search([("type_tax_use", "=", "sale"), ("amount_type", "=", "percent")], limit=1)
if not tax:
    tax = env["account.tax"].create({"name": "VAT 15%", "amount": 15, "amount_type": "percent",
                                     "type_tax_use": "sale"})
P = env["res.partner"]
parent = P.create({"name": "Demo Holding", "is_company": True})
custs = [P.create({"name": f"Demo Customer {i}", "email": f"c{i}@example.com", "parent_id": parent.id if i < 2 else False})
         for i in range(5)]
invs = []
for n in range(12):
    inv = env["account.move"].create({
        "move_type": "out_invoice", "partner_id": custs[n % 5].id, "journal_id": sale_j.id,
        "invoice_date": f"2026-11-{1 + n:02d}",
        "invoice_line_ids": [(0, 0, {"name": f"Item {n}", "quantity": 1 + n % 3, "price_unit": 100.0 + 10 * n,
                                     "account_id": income.id, "tax_ids": [(6, 0, tax.ids)]})],
    })
    inv.action_post()
    invs.append(inv)
for inv in invs[:4]:
    pay = env["account.payment.register"].with_context(active_model="account.move", active_ids=inv.ids).create(
        {"journal_id": bank_j.id}).action_create_payments()
env.cr.commit()
print("DEMO_SEED", len(invs), [(i.name, i.amount_total, i.payment_state) for i in invs[:5]])
