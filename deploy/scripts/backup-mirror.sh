#!/usr/bin/env bash
# Backs up the MIRROR: database dump (pg_dump custom format) + Odoo filestore, keeps 14 days locally and copies both
# off the server when MIRROR_BACKUP_REMOTE is set in mirror/.env. Run by cron every night at 01:00 (before the 02:00 sync).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
set -a; . ./mirror/.env; set +a
DB="${MIRROR_DB:-vao_mirror}"
DIR="${MIRROR_BACKUP_DIR:-/var/backups/vao-mirror}"
mkdir -p "$DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="$DIR/mirror-$STAMP.dump"
FILES="$DIR/mirror-files-$STAMP.tar.gz"

size() { stat -c %s "$1" 2>/dev/null || stat -f %z "$1"; }

./scripts/mirror.sh exec -T db pg_dump -U odoo -Fc -d "$DB" > "$DUMP.partial"
[ "$(size "$DUMP.partial")" -gt 20000 ] || { echo "dump too small, discarded" >&2; rm -f "$DUMP.partial"; exit 1; }
mv "$DUMP.partial" "$DUMP"

# the filestore lives in the odoo-data volume (compose project vao-mirror)
# The container runs as root, so it hands the archive to the calling user itself; otherwise the chmod below fails
# ("Operation not permitted") and set -e stops the script before the off-site copy.
docker run --rm -e HUID="$(id -u)" -e HGID="$(id -g)" -e STAMP="$STAMP" \
  -v vao-mirror_odoo-data:/data:ro -v "$DIR":/out alpine \
  sh -c 'tar czf "/out/mirror-files-$STAMP.tar.gz" -C /data . && chown "$HUID:$HGID" "/out/mirror-files-$STAMP.tar.gz"'
chmod 600 "$DUMP" "$FILES"

find "$DIR" -name 'mirror-*' -mtime +14 -delete
echo "backup written: $DUMP ($(size "$DUMP") bytes) and $FILES"

if [ -n "${MIRROR_BACKUP_REMOTE:-}" ]; then
  # With MIRROR_REQUIRE_ENCRYPTED=1 the upload only happens when the remote is an rclone "crypt" remote (the files are then
  # encrypted before they leave the server). The local backup above is already written; this only stops a PLAINTEXT upload
  # if the setting is ever pointed at the plain Space by mistake.
  if [ "${MIRROR_REQUIRE_ENCRYPTED:-0}" = "1" ]; then
    RNAME="${MIRROR_BACKUP_REMOTE%%:*}"
    rclone config show "$RNAME" 2>/dev/null | grep -Eq '^type *= *crypt' \
      || { echo "ERROR: MIRROR_REQUIRE_ENCRYPTED=1 but '$RNAME' is not an rclone crypt remote: nothing was uploaded" >&2; exit 1; }
  fi
  rclone copy "$DUMP" "$MIRROR_BACKUP_REMOTE"
  rclone copy "$FILES" "$MIRROR_BACKUP_REMOTE"
  echo "copied off-site: $MIRROR_BACKUP_REMOTE"
else
  echo "WARNING: MIRROR_BACKUP_REMOTE is not set, this backup exists only on this server" >&2
fi
