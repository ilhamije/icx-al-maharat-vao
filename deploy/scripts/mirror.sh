#!/usr/bin/env bash
# Runs docker compose for the mirror stack from anywhere:  ./scripts/mirror.sh ps | up -d db | logs -f odoo | ...
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
[ -f mirror/.env ] || { echo "mirror/.env is missing: cp mirror/.env.example mirror/.env, fill it, chmod 600" >&2; exit 1; }
exec docker compose -f docker-compose.mirror.yml --env-file mirror/.env "$@"
