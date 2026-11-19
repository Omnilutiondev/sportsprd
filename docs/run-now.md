# sportsprd — Run Now

Date: 2026-11-19

The app is live. There is no pending GitHub or Kaggle authorization step.

## Normal operation

```text
# deploy frontend + restart API
bash scripts/deploy.sh

# run the full cycle manually
.venv/bin/python scripts/run_cycle.py

# public UI smoke check (writes the ui_check fact for Run Pod)
.venv/bin/python scripts/verify_ui.py --record

# drain the retraining queue now
.venv/bin/python scripts/run_retrain_queue.py

# roll the app back to a previous commit (backs up, reverts, redeploys)
bash scripts/rollback_app.sh <commit>
```

## Run Pod cadence

The Run Pod runs inside every 30-minute cycle as the `runpod` step and writes
the `runpod` board fact plus change-only rows in `data_quality_checks`:

- persists data-quality checks and surfaces alerts in the operations panel
- re-fetches Liiga/SHL/DEL and Dota results for unresolved events every 6h
- abandons unresolved predictions after 7 days and closes their settle clocks
- watches TBD teams, tennis finals without set detail, and provider failures
- queues model-monitor retraining triggers; `sportsprd-retrain-queue.timer`
  drains them every 6h so triggers cannot stack up between weekly retrains
- removes old merged duplicate events that have no settled prediction
- checks schema version, cycle freshness, board guard and live-calibration state
- checks cycle duration, pending-job lag, database/disk capacity, and
  provider/SubQ quota usage
- reads trainer commands and active-model checks from the sport profile, so a
  new team sport needs a profile and adapter rather than a Run Pod edit

## Current live state

| Item | State |
|---|---|
| Public app | https://omnilutioncorp.clodhost.com/sportsprd/ |
| API | FastAPI on 127.0.0.1:8090 |
| Database | `/var/lib/sports-prediction/sports.sqlite` |
| Cycle | `sportsprd-cycle.timer` every 30 minutes |
| Models | four moneyline models active |
| Totals | shadow only; not published |
| Completed events | 82 settled; 61 matched / 21 missed |
| Backtest | rebuilt for all four sports |
| Australia | AVSL 2026 + 21 Nov finals; AIHL 2026; tennis `au` regions enabled |

## Security

- Credentials live only in `/etc/sports-prediction/env` (640 root:www-data).
- Never print, paste, commit or put keys in frontend code.
- PandaScore, TheRundown and other provider keys are server-side only.

## If results are missing

1. Check `data-quality` for `unresolved_results`.
2. The cycle already re-checks stale fixtures: PandaScore single matches and
   TheRundown prior days are fetched by id/date, so list-page caps do not leave
   results stranded.
3. Published predictions older than 12 hours move to `unresolved`.
4. If a late result arrives, the next settlement pass can still settle them.
5. Rescheduled fixtures have their start time corrected and their predictions
   returned to `published` when the new start is in the future.
6. Orphaned settle clocks (no prediction waiting) close automatically.
7. Check ops facts for `unresolved_predictions` and recent run steps.
8. Re-run the cycle after fixing the source.

## Remaining work

See `docs/current-build-plan.md`. The next product decision is whether to
promote totals or keep the win-estimate copy, and whether to start the separate
Dota 2 props project.
