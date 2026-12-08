#!/usr/bin/env bash
# RESTORE TEST. Restores a dump into a SCRATCH database (name: restore_test), prints a few counts, then drops it.
# It never touches the live mirror database. Usage: ./scripts/restore-mirror-test.sh /var/backups/vao-mirror/mirror-XXXX.dump
set -euo pipefail
DUMP="${1:?usage: $0 <dump file>}"
[ -f "$DUMP" ] || { echo "no such file: $DUMP" >&2; exit 1; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
SCRATCH=restore_test
M=./scripts/mirror.sh

$M exec -T db psql -U odoo -d postgres -c "DROP DATABASE IF EXISTS $SCRATCH" >/dev/null
$M exec -T db psql -U odoo -d postgres -c "CREATE DATABASE $SCRATCH" >/dev/null
# errors about ownership/extensions are normal with --no-owner; a real failure prints below and the counts stay empty
$M exec -T db pg_restore -U odoo -d "$SCRATCH" --no-owner < "$DUMP" || echo "(pg_restore reported warnings, check the counts)"
echo "--- counts in the restored copy ---"
$M exec -T db psql -U odoo -d "$SCRATCH" -c "select 'partners' as what, count(*) from res_partner
  union all select 'accounts', count(*) from account_account
  union all select 'moves', count(*) from account_move
  union all select 'move lines', count(*) from account_move_line
  union all select 'vo_core installed', count(*) from ir_module_module where name='vo_core' and state='installed'"
$M exec -T db psql -U odoo -d postgres -c "DROP DATABASE $SCRATCH" >/dev/null
echo "scratch database dropped. Compare the counts above with the live mirror."
