#!/usr/bin/env bash
# Refresh the private multisport dataset and rerun the GBM kernel at most weekly.
set -euo pipefail

cd /opt/sports-prediction

OUT=/var/lib/sports-prediction/kaggle-export
CACHE=/var/lib/sports-prediction/kaggle-cache
STAMP=/var/lib/sports-prediction/kaggle-weekly.stamp
KAGGLE=.venv/bin/kaggle

mkdir -p "$OUT" "$CACHE"

if [ -f "$STAMP" ]; then
  age=$(( $(date +%s) - $(stat -c %Y "$STAMP") ))
  if [ "$age" -lt 518400 ]; then
    echo "weekly guard: last run $((age / 3600))h ago, skipping"
    exit 0
  fi
fi

KAGGLE_SOURCE_CACHE="$CACHE" .venv/bin/python scripts/kaggle_source_export.py \
  --out "$OUT" >> /var/log/sportsprd-kaggle.log 2>&1

new_hash=$(sha256sum "$OUT/manifest.json" | cut -d' ' -f1)
old_hash=$(cat /var/lib/sports-prediction/kaggle-export.hash 2>/dev/null || true)
if [ "$new_hash" = "$old_hash" ]; then
  echo "dataset unchanged"
  touch "$STAMP"
  exit 0
fi

"$KAGGLE" datasets version -p "$OUT" -m "Weekly refresh $(date -u +%F)" \
  >> /var/log/sportsprd-kaggle.log 2>&1
"$KAGGLE" kernels push -p kaggle/multisport_gbm \
  >> /var/log/sportsprd-kaggle.log 2>&1

echo "$new_hash" > /var/lib/sports-prediction/kaggle-export.hash
touch "$STAMP"
echo "dataset versioned and kernel pushed"
