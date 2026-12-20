#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dir="${ASTER_BACKUP_DIR:-$HOME/aster-backups}"
mkdir -p "$dir"
chmod 700 "$dir"
file="$dir/aster-$(date -u +%Y%m%dT%H%M%SZ).dump"
tmp="$(mktemp "$dir/.dump.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
docker compose --env-file .env.production exec -T db sh -c 'pg_dump --format=custom --username="$POSTGRES_USER" "$POSTGRES_DB"' > "$tmp"
test -s "$tmp"
mv "$tmp" "$file"
echo "Backup: $file"
