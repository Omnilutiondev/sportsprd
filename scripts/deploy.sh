#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/sports-prediction"
TARGET="/var/www/omnilutioncorp.clodhost.com/public/sportsprd"

mkdir -p "$TARGET/static"
install -m 644 "$ROOT/frontend/index.html" "$TARGET/index.html"
install -m 644 "$ROOT"/frontend/static/* "$TARGET/static/"
chown -R www-data:www-data "$TARGET/index.html" "$TARGET/static"

systemctl restart sportsprd.service
healthy=0
for _ in $(seq 1 30); do
  if curl -sf -o /dev/null "http://127.0.0.1:8090/healthz"; then
    healthy=1
    break
  fi
  sleep 1
done
if [ "$healthy" -ne 1 ]; then
  echo "service failed to become healthy" >&2
  journalctl -u sportsprd.service -n 20 --no-pager >&2
  exit 1
fi
"$ROOT/.venv/bin/python" - <<'PY'
from app import db
db.init_db()
conn = db.connect()
applied = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
conn.close()
assert applied == db.SCHEMA_VERSION, f"schema v{applied} != code v{db.SCHEMA_VERSION}"
print(f"schema v{applied} verified")
PY

echo "deployed to $TARGET and service healthy"
