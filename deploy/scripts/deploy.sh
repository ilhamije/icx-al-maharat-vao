#!/usr/bin/env bash
# Deploy one exact git tag of the product repo. Releases only: a branch name or a loose commit is refused.
#
#   ./scripts/deploy.sh <tag>
#   ./scripts/deploy.sh v0.1.0
#
# The whole repo (vo-api, vo-app, deploy) moves to that tag together, so the API and the app
# can never be on different versions. Rolling back: RUNBOOK section 11 (after a release with a migration, its
# downgrade comes FIRST, or the older tag cannot start).
set -euo pipefail

if [ "$#" -ne 1 ]; then
  echo "usage: $0 <tag>" >&2
  exit 2
fi
TAG="$1"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$HERE"

[ -f .env ] || { echo ".env is missing (copy .env.example)" >&2; exit 1; }

echo "== backup before deploy"
./scripts/backup.sh || echo "backup skipped (no database yet?)"

echo "== checkout"
git -C "$ROOT" fetch --tags --prune origin
git -C "$ROOT" rev-parse -q --verify "refs/tags/$TAG" >/dev/null \
  || { echo "$TAG is not a tag in this repo" >&2; exit 1; }
git -C "$ROOT" checkout --detach "$TAG"
# deploy.sh itself may differ at the new tag; the next run uses the new copy.

echo "== build"
docker compose build

echo "== start (migrations run first)"
docker compose up -d --remove-orphans

echo "== wait for health"
api=starting; app=starting
for i in $(seq 1 40); do
  api="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q api)" 2>/dev/null || echo starting)"
  app="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q app)" 2>/dev/null || echo starting)"
  [ "$api" = healthy ] && [ "$app" = healthy ] && break
  sleep 3
done
if [ "$api" != healthy ] || [ "$app" != healthy ]; then
  echo "NOT HEALTHY: api=$api app=$app. Logs: docker compose logs --tail=100 api app" >&2
  exit 1
fi

echo "$(date -u +%FT%TZ) $TAG" >> DEPLOYED
echo "deployed: $TAG"
