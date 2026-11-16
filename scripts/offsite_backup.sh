#!/usr/bin/env bash
set -euo pipefail

SRC="/var/backups/sportsprd"
DEST="${OFFSITE_DEST:-}"

if [ -z "$DEST" ]; then
  echo '{"status":"skipped","detail":"OFFSITE_DEST is not configured"}'
  exit 0
fi

LATEST="$(ls -1t "$SRC"/sportsprd-*.tar.gz 2>/dev/null | head -n 1 || true)"
if [ -z "$LATEST" ]; then
  echo '{"status":"fail","detail":"no local backup archive found"}'
  exit 1
fi

case "$DEST" in
  *:*) ;;
  *) mkdir -p "$DEST" ;;
esac

rsync -az --partial "$LATEST" "$DEST/"
echo "{\"status\":\"ok\",\"file\":\"$(basename "$LATEST")\",\"destination\":\"$DEST\"}"
