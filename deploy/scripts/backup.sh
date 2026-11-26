#!/usr/bin/env bash
# Dump the database to a compressed file, keep 14 days locally, and copy it off the server
# when VAO_BACKUP_REMOTE is set in .env (an rclone remote:path, for example a DigitalOcean Space).
# A backup that only lives on the server is lost together with the server.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
ENV_FILE="${VAO_ENV_FILE:-./.env}"
set -a; . "$ENV_FILE"; set +a

DIR="${VAO_BACKUP_DIR:-/var/backups/vao}"
mkdir -p "$DIR"
FILE="$DIR/vao-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"

docker compose exec -T postgres pg_dump -U vao -d vao --no-owner | gzip -9 > "$FILE.partial"
# a dump that is almost empty means something went wrong
[ "$(stat -c %s "$FILE.partial" 2>/dev/null || stat -f %z "$FILE.partial")" -gt 500 ] \
  || { echo "backup too small, discarded" >&2; rm -f "$FILE.partial"; exit 1; }
mv "$FILE.partial" "$FILE"
chmod 600 "$FILE"
find "$DIR" -name 'vao-*.sql.gz' -mtime +14 -delete
echo "backup written: $FILE"

if [ -n "${VAO_BACKUP_REMOTE:-}" ]; then
  rclone copy "$FILE" "$VAO_BACKUP_REMOTE"
  echo "copied off-site: $VAO_BACKUP_REMOTE"
else
  echo "WARNING: VAO_BACKUP_REMOTE is not set, this backup exists only on this server" >&2
fi
