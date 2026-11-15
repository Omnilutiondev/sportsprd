#!/usr/bin/env bash
set -euo pipefail
cd /opt/sports-prediction

LOCK="/var/lib/sports-prediction/sportsprd-maintenance.lock"
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "maintenance lock held; skipping retrain this window"
  exit 0
fi

.venv/bin/python scripts/train_hockey.py
.venv/bin/python scripts/train_tennis.py
.venv/bin/python scripts/backtest.py
