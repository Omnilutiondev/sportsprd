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
