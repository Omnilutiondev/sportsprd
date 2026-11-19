#!/usr/bin/env bash
set -euo pipefail

ARCHIVE="${1:-}"
if [ -z "$ARCHIVE" ] || [ ! -f "$ARCHIVE" ]; then
  echo "usage: restore.sh /var/backups/sportsprd/sportsprd-YYYYMMDDTHHMMSSZ.tar.gz" >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

tar -xzf "$ARCHIVE" -C "$TMP"
CHECK="$(sqlite3 "$TMP/sportsprd/sports.sqlite" 'PRAGMA integrity_check;')"
if [ "$CHECK" != "ok" ]; then
  echo "archive failed integrity check: $CHECK" >&2
  exit 1
fi

systemctl stop sportsprd.service sportsprd-cycle.timer sportsprd-retrain.timer \
  sportsprd-retrain-queue.timer sportsprd-retrain-queue.service \
  sportsprd-ui-check.timer sportsprd-ui-check.service

install -o www-data -g www-data -m 600 "$TMP/sportsprd/sports.sqlite" /var/lib/sports-prediction/sports.sqlite
rm -f /var/lib/sports-prediction/sports.sqlite-wal /var/lib/sports-prediction/sports.sqlite-shm

if [ -d "$TMP/sportsprd/models" ]; then
  cp -a "$TMP/sportsprd/models/." /opt/sports-prediction/models/artifacts/
fi
if [ -d "$TMP/sportsprd/reports" ]; then
  cp -a "$TMP/sportsprd/reports/." /opt/sports-prediction/reports/
fi
chown -R www-data:www-data /opt/sports-prediction/models/artifacts /opt/sports-prediction/reports /var/lib/sports-prediction

systemctl start sportsprd.service sportsprd-cycle.timer sportsprd-retrain.timer \
  sportsprd-retrain-queue.timer sportsprd-ui-check.timer
sleep 2
curl -sf http://127.0.0.1:8090/healthz >/dev/null && echo "restored from $ARCHIVE and healthy"
