# Runs inside `odoo shell -d demo_mirror`: undoes demo_corrupt.py (demo databases only).
env = env  # noqa: F821
env.cr.execute("""UPDATE account_move_line SET debit = debit - 5
                   WHERE id = (SELECT id FROM account_move_line WHERE debit > 0 AND parent_state = 'posted' ORDER BY id LIMIT 1)""")
env.cr.commit()
print("REPAIRED")
