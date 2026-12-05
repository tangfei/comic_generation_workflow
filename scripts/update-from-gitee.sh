#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>/tmp/comic-generation-workflow-deploy.lock
flock -n 9 || { echo "Deployment already running"; exit 1; }
git diff --quiet && git diff --cached --quiet || { echo "Local tracked changes: update refused"; exit 1; }
python3 scripts/assert-idle.py
git fetch origin master
previous=$(git rev-parse HEAD)
revision=$(git rev-parse origin/master)
if [[ "${COMIC_SKIP_BACKUP:-false}" != "true" && -f scripts/backup.sh ]]; then bash scripts/backup.sh; fi
git checkout --detach "$revision"
docker compose build studio
python3 scripts/assert-idle.py
if ! docker compose up -d --no-build --wait; then
 git checkout --detach "$previous"
 docker compose up -d --build --wait
 exit 1
fi
printf 'Deployed %s\n' "$revision"
