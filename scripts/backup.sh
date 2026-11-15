#!/usr/bin/env bash
set -euo pipefail

DB="${DATABASE_PATH:-/var/lib/sports-prediction/sports.sqlite}"
DEST="/var/backups/sportsprd"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

mkdir -p "$DEST"
sqlite3 "$DB" ".backup '$DEST/sports-$STAMP.sqlite'"
gzip -f "$DEST/sports-$STAMP.sqlite"

ls -1t "$DEST"/sports-*.sqlite.gz | tail -n +8 | xargs -r rm -f
echo "backup written: $DEST/sports-$STAMP.sqlite.gz"
