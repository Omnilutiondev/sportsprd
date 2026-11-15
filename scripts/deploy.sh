#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/sports-prediction"
TARGET="/var/www/omnilutioncorp.clodhost.com/public/sportsprd"

mkdir -p "$TARGET/static"
install -m 644 "$ROOT/frontend/index.html" "$TARGET/index.html"
install -m 644 "$ROOT/frontend/static/styles.css" "$TARGET/static/styles.css"
install -m 644 "$ROOT/frontend/static/app.js" "$TARGET/static/app.js"
chown -R www-data:www-data "$TARGET/index.html" "$TARGET/static"

systemctl restart sportsprd.service
sleep 1
curl -sf -o /dev/null "http://127.0.0.1:8090/healthz" || {
  echo "service failed to become healthy" >&2
  journalctl -u sportsprd.service -n 20 --no-pager >&2
  exit 1
}
echo "deployed to $TARGET and service healthy"
