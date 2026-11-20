# Kaggle Action Plan — Kaggle-First Sourcing

Date amended: 2026-11-20
Supersedes: the 2026-11-19 Kaggle Multi-Sport Research Program plan
Status: active

## 0. Status 2026-11-20

- Source audit: football-data.co.uk conditional; Retrosheet, nflverse, NBA Stats
  and ESPN rugby cleared; handball blocked (no keyless bulk history).
- Exports: soccer 144,042 rows, baseball 61,628, NFL 7,411, basketball 33,400,
  rugby 5,505; season-based walk-forward splits, leakage test, manifest hashes.
- Kaggle: private `omnilution01/sportsprd-multisport-v2` created and versioned;
  per-sport GBM kernel complete.
- Result: soccer beats Elo by 0.0010 log loss, CI [−0.0020, −0.0001], slope
  1.004; basketball by 0.0051, CI [−0.0087, −0.0015], slope 1.074 — both
  promotion candidates. Baseball and NFL show no gain; rugby is materially
  worse than Elo (0.6446 vs 0.5588, slope 0.406). All three are rejected.
- Automation: `sportsprd-kaggle.timer` refreshes and re-versions weekly only
  when the manifest hash changes, with a six-day guard.
- Handball is unblocked: the HBL embed API (1966–present), the EHF competition
  APIs (Champions League, European League, European Cup, EHF EURO) and
  Flashscore domestic results all work without keys. Next step is a handball
  export on the same contract; expected size is 30,000+ German league matches
  plus a few thousand EHF matches.

## 1. What changed

The original plan assumed every new sport needed a production adapter before it
could reach Kaggle. That is not required for research. The revised approach
sources bulk historical data directly into a private Kaggle dataset, validates
it with the Research Pod, and trains there first. A production adapter is built
only for a sport that clears the promotion gate and is worth serving.

This removes the 9-week adapter dependency from the dataset path. The live app
keeps its six current files; new sports enter Kaggle as research data only.

## 2. Objective

Build a private, versioned, leakage-safe multi-sport dataset and a repeatable
Kaggle experiment loop. Nothing reaches production without the Run Pod gate.

Success for the compressed phase:

- Soccer, baseball, American football and basketball normalized and pushed to
  Kaggle as `sportsprd-multisport-v2` within two working days.
- Rugby and handball source audits completed; coverage tiers assigned.
- Every file has a manifest entry with source, licence, date range, row counts,
  split dates and a coverage tier.
- One Kaggle kernel per sport with GBM first, calibration and a paired
  bootstrap comparison against the app where an app model exists.
- Negative results recorded; no promotion without a confidence interval that
  excludes zero and human approval.

## 3. Source register for the first wave

| Sport | Primary source | Format | Licence / constraint | Tier target |
|---|---|---|---|---|
| Soccer | football-data.co.uk | CSV per league/season | Free; attribution; drop all odds columns | A/B |
| Baseball | Retrosheet game logs + Lahman | CSV | Retrosheet non-commercial notice; Lahman CC BY-SA 3.0 | A |
| American football | nflverse data releases | CSV/parquet | Free; attribution; check NFL data terms | A/B |
| Basketball | NBA Stats via `nba_api` | JSON/CSV | Non-commercial; rate limits; browser headers | A |
| Rugby | rugbyAPI, API-Sports Rugby | API/JSON | Free-tier key; attribution | B/C |
| Handball | HBL Sportradar embed API; EHF competition APIs; Flashscore fallback | JSON/HTML | Free, no key; research use with attribution | A/B |
| Australia | A-League via football-data; NBL/ABL official | CSV/API | Small samples; Tier C likely | C |

No raw provider dump is uploaded. Files contain normalized events, labels and
derived causal features only.

## 4. Dataset contract

Every sport file uses the same columns:

- `event_id`, `sport`, `league`, `date`, `season`
- `home_team_id`, `away_team_id`, `home_team`, `away_team`
- `home_score`, `away_score`, `neutral_site`
- `target_home_win` (1/0), `target_result` (`H`/`D`/`A`; blank when the sport
  has no draw)
- `split` (`train`/`val`/`test`), assigned chronologically, never at random
- Shared features: `elo_diff`, `elo_home`, `elo_away`, `form5_diff`,
  `form10_diff`, `win_rate_diff`, `rest_diff`, `matches_diff`, `month`

Sport-specific features are added only when the source supports them and the
leakage audit passes.

## 5. Research Pod checks before upload

1. Licence and provenance recorded; private dataset only.
2. Entity resolution scoped by sport, country and gender.
3. Walk-forward splits; no post-match features; no odds or prices.
4. Coverage tier assigned from the row count and date range.
5. Duplicate and missing-label checks.
6. Manifest hash and source URL for every file.
7. Negative results written to `docs/experiment-register.md`.

## 6. Compressed schedule

| Step | Work | Target |
|---|---|---|
| A | Amend plan, source audit, archive contract | 2026-11-20 |
| B | Soccer, baseball, NFL exports; schema and leakage checks | 2026-11-20/21 |
| C | Basketball export | 2026-11-21 |
| D | Rugby and handball source audit; API keys | 2026-11-22 |
| E | Push `sportsprd-multisport-v2` privately; run per-sport GBM kernel | 2026-11-22 |
| F | Calibration and app comparison; promotion packets | 2026-11-23 |
| G | Weekly automation and quota guard | 2026-11-27 |

The four consecutive weekly automation runs remain calendar-bound and cannot be
compressed.

## 7. Revised gates

| Gate | Criteria | Target |
|---|---|---|
| 0 | Plan amended, source registry, Research Pod seats | 2026-11-20 |
| 1 | Dataset contract and archive reproducible | 2026-11-21 |
| 2 | Soccer, baseball, NFL, basketball exported and validated | 2026-11-22 |
| 3 | Rugby/handball audited with coverage tiers | 2026-11-24 |
| 4 | Kaggle v2 pushed; per-sport kernels complete | 2026-11-25 |
| 5 | Calibration and app comparison recorded | 2026-11-26 |
| 6 | Weekly automation runs inside quota (four runs) | 2026-12-18 |
| 7 | Candidate passes log loss + CI + calibration + approval | On evidence |

## 8. Budget

- Kaggle GPU: under 6 hours for this phase of the ~30 weekly hours.
- Sessions under 6 hours; dataset target under 2 GB.
- GitHub Actions stays CI-only.
- ClodHost runs the export and control loop only; no heavy training.

## 8A. Promotion packet — soccer and basketball

Both sports clear the pre-registered gate on the Kaggle holdout:

| Sport | GBM log loss | Elo log loss | Paired-bootstrap 95% CI | Calibration slope |
|---|---:|---:|---|---:|
| Soccer | 0.6363 | 0.6373 | [−0.0020, −0.0001] | 1.004 |
| Basketball | 0.6170 | 0.6221 | [−0.0087, −0.0015] | 1.074 |

The soccer gain is small (0.0010) and sits at the edge of the interval, so it
needs a second holdout before any adapter work. Basketball has the stronger
effect (0.0051). Neither has a production adapter, board or served model; this
packet is evidence for approval, not a deployment. Baseball, the NFL and rugby
remain rejected on the same gate; rugby Elo alone is the stronger baseline.

Required before promotion: human approval, a production adapter, a live
calibration window, and the normal champion/challenger gate.

## 9. Rules

1. No odds, prices or post-match features.
2. Walk forward only.
3. Do not mix sports or esports titles in one model.
4. Private Kaggle datasets only.
5. Tier C is not equal coverage.
6. Publish negative results.
7. No promotion without a confidence interval and human approval.
