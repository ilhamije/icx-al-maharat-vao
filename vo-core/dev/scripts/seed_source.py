# Runs inside `odoo shell -d vao_src`. Builds a tiny synthetic ledger: 1 partner, accounts, journals,
# 1 posted customer invoice (with a tax), 1 posted payment, reconciled. Synthetic data only.
env = env  # noqa: F821  (provided by odoo shell)
company = env.company
Account = env["account.account"]

def acct(code, name, atype, **kw):
    a = Account.search([("code", "=", code)], limit=1)
    return a or Account.create({"code": code, "name": name, "account_type": atype, **kw})

recv = acct("121000", "Receivable", "asset_receivable")
income = acct("400000", "Sales", "income")
bank_acc = acct("101000", "Bank", "asset_cash")
taxacc = acct("251000", "VAT payable", "liability_current")

Journal = env["account.journal"]
sale_j = Journal.search([("code", "=", "INV")], limit=1) or Journal.create(
    {"name": "Customer Invoices", "code": "INV", "type": "sale", "default_account_id": income.id})
bank_j = Journal.search([("code", "=", "BNK1")], limit=1) or Journal.create(
    {"name": "Bank", "code": "BNK1", "type": "bank", "default_account_id": bank_acc.id})

partner = env["res.partner"].create({"name": "Synthetic Customer", "email": "synthetic@example.com"})
env.company.account_default_pos_receivable_account_id  # touch: just ensures company loaded

tax = env["account.tax"].create({
    "name": "VAT 15%", "amount": 15, "amount_type": "percent", "type_tax_use": "sale",
    "tax_group_id": env["account.tax.group"].search([], limit=1).id or env["account.tax.group"].create({"name": "VAT"}).id,
})
inv = env["account.move"].create({
    "move_type": "out_invoice", "partner_id": partner.id, "journal_id": sale_j.id,
    "invoice_date": "2026-11-01",
    "invoice_line_ids": [(0, 0, {"name": "Item A", "quantity": 2, "price_unit": 100.0,
                                  "account_id": income.id, "tax_ids": [(6, 0, tax.ids)]})],
})
inv.action_post()
print("INVOICE", inv.id, inv.name, inv.state, inv.amount_total, inv.payment_state)
env.cr.commit()
