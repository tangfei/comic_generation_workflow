#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-status}" in
 start) docker compose up -d --wait ;;
 stop) docker compose stop ;;
 restart) docker compose restart ;;
 status) docker compose ps ;;
 logs) docker compose logs -f --tail 100 ;;
 build) docker compose build ;;
 backup) bash scripts/backup.sh ;;
 update) bash scripts/update-from-gitee.sh ;;
 *) echo "Usage: $0 start|stop|restart|status|logs|build|backup|update"; exit 2 ;;
esac
