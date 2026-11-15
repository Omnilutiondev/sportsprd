#!/usr/bin/env bash
set -euo pipefail
cd /opt/sports-prediction

.venv/bin/python scripts/train_hockey.py
.venv/bin/python scripts/backtest.py
.venv/bin/python scripts/run_cycle.py
