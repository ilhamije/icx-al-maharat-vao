# Runs inside `odoo shell -d <mirror db>`, after vo_core was upgraded to 19.0.0.2.0. Puts the viewer logins that already exist
# (made by make_viewer.py before that version) in the group that hides records deleted in the live Odoo.
# A viewer = an active internal user with Accounting "Auditor" who may NOT change entries; the admin and the sync's user
# are never touched (they must keep seeing flagged records: the sync's deletion and drift passes depend on that).
# Shows the list and changes nothing unless APPLY=1 is set. Safe to run twice.
import os

env = env  # noqa: F821
apply = os.environ.get("APPLY") == "1"
hide = env.ref("vo_core.group_hide_source_deleted", raise_if_not_found=False)
if not hide:
    raise SystemExit("vo_core is older than 19.0.0.2.0: upgrade it first (-u vo_core), nothing changed.")

group_field = "group_ids" if "group_ids" in env["res.users"]._fields else "groups_id"  # renamed in Odoo 19
auditor = env.ref("account.group_account_readonly")
viewers = env["res.users"].search([("share", "=", False), (group_field, "in", auditor.ids)]).filtered(
    lambda u: not u.has_group("base.group_system") and not env["account.move"].with_user(u).has_access("write"))
skipped = env["res.users"].search([("share", "=", False), (group_field, "in", auditor.ids)]) - viewers

for u in skipped:
    print("SKIPPED_NOT_A_VIEWER", u.login)
for u in viewers:
    print("ALREADY_HIDES" if u.has_group("vo_core.group_hide_source_deleted") else "VIEWER", u.login)
todo = viewers.filtered(lambda u: not u.has_group("vo_core.group_hide_source_deleted"))
if not apply:
    print(f"DRY_RUN {len(todo)} viewer(s) would be changed. Run again with APPLY=1 to change them.")
    raise SystemExit(0)
todo.write({group_field: [(4, hide.id)]})
env.cr.commit()
print(f"APPLIED {len(todo)}")
for u in viewers:
    print("CHECK", u.login, u.has_group("vo_core.group_hide_source_deleted"))
