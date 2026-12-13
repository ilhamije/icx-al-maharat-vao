#!/usr/bin/env python3
"""To-do probe: READ-ONLY look at the client's live Odoo before the to-do sync is switched on. Python standard library only.

    SRC_URL=https://<client>.odoo.com SRC_DB=<database> SRC_KEY=<the sync user's api key> \
        python3 deploy/mirror/tools/probe_activities.py

It calls only search_count, fields_get and search_read. It answers four questions with the SAME key the worker uses:
  1. can the sync user read to-dos (mail.activity) at all, and how many exist;
  2. does the source have every field the sync reads;
  3. on which models are the to-dos (on contacts, entries and payments they attach to the record; on any other model, for example the
     client's cash request, they attach to a small reference record that only carries the name);
  4. can it read the login of the people the to-dos are assigned to (res.users), because that is how the mirror finds the user.
Only counts and model names are printed, never a summary, a note or a person's name. The key is never printed.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter

READ_ONLY = {"search_count", "fields_get", "search_read"}
WANTED = ["summary", "note", "date_deadline", "res_model", "res_id", "res_name", "user_id", "activity_type_id", "write_date"]
COPIED = {"res.partner", "account.move", "account.payment"}

url, db, key = os.environ.get("SRC_URL", ""), os.environ.get("SRC_DB", ""), os.environ.get("SRC_KEY", "")
if not (url and db and key):
    sys.exit("set SRC_URL, SRC_DB and SRC_KEY (see the top of this file)")
url = url.rstrip("/")


def call(model, method, payload):
    if method not in READ_ONLY:
        raise SystemExit(f"refused: {method} is not a read-only method")
    req = urllib.request.Request(
        f"{url}/json/2/{model}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"bearer {key}", "X-Odoo-Database": db, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"__error__": f"HTTP {e.code}"}  # never print the body: it can contain records
    except Exception as e:  # noqa: BLE001
        return {"__error__": type(e).__name__}


def bad(x):
    return isinstance(x, dict) and "__error__" in x


problems = 0
print(f"Source: {url}  database: {db}\n")

count = call("mail.activity", "search_count", {"domain": []})
if bad(count):
    print(f"1. to-dos readable?  NO ({count['__error__']}): the sync user cannot read mail.activity. Do not switch the to-do sync on.")
    sys.exit(1)
print(f"1. to-dos readable?  yes, {count} open to-do(s) visible to this key")

fields = call("mail.activity", "fields_get", {"attributes": ["type"]})
missing = [f for f in WANTED if bad(fields) or f not in fields]
problems += bool(missing)
print(f"2. missing fields:   {', '.join(missing) or 'none'}")

rows = call("mail.activity", "search_read", {"domain": [], "fields": ["res_model", "user_id"], "limit": 5000})
if bad(rows):
    print(f"3. by model:         could not read ({rows['__error__']})")
    sys.exit(1)
by_model = Counter(r["res_model"] for r in rows)
print("3. to-dos by model (attached to the record itself: " + ", ".join(sorted(COPIED)) + "):")
for model, n in by_model.most_common():
    print(f"     {model:32} {n:>6}  {'on the record' if model in COPIED else 'on a reference record'}")
print(f"     (read {len(rows)} of {count})")

users = sorted({r["user_id"][0] for r in rows if r.get("user_id")})
got = call("res.users", "search_read", {"domain": [["id", "in", users]], "fields": ["login"], "context": {"active_test": False}})
if bad(got):
    print(f"4. assignee logins:  NO ({got['__error__']}): the sync user cannot read res.users; the sync would skip every to-do.")
    problems += 1
else:
    with_login = sum(1 for u in got if u.get("login"))
    print(f"4. assignee logins:  {with_login} of {len(users)} assignee(s) have a readable login")
    print("   The mirror needs a user with the SAME login for each person who should see a to-do there (guide section 9).")

print("\nRESULT:", "PROBLEMS FOUND, read the lines above" if problems else "ok, the to-do sync can be switched on")
