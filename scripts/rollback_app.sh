#!/usr/bin/env bash
set -euo pipefail

ROOT="/opt/sports-prediction"
COMMIT="${1:-}"
if [ -z "$COMMIT" ]; then
  echo "usage: rollback_app.sh <commit>" >&2
  exit 1
fi

cd "$ROOT"
if [ -n "$(git status --porcelain)" ]; then
  echo "working tree is not clean; commit or stash changes before rollback" >&2
  exit 1
fi
if ! git rev-parse --verify "${COMMIT}^{commit}" >/dev/null 2>&1; then
  echo "unknown commit: $COMMIT" >&2
  exit 1
fi
if ! git merge-base --is-ancestor "$COMMIT" HEAD; then
  echo "$COMMIT is not an ancestor of HEAD; choose a commit from this branch" >&2
  exit 1
fi
TARGET_SHA="$(git rev-parse "$COMMIT^{commit}")"
HEAD_SHA="$(git rev-parse HEAD)"
if [ "$TARGET_SHA" = "$HEAD_SHA" ]; then
  echo "already at $COMMIT"
  exit 0
fi

echo "backing up database and models before rollback"
bash scripts/backup.sh

echo "reverting commits after $COMMIT"
git revert --no-commit "${COMMIT}..HEAD"
git commit -m "Rollback app to ${COMMIT}"
echo "If this rollback crosses a schema migration, restore the matching backup instead:"
echo "  bash scripts/restore.sh /var/backups/sportsprd/<archive>.tar.gz"

bash scripts/deploy.sh
