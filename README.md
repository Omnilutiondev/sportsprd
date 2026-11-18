# sportsprd

Calibrated statistical estimates for hockey, tennis, NCAA women's volleyball and esports (Dota 2), published before the result and scored after it. No odds, no picks, no recommendations.

Live at https://omnilutioncorp.clodhost.com/sportsprd/

## What runs where

- Apache serves the static frontend from `/var/www/omnilutioncorp.clodhost.com/public/sportsprd/` and proxies `/sportsprd/api/` and `/sportsprd/healthz` to uvicorn on `127.0.0.1:8090`.
- `sportsprd.service` runs the FastAPI app as `www-data` (1 worker, 700 MB cap).
- `sportsprd-cycle.timer` runs ingest → settle → predict → evidence every 30 minutes.
- `sportsprd-backup.timer` runs a daily archive at 03:20 UTC into `/var/backups/sportsprd/` (7 kept): database, model artifacts and reports, integrity-checked before writing. The service env is deliberately not copied. The archive lives on the same disk as the database — use `scripts/offsite_backup.sh` after configuring a destination, or copy it with `scp`/`rclone`; the off-server copy is not automatic until a destination is configured.
- `sportsprd-retrain.timer` retrains weekly (Monday 04:30 UTC), rebuilds the backtest, and runs a cycle. A retrain that passes the gate but does not beat the active model by 0.002 validation log loss is registered as `challenger` and does not publish.
- SQLite lives at `/var/lib/sports-prediction/sports.sqlite` (WAL).

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
PLAYWRIGHT_BROWSERS_PATH=/opt/sports-prediction/.playwright \
  .venv/bin/playwright install chromium
cp .env.example .env   # fill keys, chmod 600
.venv/bin/python -m pytest -q
```

Runtime dependencies are pinned in `requirements.txt`; test, lint and UI tools are in `requirements-dev.txt`. Apache, SQLite and the systemd units live in `deploy/`.

## API

| Endpoint | Purpose |
|---|---|
| `/healthz` | DB, active models, data freshness, disk |
| `/api/v1/status` | last ingest, open and settled counts |
| `/api/v1/events` | fixtures (`sport`, `status`, `limit`) |
| `/api/v1/predictions` | published estimates with teams and settlement |
| `/api/v1/predictions/{id}/brief` | full context bundle: model, features, evidence, calibration, backtest |
| `/api/v1/events/{id}/insights` | head-to-head, recent form with scores, derived threshold probabilities |
| `/api/v1/events/{id}/reasoning` | sport-specific pre-match checklist, computed vs unavailable items, source notes |
| `/api/v1/events/{id}/factors` | directional market, travel, motivation and regression signals |
| `POST /api/v1/events/{id}/research` | fetch and cache source notes for one event on demand |
| `/api/v1/models` | active model versions, metrics, artifact hashes |
| `/api/v1/calibration` | reliability bins |
| `/api/v1/track-record` | settled accuracy, Brier, log loss, ECE |
| `/api/v1/backtest` | out-of-time metrics and reliability bins for every sport and market |
| `/api/v1/data-quality` | freshness, scores, artifact hashes, drift checks |
| `/api/v1/coverage` | events and completed games per sport |
| `/api/v1/evidence` | allowlisted headlines linked to fixtures |

## Operations

Source vetting, run cadence and the Build/Run Pod operating rules are in [`docs/operating-procedure.md`](docs/operating-procedure.md). Frontend tokens, components and copy rules are in [`docs/design-system.md`](docs/design-system.md).

```bash
# deploy frontend and restart the API
bash scripts/deploy.sh

# one manual cycle
sudo -u www-data env $(cat /etc/sports-prediction/env | xargs) \
  .venv/bin/python scripts/run_cycle.py

# retrain hockey models (gate: validation log loss must beat base rate by 0.005)
.venv/bin/python scripts/train_hockey.py

# rebuild the out-of-time backtest ledger for all four sports
.venv/bin/python scripts/backtest.py
# or one sport only
.venv/bin/python scripts/backtest.py --sport volleyball

# shadow-only calibration comparison: legacy vs out-of-fold isotonic/Platt/beta
.venv/bin/python scripts/calibration_shadow.py

# shadow-only comparison of advanced features, time decay and ensembles
.venv/bin/python scripts/model_structure_shadow.py

# expanding-window stability check for the esports and tennis challengers
.venv/bin/python scripts/rolling_origin_shadow.py

# Glicko-2, adaptive calibration, segmented calibration and hockey advanced shadows
.venv/bin/python scripts/glicko_shadow.py
.venv/bin/python scripts/glicko_rolling_shadow.py
.venv/bin/python scripts/adaptive_calibration_shadow.py
.venv/bin/python scripts/segmented_calibration_shadow.py
.venv/bin/python scripts/hockey_advanced_shadow.py
.venv/bin/python scripts/europe_hockey_shadow.py

