#!/usr/bin/env bash
# Restore a backup made by deploy/backup.sh. This REPLACES the current data.
#   deploy/restore.sh backups/db-YYYYMMDD-HHMMSS.dump backups/storage-YYYYMMDD-HHMMSS.tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."
DB_DUMP="${1:?database dump file}"
FILES="${2:?storage archive file}"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"

read -r -p "This replaces ALL current data with the backup. Type RESTORE to continue: " ok
[ "$ok" = "RESTORE" ] || { echo "Cancelled"; exit 1; }

$COMPOSE stop proxy web worker api
$COMPOSE up -d db
$COMPOSE exec -T db pg_restore -U am -d am_pitch --clean --if-exists --no-owner < "$DB_DUMP"
$COMPOSE run --rm --no-deps -T --entrypoint sh api -c 'rm -rf /data/storage/* && tar -C /data -xzf -' < "$FILES"
$COMPOSE up -d
echo "Restore finished. Open the app and check a project and a toolkit download."
