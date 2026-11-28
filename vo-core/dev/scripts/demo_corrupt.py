# Runs inside `odoo shell -d demo_mirror`: changes one posted line's debit by SQL, as if someone edited the mirror by hand.
# Demo databases only. Used to see the proof flip the data to stale.
env = env  # noqa: F821
env.cr.execute("""UPDATE account_move_line SET debit = debit + 5
                   WHERE id = (SELECT id FROM account_move_line WHERE debit > 0 AND parent_state = 'posted' ORDER BY id LIMIT 1)
                  RETURNING id, debit""")
print("CORRUPTED", env.cr.fetchall())
env.cr.commit()
