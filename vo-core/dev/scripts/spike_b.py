# Spike B: continue from spike A. Link tax lines, then force the posted state, number and parent_state with SQL.
import json
src = json.load(open("/scripts/src.json"))
m_src = src["account.move"][0]
move = env["account.move"].search([("x_source_id", "=", m_src["id"])])
tax = env["account.tax"].search([("x_source_id", "=", 5)])
rep = tax.invoice_repartition_line_ids.filtered(lambda r: r.repartition_type == "tax")
print("mirror tax", tax.id, tax.name, "tax rep lines", rep.ids)
tax_line = move.line_ids.filtered(lambda l: l.x_source_id == 2)
ctx = dict(check_move_validity=False, skip_invoice_sync=True, skip_account_move_synchronization=True, tracking_disable=True)
tax_line.with_context(**ctx).write({"tax_repartition_line_id": rep.id, "tax_group_id": tax.tax_group_id.id})
print("tax line now", tax_line.tax_line_id.name, tax_line.tax_repartition_line_id.id, tax_line.tax_group_id.name)

prefix, seq = "INV/2026/", 1
env.cr.execute(
    "UPDATE account_move SET state='posted', name=%s, sequence_prefix=%s, sequence_number=%s, posted_before=true WHERE id=%s",
    (m_src["name"], prefix, seq, move.id))
env.cr.execute("UPDATE account_move_line SET parent_state='posted' WHERE move_id=%s", (move.id,))
env.invalidate_all()
move = env["account.move"].browse(move.id)
print("AFTER FORCE:", move.name, move.state, move.amount_total, move.amount_residual, move.payment_state, [l.parent_state for l in move.line_ids])
for k in ("amount_total", "amount_untaxed", "amount_tax", "amount_residual", "payment_state", "name", "state", "date", "invoice_date"):
    a, b = m_src[k], getattr(move, k)
    b = str(b) if not isinstance(b, (int, float, str)) else b
    print("  CMP", k, "OK" if str(a) == str(b) else f"DIFF src={a!r} mirror={b!r}")
# can the ORM still see it as a normal posted invoice? try the checks that would run on a later write
try:
    move.write({"narration": "hello"})
    print("write on posted move OK")
except Exception as e:
    print("write on posted move FAILS:", str(e)[:120])
env.cr.commit()
