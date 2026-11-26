import json
out = {}
def grab(model, ids=None, fields=None):
    recs = env[model].browse(ids) if ids is not None else env[model].search([])
    return recs.read(fields, load=False)
out["account.account"] = grab("account.account", fields=["id","code","name","account_type","write_date"])
out["account.journal"] = grab("account.journal", fields=["id","code","name","type","default_account_id","write_date"])
out["res.partner"] = grab("res.partner", fields=["id","name","email","write_date"])
out["account.tax"] = grab("account.tax", fields=["id","name","amount","amount_type","type_tax_use","write_date"])
out["account.move"] = grab("account.move", fields=["id","name","state","move_type","journal_id","partner_id","date","invoice_date","amount_total","amount_untaxed","amount_tax","amount_residual","payment_state","currency_id","write_date"])
out["account.move.line"] = grab("account.move.line", fields=["id","move_id","account_id","name","debit","credit","balance","quantity","price_unit","display_type","tax_line_id","tax_ids","partner_id","date","write_date"])
print("JSON_START" + json.dumps(out, default=str) + "JSON_END")
