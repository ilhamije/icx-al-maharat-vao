env = env  # noqa: F821
for m in env["account.move"].search([], order="id"):
    print("MOVE", m.name, m.state, m.move_type, m.partner_id.name or "-", m.amount_total, m.amount_residual, m.payment_state, len(m.line_ids))
for p in env["res.partner"].search([("name", "like", "Demo")], order="name"):
    print("PARTNER", p.name, "parent:", p.parent_id.name or "-")
env.cr.execute("select a.code, round(sum(l.debit),2), round(sum(l.credit),2) from account_move_line l join account_account a on a.id=l.account_id where l.parent_state='posted' group by a.code order by a.code")
for r in env.cr.fetchall():
    print("TB", *r)
print("RECON", env["account.partial.reconcile"].search_count([]), sum(env["account.partial.reconcile"].search([]).mapped("amount")))
