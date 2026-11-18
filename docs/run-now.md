# sportsprd — Run Now

Date: 2026-11-18

The app is live. There is no pending GitHub or Kaggle authorization step.

## Normal operation

```text
# deploy frontend + restart API
bash scripts/deploy.sh

# run the full cycle manually
.venv/bin/python scripts/run_cycle.py

# public UI smoke check
.venv/bin/python scripts/verify_ui.py
```

## Current live state

| Item | State |
|---|---|
| Public app | https://omnilutioncorp.clodhost.com/sportsprd/ |
| API | FastAPI on 127.0.0.1:8090 |
| Database | `/var/lib/sports-prediction/sports.sqlite` |
| Cycle | `sportsprd-cycle.timer` every 30 minutes |
| Models | four moneyline models active |
| Totals | shadow only; not published |
| Completed events | 56 settled; 41 matched / 15 missed |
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
