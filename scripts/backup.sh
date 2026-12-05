#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
backup_root="${COMIC_BACKUP_DIR:-$HOME/.local/share/comic_generation_workflow/backups}"
stamp="$(date -u +%Y%m%d-%H%M%S)"
target="$backup_root/$stamp"
umask 077
mkdir -p "$target"
git rev-parse HEAD > "$target/revision.txt"
if docker compose ps --status running --services | grep -qx database; then
  docker compose exec -T database pg_dump -U comic -d comic -Fc > "$target/postgres.dump"
fi
cp .env "$target/environment.env"
runtime="${COMIC_RUNTIME:-/home/admin/projects/manhua-comic-studio}"
tar -C "$runtime" -czf "$target/runtime.tar.gz" data outputs
printf 'Backup completed: %s\n' "$target"
