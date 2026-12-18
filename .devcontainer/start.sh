#!/usr/bin/env bash
# Every (re)start of the codespace: start the containers again (they do not restart on their own in dev mode).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || exit 0   # first start: setup.sh does the work
for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
docker compose up -d
