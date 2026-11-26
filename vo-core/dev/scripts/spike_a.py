# Spike A: write a posted invoice into the mirror with the ORM + context flags, then force posted state.
import json
src = json.load(open("/scripts/src.json"))
P, A, J = env["res.partner"], env["account.account"], env["account.journal"]

# shift the id sequences so source ids and local ids differ (otherwise a mapping bug hides)
for i in range(7):
    P.create({"name": f"filler {i}"})
for i in range(3):
    A.create({"code": f"9{i}9999", "name": f"filler {i}", "account_type": "expense"})

idmap = {"res.partner": {}, "account.account": {}, "account.journal": {}, "account.tax": {}}
for p in src["res.partner"]:
    r = P.create({"name": p["name"], "email": p["email"], "x_source_id": p["id"]})
    idmap["res.partner"][p["id"]] = r.id
for a in src["account.account"]:
    r = A.search([("code", "=", a["code"])], limit=1)
    if not r:
        r = A.create({"code": a["code"], "name": a["name"], "account_type": a["account_type"]})
    r.x_source_id = a["id"]
    idmap["account.account"][a["id"]] = r.id
for j in src["account.journal"]:
    r = J.search([("code", "=", j["code"])], limit=1)
    if not r:
        r = J.create({"code": j["code"], "name": j["name"], "type": j["type"]})
    r.x_source_id = j["id"]
    idmap["account.journal"][j["id"]] = r.id
for t in src["account.tax"]:
    r = env["account.tax"].search([("name", "=", t["name"]), ("type_tax_use", "=", t["type_tax_use"])], limit=1)
    if not r:
        r = env["account.tax"].create({"name": t["name"], "amount": t["amount"], "amount_type": t["amount_type"],
                                       "type_tax_use": t["type_tax_use"]})
    r.x_source_id = t["id"]
    idmap["account.tax"][t["id"]] = r.id
print("IDMAP accounts sample", list(idmap["account.account"].items())[:3], "partner", idmap["res.partner"])

m = src["account.move"][0]
lines = [l for l in src["account.move.line"] if l["move_id"] == m["id"]]
ctx = dict(check_move_validity=False, skip_invoice_sync=True, skip_account_move_synchronization=True,
           tracking_disable=True, mail_notrack=True, mail_create_nolog=True)
vals = {
    "move_type": m["move_type"], "journal_id": idmap["account.journal"][m["journal_id"]],
    "partner_id": idmap["res.partner"][m["partner_id"]], "date": m["date"], "invoice_date": m["invoice_date"],
    "x_source_id": m["id"],
    "line_ids": [(0, 0, {
        "name": l["name"], "account_id": idmap["account.account"][l["account_id"]],
        "debit": l["debit"], "credit": l["credit"], "display_type": l["display_type"],
        "quantity": l["quantity"], "price_unit": l["price_unit"],
        "partner_id": idmap["res.partner"].get(l["partner_id"]) if l["partner_id"] else False,
        "tax_line_id": idmap["account.tax"][l["tax_line_id"]] if l["tax_line_id"] else False,
        "tax_ids": [(6, 0, [idmap["account.tax"][x] for x in l["tax_ids"]])],
        "x_source_id": l["id"],
    }) for l in lines],
}
move = env["account.move"].with_context(**ctx).create(vals)
print("AFTER CREATE draft:", move.id, move.name, move.state, move.amount_total, len(move.line_ids))
for l in move.line_ids.sorted("id"):
    print("  LINE", l.x_source_id, l.display_type, l.debit, l.credit, l.account_id.code, l.tax_line_id.name or "")
env.cr.rollback() if False else None
env.cr.commit()
