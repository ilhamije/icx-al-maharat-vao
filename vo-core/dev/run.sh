#!/usr/bin/env bash
# Helper for the local vo_core dev stack. Usage: ./run.sh init | shell <db> <script.py> | upgrade <db>
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in
  init)
    docker compose up -d db
    for d in vao_src vao_mirror; do
      docker compose run --rm odoo odoo -d "$d" -i base,account --without-demo=all --stop-after-init --no-http
    done
    ;;
  shell)
    docker compose run --rm -T odoo odoo shell -d "$2" --no-http < "scripts/$3"
    ;;
  upgrade)
    docker compose run --rm odoo odoo -d "$2" -u vo_core --stop-after-init --no-http
    ;;
  test)
    # fresh database every time: installs account + vo_core and runs the vo_core tests
    docker compose up -d db
    docker compose exec -T db psql -U odoo -d postgres -c "DROP DATABASE IF EXISTS vao_test" >/dev/null
    docker compose run --rm odoo odoo -d vao_test -i account,vo_core --test-enable --test-tags /vo_core \
      --stop-after-init --no-http --without-demo=all
    ;;
  *) echo "usage: $0 init | shell <db> <script.py> | upgrade <db> | test"; exit 1;;
esac
