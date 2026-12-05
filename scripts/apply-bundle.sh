#!/usr/bin/env bash
set -euo pipefail
cd /home/admin/projects/comic_generation_workflow
revision="${1:?commit required}"
[[ "$revision" =~ ^[0-9a-f]{40}$ ]] || exit 2
test -d .git || git init
git fetch /home/admin/projects/comic-generation-workflow-update.bundle master
git cat-file -e "$revision^{commit}"
previous=$(git rev-parse HEAD 2>/dev/null || true)
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then git reset --hard "$revision"; fi
git checkout --detach "$revision"
if ! docker compose up -d --build --wait; then
 if [[ -n "$previous" ]]; then git checkout --detach "$previous"; docker compose up -d --build --wait; fi
 exit 1
fi
printf 'Deployed %s\n' "$revision"
