# sportsprd — Current State

Date: 2026-11-19  
Repo: `Omnilutiondev/sportsprd` (private)  
Public app: https://omnilutioncorp.clodhost.com/sportsprd/

> This replaces the 15 Nov launch checklist. The app is built and live; this
> document tracks current operations, known gaps and remaining projects.

## Live system

| Item | State |
|---|---|
| Frontend | Live at `/sportsprd/`; deployed by `scripts/deploy.sh` |
| API | FastAPI on `127.0.0.1:8090`, proxied by Apache |
| Services | `sportsprd.service`; cycle 30 min; retrain queue 6 h; UI check daily 06:10; weekly retrain; backups |
| Database | SQLite WAL at `/var/lib/sports-prediction/sports.sqlite` |
| Backups | daily + offsite timers |
| Models | Hockey, tennis, volleyball and Dota 2 / CS2 / LoL moneyline active |
| Track record | 82 settled; 61 matched / 21 missed; Brier 0.1729; log loss 0.5167 |
| Totals | Shadow only; no totals predictions are published |
| Kaggle | v1 dataset plus private `sportsprd-multisport-v2` (soccer 144,042; baseball 61,628; NFL 7,411; basketball 33,400; rugby 5,505; handball 19,487) with app-parity advanced features, NFL weather/rest, baseball starter and soccer shot-form blocks; calibrated CPU and CUDA kernels; Wayback injury pilot paused on archive rate limit; not a live dependency |
| Research Pod | Pre-registered experiments in `docs/experiment-register.md`; no deploy rights |
| Auth / email / SMS / Bet Builder | Out of scope |

## Current model state

- Hockey moneyline: active.
- Tennis moneyline: active; soft-voting logistic + GBM blend selected, test log loss 0.6238, accuracy 64.4%, ECE 0.014.
- Volleyball moneyline: active; logistic on base features, OOF beta calibration, test log loss 0.4967, accuracy 75.6%.
- Esports moneyline: Dota 2, CS2 and LoL models active and title-scoped; the Dota 2 model now uses the blend with OOF isotonic calibration (OOF test 0.6436, accuracy 65.3%). LoL has the smallest holdout.
- Esports data: 15,066 CS2 and 3,994 LoL finished matches ingested; predictions are generated per title.
- Totals models for all sports: `shadow`; not published.
- Champion/challenger retraining and the 12-hour per-sport/market cooldown are live.
- Model monitor, calibration shadow, live calibration shadow and data-quality checks are live.

## Current data state

| Sport | Completed events | Notes |
|---|---:|---:|---|
| Hockey | 18,957 | NHL + SHL/Liiga/DEL + AIHL; NHL period/first-goal/shot stats backfilled |
| Tennis | 34,378 | Sackmann archive; recent fixtures/results from TheRundown; AU regions enabled |
| Volleyball | 11,376 | NCAA women's + AVSL men/women; 4,220 NCAA finals have per-set point linescores |
| Esports | 27,428 | Dota 2 8,320; CS2 15,109; LoL 3,999; all three models active; PandaScore + OpenDota + Liquipedia |

## Current product state

- Boards: Hockey, Tennis, Volleyball and Esports (title shown on each card: Dota 2, CS2, League of Legends).
- Completed events: day filters **All / 1D / 2D / 3D**, sport filter and Matched/Missed filter; paginated with Load more.
- Track record and reliability chart: all sports, with an esports title filter (Dota 2, CS2, LoL) so titles are not reported as one aggregate.
- Backtest: rebuilt from current data; panels for hockey, tennis, volleyball, Dota 2, CS2 and LoL.
- Details, Factors and Reasoning remain exclusive per card.
- Public copy uses neutral estimates language; no odds, prices, EV or pick language.
- Australia: AVSL 2026 season plus the 21 November men's and women's finals are ingested and published; AIHL 2026 results are ingested; tennis odds regions include `au`; no Australian Dota 2 competition is exposed by the current sources.
- The two AVSL finals carry an **experimental estimate** label because the active volleyball model is trained on NCAA women's data; no AVSL-specific calibration exists yet.

## Current data-integrity state

