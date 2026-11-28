# Runs inside `odoo shell -d <db>`: the payments, their links to their entries and the totals (read-only; demo databases only)
env = env  # noqa: F821
P, M = env["account.payment"], env["account.move"]
rows = P.with_context(active_test=False).search([], order="id")
print("S1B payments", len(rows), "entries", M.search_count([]))
for p in rows:
    print("S1B", p.x_source_id or "-", p.name, p.payment_type, p.state, p.amount, "move", p.move_id.name, "link back:", p.move_id.origin_payment_id == p, "reconciled", p.is_reconciled)
env.cr.execute("select payment_type, sum(amount) from account_payment where state in ('in_process','paid') group by payment_type")
print("S1B totals", env.cr.fetchall())
