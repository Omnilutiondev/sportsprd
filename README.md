# sportsprd

## Hockey data pipeline (Kaggle + GitHub Actions)

This repository now includes a GitHub Actions workflow to download hockey training data from Kaggle on GitHub-hosted runners (free tier).

### Setup

1. Create Kaggle API credentials from your Kaggle account.
2. Add the following repository secrets:
   - `KAGGLE_USERNAME`
   - `KAGGLE_KEY`
3. (Optional) Add a repository variable:
   - `KAGGLE_HOCKEY_DATASET` (example: `mattop/nhl-game-data`)

### Run

- Manually: **Actions** → **Hockey Kaggle Data Sync** → **Run workflow**
- Scheduled: workflow runs weekly

The workflow uses `scripts/fetch_kaggle_hockey_data.sh` and downloads data into `data/hockey/`.

## Tennis baseline notebook and drift check

- Kaggle notebook: `notebooks/sportsprd-baseline.ipynb`
- Training script (same logic): `scripts/train_sportsprd_baseline.py`
- CI drift check workflow: `.github/workflows/tennis-metrics-drift-check.yml`

The drift check validates that metrics recomputed from `artifacts/tennis/holdout_predictions.csv`
match `artifacts/tennis/metrics.json` and fails fast when they diverge.
