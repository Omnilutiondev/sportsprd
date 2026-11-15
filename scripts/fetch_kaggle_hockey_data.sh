#!/usr/bin/env bash

set -euo pipefail

if [[ -z "${KAGGLE_USERNAME:-}" || -z "${KAGGLE_KEY:-}" ]]; then
  echo "KAGGLE_USERNAME and KAGGLE_KEY must be set."
  exit 1
fi

DATASET="${1:-${KAGGLE_DATASET:-mattop/nhl-game-data}}"
OUTPUT_DIR="${2:-data/hockey}"

mkdir -p "${OUTPUT_DIR}"

echo "Downloading Kaggle dataset: ${DATASET}"
kaggle datasets download -d "${DATASET}" -p "${OUTPUT_DIR}" --unzip

echo "Dataset downloaded to ${OUTPUT_DIR}"
