#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'docker compose stop' EXIT
trap 'exit 0' INT TERM HUP
docker compose up -d --wait
# Keep the Sync lease alive across intentional container replacement during deployment.
while :; do sleep 3 & wait $!; done
