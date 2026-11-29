# Runs inside `odoo shell -d vo_chat_check` with vo-api/app/chat mounted at /chat. Seeds a small synthetic ledger whose totals are
# worked out by hand, then runs the REAL app/chat/metrics.py against Odoo's own formatted_read_group and compares.
# Synthetic data only. Prints CHECK lines and a final CHECK_SUMMARY.
import importlib.util
import json
import re

env = env  # noqa: F821
src = open("/chat/metrics.py").read().replace("from app.chat.mirror import Mirror", "Mirror = object")
spec = importlib.util.spec_from_loader("chat_metrics", loader=None)
mod = importlib.util.module_from_spec(spec)
exec(compile(src, "metrics.py", "exec"), mod.__dict__)


class ORMMirror:
    """Same call shape the JSON-2 reader uses: formatted_read_group(domain, groupby, aggregates, limit, order), active_test off."""

    def group(self, model, domain, groupby, aggregates, *, limit=None, order=None):
        kw = {}
        if limit:
            kw["limit"] = limit
        if order:
            kw["order"] = order
        return env[model].with_context(active_test=False).formatted_read_group(domain, groupby, aggregates, **kw)


A = env["account.account"]
income = A.search([("account_type", "=", "income")], limit=1)
expense = A.search([("account_type", "=", "expense")], limit=1)
sale_j = env["account.journal"].search([("type", "=", "sale")], limit=1)
purch_j = env["account.journal"].search([("type", "=", "purchase")], limit=1)
bank_j = env["account.journal"].search([("type", "=", "bank")], limit=1)
Tax = env["account.tax"]
stax = Tax.search([("type_tax_use", "=", "sale"), ("amount_type", "=", "percent"), ("amount", "=", 15)], limit=1) or Tax.create(
    {"name": "S15", "amount": 15, "amount_type": "percent", "type_tax_use": "sale"})
ptax = Tax.search([("type_tax_use", "=", "purchase"), ("amount_type", "=", "percent"), ("amount", "=", 15)], limit=1) or Tax.create(
    {"name": "P15", "amount": 15, "amount_type": "percent", "type_tax_use": "purchase"})
P = env["res.partner"]
ca, cb, s1, s2 = (P.create({"name": n}) for n in ("Cust A", "Cust B", "Supp 1", "Supp 2"))


def move(kind, partner, date, amount, journal, account, tax):
    m = env["account.move"].create({
        "move_type": kind, "partner_id": partner.id, "journal_id": journal.id, "invoice_date": date, "date": date,
        "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": amount, "account_id": account.id, "tax_ids": [(6, 0, tax.ids)]})]})
    m.action_post()
    return m


i1 = move("out_invoice", ca, "2026-10-05", 1000, sale_j, income, stax)
i2 = move("out_invoice", ca, "2026-11-10", 500, sale_j, income, stax)
i3 = move("out_invoice", cb, "2026-11-12", 300, sale_j, income, stax)
cn = move("out_refund", ca, "2026-11-15", 100, sale_j, income, stax)
b1 = move("in_invoice", s1, "2026-11-03", 400, purch_j, expense, ptax)
b2 = move("in_invoice", s2, "2026-11-20", 200, purch_j, expense, ptax)
vr = move("in_refund", s1, "2026-11-21", 50, purch_j, expense, ptax)
env["account.payment.register"].with_context(active_model="account.move", active_ids=i3.ids).create({"journal_id": bank_j.id}).action_create_payments()
env.cr.commit()

print("CHECK_SIGNS (untaxed_signed / total_signed):", json.dumps({
    m.move_type + ":" + m.partner_id.name: [m.amount_untaxed_signed, m.amount_total_signed] for m in (i1, cn, b1, vr)}))
print("CHECK_PAYMENT_STATE i3:", i3.payment_state)

mirror = ORMMirror()
fails = []


def expect(label, got, want):
    ok = abs(got - want) < 0.005
    print("CHECK", "OK  " if ok else "FAIL", label, "got", got, "want", want)
    if not ok:
        fails.append(label)


def run(metric, params):
    try:
        return mod.run_metric(mirror, metric, params)
    except Exception as exc:  # the point is to see what Odoo rejects
        print("CHECK FAIL", metric, params, "->", type(exc).__name__, str(exc)[:300])
        fails.append(f"{metric} {params}")
        return None


r = run("sales", {})
if r:
    expect("sales all, before tax", r["rows"][0]["before_tax"], 1700)
    expect("sales all, with tax", r["rows"][0]["with_tax"], 1955)
    expect("sales all, documents", r["rows"][0]["documents"], 4)
r = run("sales", {"group_by": "month"})
if r:
    print("CHECK sales by month", r["rows"])
    by = {x["group"]: x["before_tax"] for x in r["rows"]}
    expect("sales 2026-10", by.get("2026-10", -1), 1000)
    expect("sales 2026-11", by.get("2026-11", -1), 700)
r = run("sales", {"date_from": "2026-11-01", "date_to": "2026-11-30"})
if r:
    expect("sales November, before tax", r["rows"][0]["before_tax"], 700)
r = run("sales", {"group_by": "partner", "limit": 1})
if r:
    print("CHECK sales top partner (limit 1)", r["rows"], "truncated", r["truncated"])
    expect("top customer amount", r["rows"][0]["before_tax"], 1400)
    print("CHECK top customer name", r["rows"][0]["group"], "truncated", r["truncated"], "(want Cust A, True)")
r = run("purchases", {})
if r:
    expect("purchases before tax", r["rows"][0]["before_tax"], 550)
    expect("purchases with tax", r["rows"][0]["with_tax"], 632.5)
r = run("purchases", {"group_by": "partner"})
if r:
    print("CHECK purchases by supplier", r["rows"])
r = run("receivables", {})
if r:
    expect("receivables open total", r["rows"][0]["open_amount"], 1610)
r = run("receivables", {"group_by": "partner"})
if r:
    print("CHECK receivables by customer", r["rows"], "(Cust B is fully paid: should not appear or be 0)")
r = run("payables", {})
if r:
    expect("payables open total", r["rows"][0]["open_amount"], 632.5)
r = run("payables", {"group_by": "partner"})
if r:
    print("CHECK payables by supplier", r["rows"])
r = run("cash_and_bank", {})
if r:
    print("CHECK cash_and_bank", r["rows"], r["note"])

# Independent ground truth, no read_group: totals from the records themselves
moves = env["account.move"].search([("state", "=", "posted")])
truth_sales = sum((m.amount_untaxed if m.move_type == "out_invoice" else -m.amount_untaxed) for m in moves if m.move_type in ("out_invoice", "out_refund"))
truth_purch = sum((m.amount_untaxed if m.move_type == "in_invoice" else -m.amount_untaxed) for m in moves if m.move_type in ("in_invoice", "in_refund"))
print("CHECK truth from records: sales", truth_sales, "purchases", truth_purch)
print("CHECK_SUMMARY", "ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