# data coverage, missing fields, label checks and advanced-fact freshness
.venv/bin/python scripts/data_gap_report.py

# roll back to the previous active model version and regenerate predictions
sudo -u www-data env $(cat /etc/sports-prediction/env | xargs) \
  .venv/bin/python scripts/rollback_model.py --sport hockey --market moneyline

# roll forward to a specific version
... scripts/rollback_model.py --version hockey-moneyline-2026-11-15T1717

# backup now (DB + model artifacts + reports, integrity-checked; env excluded)
sudo -u www-data env $(cat /etc/sports-prediction/env | xargs) bash scripts/backup.sh

# restore from an archive (stops services, verifies integrity, restarts)
sudo bash scripts/restore.sh /var/backups/sportsprd/sportsprd-YYYYMMDDTHHMMSSZ.tar.gz

# UI verification (headless Chromium against the public URL)
.venv/bin/python scripts/verify_ui.py
```

## Publish gates

- A model is published only if its calibrated validation log loss beats the base rate by at least 0.005. Otherwise it is registered as `shadow` and no estimates are published.
- Hockey moneyline: active (validation 0.6699 vs 0.6886 base; held-out 0.6765 vs 0.6915).
- Hockey totals: shadow (validation edge 0.0017 — below the gate).
- Tennis moneyline: active (validation 0.6193 vs 0.6921 base; held-out 0.6222, accuracy 65.0%, AUC 0.710). Cold-start players are forced to abstain.
- Volleyball moneyline: active (held-out 0.5093 vs 0.6882 base, accuracy 74.6%, AUC 0.829). Cold-start teams are forced to abstain.
- Esports moneyline: active (held-out 0.6487 vs 0.6923 base, accuracy 61.2%, AUC 0.680). Cold-start teams are forced to abstain.
- Totals models for every sport stay `shadow` until explicitly promoted.

The backtest ledger is rebuilt from a model trained only through each sport's split boundary. The deployed artifact is then refit on all available data, so the ledger stays out-of-time while the live model uses the full history.

## Data

- Hockey: NHL public API (schedules, scores, venues, rosters), plus full SHL, Liiga and DEL seasons from league public APIs (Liiga includes expected goals). MoneyPuck supplies NHL xG, Corsi and goalie GSAE; DailyFaceoff supplies projected lines and starters.
- Tennis: Sackmann archive, CC BY-NC-SA 4.0, plus live fixtures from TheRundown, Live Tennis API tournament geography/recent results, and Tennis Abstract court-speed ratings. Tournament names are mapped to US, Europe, Australia or global regions for the board location filter.
- Filters: every board has Competition and Location selects; the API exposes the same filters on events, predictions and settled results.
- Volleyball: ESPN scoreboard plus NCAA team and individual statistics (setters, liberos, heights, aces, blocks, kills).
- Esports: PandaScore and Liquipedia fixtures, OpenDota match details (drafts, objectives, economy, side and patch splits).
- SubQ (optional publish gate): `POST /v1/systemone` with a noul question, thresholds 0.90 publish / 0.45 abstain, max 5 reviews per cycle, cached per prediction, falls back to publish on any error. Live mode is `flag` (advisory) while checklist coverage is being filled; set `SUBQ_MODE=enforce` to withhold predictions whose verdict is abstain. The enforcement path and settle-clock cleanup are already implemented.
- Odds: ingested from The Odds API for internal validation only (raw → normalized → validated/quarantine). No prices reach the API or UI, and odds are never model inputs.
- Diagnostics: each moneyline estimate stores an independent baseline (Skellam for hockey, Elo for the other sports), disagreement, conformal interval, flag level, confidence components, and lean contributions in `prediction_diagnostics`. These are internal only; market probabilities never enter features or public output.
- Market consensus: de-vigged closing snapshots can be captured for hockey and tennis with `MARKET_CONSENSUS_MODE=internal`. They are internal diagnostics only and are never model inputs or public output.
- Context signals: vetted evidence snippets can be parsed by SubQ Snap into typed availability, morale, coaching, and travel signals with `CONTEXT_SIGNALS_MODE=internal`. Raw text is never logged or published.
- Evidence: source-restricted searches run first (NHL, MoneyPuck, PuckPedia, TheRundown, Sackmann, Tennis Abstract, Volleybox, NCAA, PandaScore, OpenDota, Liquipedia), then one broad Tavily search with Firecrawl fallback. Polymarket is internal-only; its prices and implied odds never reach the API or UI. The full registry is in [`docs/source-catalog.md`](docs/source-catalog.md).

## Guardrails

- Non-commercial use. 18+ gate and jurisdiction notice on first visit.
- Statistical-estimates disclaimer on every page.
- No secrets in the repo, logs, or frontend; `.env` and `/etc/sports-prediction/env` are 600/640.
- Single uvicorn worker and a 700 MB memory cap on a 4 GB server.
