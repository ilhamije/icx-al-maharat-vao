# Runs inside `odoo shell -d demo_src`: what is an account.payment in Odoo 19 and how does it relate to its move? (read-only)
env = env  # noqa: F821
P = env["account.payment"]
print("PROBE inherits", P._inherits, "| table", P._table)
print("PROBE payments", P.search_count([]))
for p in P.search([], limit=2):
    m = p.move_id
    print("PROBE payment", p.id, "move", m.id, m.name, m.state, m.move_type, "origin_payment_id" in m._fields and m.origin_payment_id.id)
print("PROBE move field payment_id:", "payment_id" in env["account.move"]._fields, "| origin_payment_id:", "origin_payment_id" in env["account.move"]._fields)
fields = P.fields_get()
stored = sorted(n for n, f in P._fields.items() if f.store and not f.related and n not in ("create_uid","write_uid","create_date","write_date","__last_update","display_name"))
print("PROBE stored non-related fields:", stored)
env.cr.execute("select column_name, is_nullable, data_type from information_schema.columns where table_name='account_payment' order by ordinal_position")
print("PROBE columns:")
for r in env.cr.fetchall():
    print("PROBE  ", r)
moves = env["account.move"].search([("origin_payment_id", "!=", False)]) if "origin_payment_id" in env["account.move"]._fields else env["account.move"].browse()
print("PROBE moves that belong to a payment:", len(moves), "of", env["account.move"].search_count([]))
