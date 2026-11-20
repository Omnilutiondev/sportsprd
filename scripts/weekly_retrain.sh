#!/usr/bin/env bash
set -euo pipefail
cd /opt/sports-prediction

LOCK="/var/lib/sports-prediction/sportsprd-maintenance.lock"
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "maintenance lock held; skipping retrain this window"
  exit 0
fi

.venv/bin/python scripts/run_retrain_queue.py --lock-held --limit 4

.venv/bin/python scripts/train_hockey.py
.venv/bin/python scripts/train_tennis.py
.venv/bin/python scripts/train_team.py --sport volleyball
.venv/bin/python scripts/train_team.py --sport esports
.venv/bin/python scripts/train_team.py --sport esports --title CS2
.venv/bin/python scripts/train_team.py --sport esports --title "League of Legends"
.venv/bin/python scripts/train_totals.py --sport volleyball
.venv/bin/python scripts/train_totals.py --sport esports
.venv/bin/python scripts/train_totals.py --sport tennis
.venv/bin/python scripts/backtest.py
