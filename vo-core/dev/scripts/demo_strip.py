# Runs inside `odoo shell -d demo_mirror`: removes the generic default chart (no entries exist yet) so the
# mirror holds only what the source sends. Demo databases only.
env = env  # noqa: F821
assert env["account.move"].search_count([]) == 0
cr = env.cr
cr.execute("DELETE FROM account_tax_repartition_line")
cr.execute("DELETE FROM account_tax")
cr.execute("DELETE FROM account_tax_group")
cr.execute("DELETE FROM ir_property") if False else None
# company defaults point at journals/accounts: clear every FK from res_company to them first
cr.execute("""SELECT kcu.table_name, kcu.column_name FROM information_schema.table_constraints tc
 JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name
 JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name = tc.constraint_name
 WHERE tc.constraint_type='FOREIGN KEY' AND ccu.table_name IN ('account_account','account_journal')
 AND kcu.table_name NOT IN ('account_account','account_journal')""")
refs = cr.fetchall()
print("STRIP refs", refs)
for t, c in refs:
    try:
        cr.execute("SAVEPOINT s")
        cr.execute(f'UPDATE "{t}" SET "{c}"=NULL')
        cr.execute("RELEASE SAVEPOINT s")
    except Exception:
        cr.execute("ROLLBACK TO SAVEPOINT s")
        cr.execute(f'DELETE FROM "{t}"')
# default values (partner receivable/payable, product category income/expense) point at the accounts about to go; left behind,
# creating a partner fails with "Record does not exist (account.account(15))" (found 10 Dec 2026)
cr.execute("""DELETE FROM ir_default WHERE field_id IN (SELECT id FROM ir_model_fields WHERE relation = 'account.account')""")
print("STRIP ir_default rows removed", cr.rowcount)
cr.execute("DELETE FROM account_journal")
cr.execute("DELETE FROM account_account")
cr.commit()
env.invalidate_all()
print("STRIP done", env["account.account"].search_count([]), env["account.journal"].search_count([]))
