#!/usr/bin/env python3
"""S0 probe: READ-ONLY look at the client's live Odoo. Python standard library only; run it on any machine with python3.

    SRC_URL=https://<client>.odoo.com SRC_DB=<database> SRC_KEY=<read-only api key> \
        python3 deploy/mirror/tools/s0_probe.py

It calls only search_count, fields_get and search_read (it refuses every other method). It prints, per synced model:
how many records exist (including archived), which fields of our spec the source does not have, and how long a page of
1,000 journal lines takes. Nothing is written anywhere except the report it prints. The key is read from the environment
and never printed. Paste the output into the daily note: it decides the droplet size and how long the first load takes.
"""
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.request

READ_ONLY = {"search_count", "fields_get", "search_read"}
HERE = os.path.dirname(os.path.abspath(__file__))
SPECS_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "..", "vo-api", "app", "sync", "specs.py"))

url, db, key = os.environ.get("SRC_URL", ""), os.environ.get("SRC_DB", ""), os.environ.get("SRC_KEY", "")
if not (url and db and key):
    sys.exit("set SRC_URL, SRC_DB and SRC_KEY (see the top of this file)")
url = url.rstrip("/")

spec = importlib.util.spec_from_file_location("specs", SPECS_PATH)
specs = importlib.util.module_from_spec(spec)
sys.modules["specs"] = specs  # dataclasses needs the module registered
spec.loader.exec_module(specs)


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


ALL = {"active_test": False}
print(f"Source: {url}  database: {db}\n")
print(f"{'model':32} {'records':>10}  missing fields")
problems = 0
for s in specs.ORDERED:
    count = call(s.model, "search_count", {"domain": [], "context": ALL})
    fields = call(s.model, "fields_get", {"attributes": ["type"]})
    if isinstance(count, dict) or "__error__" in fields:
        err = count["__error__"] if isinstance(count, dict) else fields["__error__"]
        print(f"{s.model:32} {'ERROR':>10}  {err}")
        problems += 1
        continue
    missing = [f for f in s.read_fields() if f not in fields]
    problems += bool(missing)
    print(f"{s.model:32} {count:>10}  {', '.join(missing) or '-'}")

line_spec = specs.SPECS["account.move.line"]
fields = call("account.move.line", "fields_get", {"attributes": ["type"]})
if "__error__" not in fields:
    names = [f for f in line_spec.read_fields() if f in fields]
    t0 = time.time()
    rows = call("account.move.line", "search_read",
                {"domain": [], "fields": names, "order": "write_date asc, id asc", "limit": 1000, "context": ALL})
    dt = time.time() - t0
    if isinstance(rows, list):
        print(f"\nOne page of {len(rows)} journal lines took {dt:.1f} s.")
        total = call("account.move.line", "search_count", {"domain": [], "context": ALL})
        if isinstance(total, int) and rows:
            print(f"Estimate for all {total} lines at this speed: {total / len(rows) * dt / 60:.0f} minutes (reading only).")
print("\nProblems found:", problems, "(0 means every model answered and no spec field is missing)")
