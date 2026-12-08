# Runs inside `odoo shell -d <mirror db>` (see the week 1 guide, day 2). Prints an API key for the mirror's admin user:
# the sync worker uses it to write into the mirror. Run it once; the key is shown only now. Never paste it into chat.
import datetime

env = env  # noqa: F821
admin = env.ref("base.user_admin")
key = None
for days in (365, 180, 90, 30):
    try:
        key = env["res.users.apikeys"].with_user(admin).sudo()._generate(
            "rpc", "vao-sync-worker", datetime.datetime.now() + datetime.timedelta(days=days))
        env.cr.commit()
        print(f"KEY_VALID_DAYS {days}  (put a reminder in the calendar to make a new key before it ends)")
        break
    except Exception as exc:  # noqa: BLE001  the server refuses a longer life than the user's group allows
        env.cr.rollback()
        print(f"{days} days refused: {type(exc).__name__}")
print("MIRROR_KEY", key)
