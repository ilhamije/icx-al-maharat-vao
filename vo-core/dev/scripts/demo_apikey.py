# Runs inside `odoo shell -d <db>`. Prints an API key for the admin user (demo databases only).
import datetime
env = env  # noqa: F821
admin = env.ref("base.user_admin")
key = env["res.users.apikeys"].with_user(admin).sudo()._generate(
    "rpc", "vao-demo", datetime.datetime.now() + datetime.timedelta(days=1))
env.cr.commit()
print("DEMO_KEY", key)
