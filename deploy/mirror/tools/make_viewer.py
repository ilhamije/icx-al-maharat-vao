# Runs inside `odoo shell -d <mirror db>` (guide section 6). Creates ONE read-only Odoo user so a person can log in to the
# mirror, open invoices, statements and reports, search and filter, but not change anything. Records deleted in the
# live Odoo are hidden from them (group vo_core.group_hide_source_deleted). Set the person with env vars:
#   VIEWER_LOGIN (their email) and VIEWER_NAME. The password is made here and printed ONCE: pass it on privately, never in chat.
import os
import secrets

env = env  # noqa: F821
login = os.environ.get("VIEWER_LOGIN", "").strip().lower()
name = os.environ.get("VIEWER_NAME", "").strip()
if not login or not name or "@" not in login:
    raise SystemExit("Set VIEWER_LOGIN (an email) and VIEWER_NAME first.")

Users = env["res.users"].with_context(active_test=False)
if Users.search([("login", "=", login)]):
    raise SystemExit(f"A user with login {login} already exists: nothing changed.")

groups = env.ref("base.group_user") | env.ref("account.group_account_readonly")  # internal user + Accounting "Auditor"
# records deleted in the live Odoo stay in the mirror, flagged; viewers must not see them (vo_core 19.0.0.2.0 and later)
hide = env.ref("vo_core.group_hide_source_deleted", raise_if_not_found=False)
if not hide:
    raise SystemExit("vo_core is older than 19.0.0.2.0: upgrade it first (-u vo_core), nothing changed.")
groups |= hide
group_field = "group_ids" if "group_ids" in env["res.users"]._fields else "groups_id"  # renamed in Odoo 19
password = secrets.token_urlsafe(18)
user = Users.create({"name": name, "login": login, "email": login, group_field: [(6, 0, groups.ids)], "password": password})

# self-check: what can this user do on the books?
report = {}
for model in ("account.move", "account.move.line", "account.account", "res.partner", "account.payment"):
    report[model] = {op: env[model].with_user(user).has_access(op) for op in ("read", "write", "create", "unlink")}
for model, ops in report.items():
    print("ACCESS", model, ops)
if any(ops["write"] or ops["create"] or ops["unlink"] for model, ops in report.items() if model.startswith("account.")):
    env.cr.rollback()
    raise SystemExit("This user could change accounting data: NOT created. Send me the ACCESS lines above.")
env.cr.commit()
print(f"VIEWER_CREATED {login}")
print("VIEWER_HIDES_DELETED", user.has_group("vo_core.group_hide_source_deleted"))
print("VIEWER_PASSWORD", password)
