#!/usr/bin/env bash
# Back up the database and the uploaded files (toolkits, slide images, templates).
#   deploy/backup.sh [target-dir]      default: ./backups ; keeps 14 days
# Schedule it daily, e.g. with cron:  15 1 * * *  cd /opt/am-pitch-assistant && deploy/backup.sh >> backups/backup.log 2>&1
# Copy the backup folder to another machine or storage as well: a backup on the same disk is not enough.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${1:-backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
TS="$(date +%Y%m%d-%H%M%S)"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
mkdir -p "$DEST"

$COMPOSE exec -T db pg_dump -U am -d am_pitch -Fc > "$DEST/db-$TS.dump.part"
mv "$DEST/db-$TS.dump.part" "$DEST/db-$TS.dump"
$COMPOSE exec -T api tar -C /data -czf - storage > "$DEST/storage-$TS.tar.gz.part"
mv "$DEST/storage-$TS.tar.gz.part" "$DEST/storage-$TS.tar.gz"

find "$DEST" -maxdepth 1 \( -name 'db-*.dump' -o -name 'storage-*.tar.gz' \) -mtime +"$KEEP_DAYS" -delete
echo "$(date -Is) backup ok: $DEST/db-$TS.dump $DEST/storage-$TS.tar.gz"
