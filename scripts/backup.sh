#!/usr/bin/env bash
set -euo pipefail

DB="${DATABASE_PATH:-/var/lib/sports-prediction/sports.sqlite}"
DEST="/var/backups/sportsprd"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$DEST"

sqlite3 "$DB" ".backup '$TMP/sports.sqlite'"
CHECK="$(sqlite3 "$TMP/sports.sqlite" 'PRAGMA integrity_check;')"
if [ "$CHECK" != "ok" ]; then
  echo "integrity check failed: $CHECK" >&2
  exit 1
fi

mkdir -p "$TMP/sportsprd"
mv "$TMP/sports.sqlite" "$TMP/sportsprd/sports.sqlite"
cp -a /opt/sports-prediction/models/artifacts "$TMP/sportsprd/models" 2>/dev/null || true
cp -a /opt/sports-prediction/reports "$TMP/sportsprd/reports" 2>/dev/null || true

tar -czf "$DEST/sportsprd-$STAMP.tar.gz" -C "$TMP" sportsprd
chmod 600 "$DEST/sportsprd-$STAMP.tar.gz"
chmod 750 "$DEST"
rm -f "$DEST"/sports-*.sqlite.gz
ls -1t "$DEST"/sportsprd-*.tar.gz | tail -n +8 | xargs -r rm -f
chmod 640 "$DB" 2>/dev/null || true
echo "backup written: $DEST/sportsprd-$STAMP.tar.gz"