- Every settled row was rechecked against the event score and source.
- Esports score orientation and best-of-three completion were repaired.
- Tennis Sackmann scores are stored home-first; retirement/partial scores do not create false set actuals.
- Stale published predictions: a 12-hour reconciliation pass moves them to `unresolved`; late final results can still settle them.
- The cycle now re-checks stale fixtures by source id: PandaScore's single-match route for Dota 2 and TheRundown's prior-day events for tennis.
- Rescheduled fixtures get their start time corrected; predictions return to `published` when the new start is still in the future.
- Settle clocks with no prediction waiting are closed automatically.
- Factors and reasoning were audited across every published event: tournament-venue matching, stale-match and league-scope guards, and public copy that avoids betting jargon.
- Current unresolved rows are visible in data quality and ops facts.
- Repeated upcoming fixtures are merged in the 30-minute cycle: one canonical event keeps the published prediction, the others are marked `merged_into` and their predictions become `skipped` (`merged_event`). The same pass closes orphan clocks.
- Data quality now fails on repeated published cards and flags repeat fixtures and TBD placeholder events; the UI exposes these checks under Data quality.
- Lean strength is now computed over available checks with attention weights and Bayesian shrinkage; coverage is reported separately in the card tooltip and model-derived detail. Totals models cannot leave shadow unless test AUC ≥ .58, Brier ≤ .235 and calibration slope is 0.8–1.2.
- The cycle and CI run the merge, tennis set-count fallback and status-count regressions on every build; the scheduled UI check runs at 320/768/1440 and fails on overflow, missing pagination, empty-tab copy or tap targets below 40 px.
- The Run Pod now runs as a `runpod` step in every 30-minute cycle: it persists change-only `data_quality_checks` rows, writes a `runpod` board fact with alerts, retries Liiga/SHL/DEL and Dota results for unresolved events, abandons unresolved predictions after 7 days, watches TBD teams, tennis set detail and provider health, guards board/status alignment and schema version, and removes old merged duplicates that have no settled prediction.
- Model-monitor triggers are queued in `retraining_runs` and drained every 6 hours by `sportsprd-retrain-queue.timer` (up to 4 per run), so triggers cannot accumulate between weekly retrains.
- Deploy records the live commit in the `deploy` board fact; Run Pod `deploy_drift` warns when the repository HEAD differs. `scripts/rollback_app.sh` backs up, reverts and redeploys, and `scripts/restore.sh` now quiesces the retrain-queue and UI-check timers.
- Trainer commands come from the Sport Profile; calibration-drift and score-detail checks follow active models. A new team sport needs a profile and an adapter, not a Run Pod edit. Capacity checks now cover cycle duration, pending-job lag and database/disk space.
- A daily 06:10 `sportsprd-ui-check.timer` runs the public Playwright check and records `ui_check` for the Run Pod; CI keeps its own daily run.
- Research queries are region-aware: Liiga/SHL/DEL for European hockey, AIHL for Australian hockey, AVSL for Australian volleyball and CEV for European volleyball, ahead of the broad search.

## Remaining projects

### Worth doing next

1. **Esports props (Phase 2)** — Dota 2 map/kill/objective markets. Separate project; needs per-map OpenDota detail, labels, sample and calibration gates.
2. **Totals promotion (decided: stay shadow)** — hockey passes AUC 0.584 but fails Brier 0.244 > 0.235; tennis 0.528, volleyball 0.540 and Dota 2 0.512 all fail AUC. The board copy stays as win estimates. Revisit only with a new feature, not a recalibration.
3. **Result-source coverage** — the Run Pod retries Liiga/SHL/DEL and Dota results every 6 hours and abandons unresolved rows after 7 days. TheRundown period arrays now populate tennis set detail, so the tennis set-detail gap is closed.

### Optional / deferred

- Tennis total games and tiebreak markets: held back because recent score strings are partial; needs a reliable score feed.
- Kaggle training: optional external-data retraining; scripts/workflow exist, app does not depend on it.
- Live Tennis Basic: optional paid feed for point-level tape and better tennis scores.
- Other esports titles: CS2 and LoL are live; Valorant is a separate adapter and model.
- Advanced reasoning gaps: goalie splits, volleyball roster detail, tennis unforced errors, esports ping/scrim signals remain source-limited and are marked unavailable.
- Basketball: sport profile exists only; no adapter, model or board.
- Docs: `docs/build-plan.md` and `docs/run-now.md` are historical; this file is the current status.

## Acceptance checks

- `.venv/bin/python -m pytest -q` passes.
- `.venv/bin/ruff check app scripts tests` passes.
- `scripts/verify_ui.py` passes against the public URL.
- `scripts/deploy.sh` restarts the service and waits for `/healthz`.
