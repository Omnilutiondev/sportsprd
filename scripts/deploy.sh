#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/sports-prediction"
TARGET="/var/www/omnilutioncorp.clodhost.com/public/sportsprd"

cd "$ROOT"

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
import subprocess

from app import db
from app.services import game, runpod

db.init_db()
conn = db.connect()
applied = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
assert applied == db.SCHEMA_VERSION, f"schema v{applied} != code v{db.SCHEMA_VERSION}"

commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
game.set_fact(conn, "deploy", {"commit": commit, "schema": applied, "deployed_at": db.utcnow()})
checks = runpod.checks(conn)
for check in checks:
    print(check["status"], check["check"], "|", check["detail"])
blocking = [
    check for check in checks
    if check["check"] in ("schema_version", "board_guard") and check["status"] == "fail"
]
conn.close()
assert not blocking, f"deploy blocked by Run Pod: {[c['check'] for c in blocking]}"
print(f"schema v{applied} verified; deployed commit {commit[:12]} recorded")
PY

echo "deployed to $TARGET and service healthy"
