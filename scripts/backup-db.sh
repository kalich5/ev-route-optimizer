#!/usr/bin/env bash
# Nightly PostgreSQL dump of the EV stack (specs/DEPLOYMENT.md, "Zálohy").
# Run on the VM from the repository root, e.g. cron: 30 2 * * * /opt/ev-route-optimizer/scripts/backup-db.sh
# Writes $EV_DATA_DIR/backups/ev-<UTC time>.dump (pg_dump custom format) and keeps KEEP_DAYS days.
# Copying the dumps off the VM (NAS / offsite) is a separate step: see development/VM-RUNBOOK.md.
set -euo pipefail

cd "$(dirname "$0")/.."
set -a
# shellcheck disable=SC1091
. docker/.env
set +a

KEEP_DAYS="${KEEP_DAYS:-14}"
dir="${EV_DATA_DIR:?EV_DATA_DIR missing in docker/.env}/backups"
mkdir -p "$dir"
chmod 700 "$dir"

file="$dir/ev-$(date -u +%Y%m%dT%H%M%SZ).dump"
tmp="$file.partial"
trap 'rm -f "$tmp"' EXIT  # no half-written dump left behind on failure
docker compose -f docker/compose.yml exec -T postgres \
  pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" > "$tmp"
# A dump that pg_restore cannot list is not a backup: keep the old ones and fail loudly.
docker compose -f docker/compose.yml exec -T postgres pg_restore --list < "$tmp" > /dev/null
mv "$tmp" "$file"
chmod 600 "$file"

find "$dir" -name 'ev-*.dump' -mtime +"$KEEP_DAYS" -delete
echo "backup ok: $file ($(du -h "$file" | cut -f1))"
