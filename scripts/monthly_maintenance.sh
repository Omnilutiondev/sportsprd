#!/usr/bin/env bash
set -euo pipefail
cd /opt/sports-prediction

LOCK="/var/lib/sports-prediction/sportsprd-maintenance.lock"
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "maintenance lock held; skipping monthly maintenance this window"
  exit 0
fi

echo "== full retrain =="
.venv/bin/python scripts/train_hockey.py
.venv/bin/python scripts/train_tennis.py
.venv/bin/python scripts/train_team.py --sport volleyball
.venv/bin/python scripts/train_team.py --sport esports
.venv/bin/python scripts/train_totals.py --sport volleyball
.venv/bin/python scripts/train_totals.py --sport esports
.venv/bin/python scripts/train_totals.py --sport tennis
.venv/bin/python scripts/backtest.py

echo "== restore drill =="
.venv/bin/python scripts/restore_drill.py

echo "== dependency report =="
.venv/bin/pip list --outdated > reports/dependency-report.txt 2>&1 || true
wc -l reports/dependency-report.txt
