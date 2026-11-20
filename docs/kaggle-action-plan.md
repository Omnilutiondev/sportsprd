# Kaggle Action Plan — Kaggle-First Sourcing

Date amended: 2026-11-20
Supersedes: the 2026-11-19 Kaggle Multi-Sport Research Program plan
Status: active

## 0. Status 2026-11-20

- Source audit: football-data.co.uk conditional; Retrosheet, nflverse, NBA Stats,
  ESPN rugby, HBL and EHF cleared. Handball is no longer blocked.
- Exports: soccer 144,042 rows, baseball 61,628, NFL 7,411, basketball 33,400,
  rugby 5,505, handball 19,487; season-based walk-forward splits, leakage test,
  manifest hashes, app-parity advanced features, NFL rest/weather, baseball
  starter and soccer shot-form blocks.
- Kaggle: private `omnilution01/sportsprd-multisport-v3` now holds all twelve
  sports: the six research sports plus hockey, tennis, NCAA women's volleyball
  and the three esports titles. Volleyball and esports use date-based
  walk-forward splits because their history is short; the rest use season cuts.
  Calibrated CPU and CUDA MLP kernels are being rerun on v3. Rows: soccer
  144,042; baseball 61,628; NFL 7,411; basketball 33,400; rugby 5,505;
  handball 19,487; hockey 18,987; tennis 34,397; volleyball 11,419; CS2 15,078;
  Dota 2 8,282; LoL 3,994 (363,630 total).
- Result (CPU, calibrated): soccer 0.6331 vs 0.6362 Elo, 63.7% accuracy, slope
  0.997; NFL 0.6259 vs 0.6428, 65.0%, slope 1.142; basketball 0.6078 vs 0.6221,
  67.2%, slope 1.033; rugby 0.5459 vs 0.5588, 73.4%, slope 1.125; handball
  0.5594 vs 0.5769, 69.8%, slope 1.198. Baseball is neutral (0.6794 vs 0.6803).
  Five of six sports now beat Elo with a confidence interval excluding zero.
- GPU: `sportsprd-multisport-gpu-mlp` ran on CUDA (torch 2.11.0+cu130). The MLP
  is best for rugby (0.5333, 74.8%, slope 0.983), handball (0.5619, slope 1.044)
  and basketball (0.6053, slope 0.997); the NFL MLP clears log loss but its slope
  is 1.301, so the CPU logistic is preferred there.
- Review: the CPU kernel now emits a tagged post-event review per sport
  (`reports/kaggle_post_event_review.md`). League-specific calibration did not
  clear the 0.002 bar on the Kaggle holdout, so global calibration stays.
- Experiments: the soccer three-way head (EXP-30) is well calibrated
  (1.0126 vs 1.0763 base rate, draw AUC 0.551) but its binary transfer
  (0.6336) is not better than the dedicated binary model (0.6331), so it is
  rejected. The NFL availability block (EXP-31, nflverse weekly injury
  report, joined pre-kickoff) clears: 0.6204 vs 0.6294, CI
  [−0.0152, −0.0032], AUC 0.7185, 64.67% accuracy on 719 test rows. It is a
  candidate, pending another test season. NFL depth-chart continuity and
  referee tendency (EXP-34) add nothing beyond injuries and are rejected.
  NBA official reports (EXP-23) are now collected for 2018–2026 (1,561 game
  dates) but unweighted status counts do not add value on 2,380 test games
  (0.6076 vs 0.6080, CI includes zero); a minutes-weighted version is the
  next block. The twelve-sport v3 rerun adds hockey (0.6704 vs 0.6727),
  tennis (0.6254 vs 0.6364), volleyball (0.5308 vs 0.5689) and LoL (0.6266 vs
  0.6846) as sports that beat Elo; Dota 2 and CS2 are neutral. The lean layer
  (EXP-35) passes for rugby, handball and LoL; the anomaly block (EXP-36)
  passes for basketball, rugby, CS2 and LoL. Both hurt volleyball and Dota 2
  (anomalies only) and neither clears for the build's served sports, so served
  probabilities stay model-only. See `reports/lean_anomaly_v3.md`.
- Follow-ups (v4): tennis surface Elo and handedness improve the CPU model to
  0.6238 (from 0.6254) and become the best tennis model. The combined
  lean+anomaly layer passes for rugby (0.5374 vs 0.5411), LoL (0.6158 vs
  0.6189) and handball (0.5573 vs 0.5595). Minutes-weighted NBA availability
  is rejected (0.6080 vs 0.6080, 89.5% player matching). The longer esports
  holdout leaves CS2 as the only title that both beats Elo and calibrates in
  band (slope 0.828); Dota 2 (1.436) and LoL (0.561) are blocked. See
  `reports/recommendations_v4.md`.
- Automation: `sportsprd-kaggle.timer` refreshes and re-versions weekly only
  when the manifest hash changes, with a six-day guard.
- Handball is wired: HBL (14,096), 2. HBL (4,653) and EHF Champions League Men
  (738) on the same contract, 19,487 rows, Tier B. The HBL feed covers
  1966–present; older seasons use local start times. EHF European League,
  European Cup and EHF EURO use the same API and can be added later.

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
| Hockey | NHL public API; SHL/Liiga/DEL/AIHL feeds (app database) | JSON | Free; research use with attribution | B |
| Tennis | TheRundown results; Sackmann archive (app database) | CSV | Sackmann CC BY-NC-SA 4.0; research only | B |
| Volleyball | ESPN public scoreboard (app database) | JSON | Free, unofficial; attribution | C |
| Esports | OpenDota (Dota 2); PandaScore (CS2, LoL) (app database) | JSON | Free tier terms; attribution; no odds | B/C |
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

## 8A. Promotion packet — calibrated research candidates

With app-parity features, model selection and OOF calibration, five of six
sports clear the pre-registered gate on the Kaggle holdout:

| Sport | Best model | Test LL | Elo LL | Paired-bootstrap 95% CI | Accuracy | Slope |
|---|---|---:|---:|---|---:|---:|
| Soccer | CPU blend + Platt | 0.6331 | 0.6362 | [−0.0042, −0.0018] | 63.7% | 0.997 |
| NFL | CPU logistic + beta | 0.6259 | 0.6428 | [−0.0309, −0.0035] | 65.0% | 1.142 |
| Basketball | GPU MLP + Platt | 0.6053 | 0.6221 | [−0.0233, −0.0107] | 67.0% | 0.997 |
| Rugby | GPU MLP + Platt | 0.5333 | 0.5588 | [−0.0344, −0.0165] | 74.8% | 0.983 |
| Handball | CPU logistic + beta | 0.5594 | 0.5769 | [−0.0245, −0.0097] | 69.8% | 1.198 |
| Baseball | CPU blend + beta | 0.6794 | 0.6803 | [−0.0021, +0.0003] | 56.7% | 1.040 |

Baseball is neutral, not a candidate. The NFL test set has only 719 rows, so its
result is the least stable. No sport has a production adapter, board or served
model; this packet is evidence for approval, not a deployment. Required before
promotion: human approval, a production adapter, a live calibration window, and
the normal champion/challenger gate.

The build itself has already adopted the transferable parts: the logistic + GBM
blend is active for tennis and esports, and esports moved to OOF isotonic
calibration. Those changes cleared the build's own validation gate.

## 8B. Factor and reasoning expansion

The app already exposes per-sport factors and a reasoning checklist. The Kaggle
contract now carries the app's advanced team features and the first source
blocks; the remaining work is sport-specific enrichment.

1. **Schedule-derived (all sports, done):** margin, cold start, career and
   season match counts, games in the last 7 and 14 days, win streak, margin
   volatility and rest asymmetry. These are leakage-safe by construction.
2. **Sport-specific historical sources (partly done):** NFL rest, division,
   roof, surface, temperature and wind; baseball starting-pitcher rest and
   prior start win rate; soccer goals, shots on target, corners and cards form.
   Remaining: hockey goalie quality and 5v5 xG from MoneyPuck; tennis surface
   record, handedness, duration and H2H from Sackmann; esports map/side/draft/
   economy and lineup continuity from OpenDota; basketball pace and ratings
   from NBA box scores; handball venue, travel and cup congestion from HBL/EHF.
3. **Reasoning as explanation, not input:** the reasoning checklist stays a
   UI and audit layer. Only numeric, pre-match factor values enter the dataset.
   Confirmation-dependent items (starting goalie, lineups) are not historical
   and are excluded unless a dated source can be joined.

Each block is pre-registered as an experiment and must beat the shared-feature
GBM on the same walk-forward holdout with a paired-bootstrap interval excluding
zero. Factor blocks that fail are recorded and dropped. Basketball is included
in the same `sportsprd-multisport-v2` dataset and the same six-sport kernel as
the rest; it is not a separate track.

First Research Pod matrix:

| Sport | In the dataset now | Historically available next | Not historical |
|---|---|---|---|
| Hockey | Elo, form, rest, matches | b2b, road 3-in-4, look-ahead, MoneyPuck xG and goalie quality, NHL PP/PK and shot volume | Confirmed starting goalie, line combinations |
| Tennis | Not in v2; v1 has surface/Elo/form | Surface record, handedness, duration, H2H, defending points | Unforced errors, full court-speed history |
| Volleyball | Elo, form, rest, matches | Home/away splits, NCAA serve and transition rates where archived | Setter/libero availability, historical heights |
| Esports | Elo, form, rest, matches | OpenDota map/side/draft/economy, lineup continuity, LAN/online | Ping, scrim intent, confirmed rosters |
| Basketball | Elo, form, rest, matches | Pace, offensive/defensive ratings, back-to-backs, travel | Confirmed lineups, injuries |
| Handball | Elo, form, rest, matches | Venue/travel, European-cup congestion, attendance | Confirmed rosters |

The reasoning checklist's text and status labels are not model inputs. Only a
numeric value that was known before the match can enter a factor block.

## 8C. Archived pre-match context

Search tools and the Wayback Machine can recover dated pre-match context that
the bulk feeds do not carry: injuries, availability, travel, weather, referee
assignments and team news. The rule is that a page only becomes a feature if
its capture time is before the match and it was not written after the result.

**Sources**

- ESPN injury pages (`espn.com/{nba,nfl,mlb,nhl}/injuries`) are archived roughly
  twice a day. Wayback coverage checked: NBA 2023-24 596 captures, 2024-25 236,
  2021-22 461; MLB and NFL similar or better.
- ESPN has no handball, rugby or soccer injury page. Those sports use league
  previews and team-news pages found with Tavily/Firecrawl and dated through
  Wayback, and are lower priority until a repeatable page pattern is found.
- Weather is better sourced from the keyless Open-Meteo historical archive by
  venue coordinates than from archived pages.
- Search snippets are never features. They can only point at a URL; the dated
  snapshot is the evidence.

**Sourcing audit 2026-11-20** (`reports/wayback_github_sourcing_2026-11-20.md`):
the official NBA injury-report PDFs are still served for 2018–2025 and cover
the whole 2024-25 and 2025-26 holdouts, so the basketball experiment no longer
depends on Wayback. ESPN injury pages have 2,200–2,600 daily captures each for
NBA/NFL/MLB/NHL since 2016. ESPN's summary API exposes historical starting
lineups for soccer and rugby (T-60 information). nflverse publishes weekly
depth charts and referee assignments as release assets. Wayback replay is
intermittent; CDX and the availability API are stable.

**As-of rules**

1. A snapshot is usable only when `captured_at <= start_time - 60 minutes`.
2. Stale context expires after seven days; older snapshots are not carried
   forward.
3. Store the URL, capture time, digest and parsed values for every snapshot.
4. No post-match pages, recaps or result pages enter the feature store.
5. A factor block is tested only on games where both sides have coverage, and
   coverage is reported next to the result.

**Pilot**

`scripts/wayback_injuries.py` builds team injury burden from archived ESPN
pages, joins it as-of to the basketball events, and runs a base-versus-injury
GBM comparison on the 2024-25 test season. If the pilot clears the EXP-21
gate, the same pattern extends to NFL and MLB, then to league previews for
soccer, rugby and handball.

**Rate limits**

Wayback throttles after bursts. The collector uses one snapshot per day
(`collapse=timestamp:8`), a persistent cache and retry with backoff. A burst of
about fifty snapshot fetches caused `web.archive.org` to refuse connections from
this server for the rest of the session. Access returned on 2026-11-20: the CDX
list of 512 daily captures was already cached, and a throttled rerun (two
workers, half-second spacing) added twenty snapshots before the archive refused
connections again at 77 cached. The limit appears to be per-IP and resets
slowly, so the collector resumes from the cache rather than restarting. Public
Kaggle NBA injury datasets were checked as an alternative and rejected: they are
retrospective injury spells or season totals, not dated pre-match reports, and
none cover the 2024-25 holdout. Tavily/Firecrawl stay within the existing search
budget.

## 8D. Post-event review and accuracy program

Every holdout and every live settled event is reviewed against the same ledger.

**Event ledger:** event, sport, league/title, date, model version, probability,
predicted side, outcome, log loss, Brier, calibration bin, information state
(T-24h, T-2h, confirmed lineup), data-quality flags, error tags, feature hash.

**Error tags:** calibration, close-game variance, availability surprise, data
gap, data error, schedule context, format/rule, segment/small sample, model
mismatch.

**Cadence:** daily flags; weekly 20–50 event review per sport; monthly segment
calibration and feature ablation; post-season retrain and rule-change review.
No single-game model changes. Minimum 100–200 events per segment and a
bootstrap interval before acting.

**Per-sport review focus**

| Sport | Review focus | Data to capture | Lever |
|---|---|---|---|
| Hockey | Goalie scratch, B2B/3-in-4, special teams, OT/SO, travel | DailyFaceoff, MoneyPuck, NHL API | Goalie, rest, special teams |
| Tennis | Retirement, surface, fatigue, qualifier, hands | Sackmann, TheRundown | Surface Elo, fatigue |
| Volleyball | Setter/libero, neutral site, NCAA vs AVSL | NCAA, AVSL, CEV/FIVB | Roster availability |
| Esports | Patch, roster, map veto, side, LAN/online | OpenDota, PandaScore, Liquipedia | Lineup, map pool |
| Soccer | Draws, red cards, penalties, xG, congestion | football-data form, weather, injuries | Draw model, xG, rest |
| Baseball | Starter, bullpen, park, weather, doubleheaders | Retrosheet, park factors, Open-Meteo | Pitcher, park |
| NFL | Designations, rest, weather, dome, division | nflverse, ESPN injuries | Availability, rest |
| Basketball | Rest/B2B, travel, load management, pace | NBA box scores, ESPN injuries | Availability, pace |
| Rugby | Travel, rest, stage, weather, red cards | ESPN | Rest, competition strength |
| Handball | Rest, cup congestion, venue, draws | HBL/EHF | Rest, venue |

**Accuracy levers, ranked**

1. Time-stamped injuries and availability (largest measured gain).
2. Starting pitcher, goalie, setter, lineup continuity.
3. Rest, travel, congestion, weather, venue.
4. Glicko-2/TrueSkill/Bayesian shrinkage and per-league HFA/K.
5. Per-league/title models and segment calibration.
6. Ensembling and OOF calibration.
7. More seasons, leagues and competitions.
8. Player-level and tracking data (high effort).

**Program phases**

| Phase | Work | Gate |
|---|---|---|
| A | Review ledger and error tags; backfill holdout reviews | Every test event tagged |
| B | Availability/injury, weather, venue, starter data | As-of timestamps and coverage report |
| C | Feature blocks: schedule/travel, availability, ratings | Paired bootstrap and calibration gate |
| D | Model ladder: logistic, GBM, blend, Glicko/Bayesian | Validation selection, holdout CI |
| E | OOF and segment calibration; rolling-origin evaluation | Calibration slope 0.8–1.2 |
| F | Weekly review cadence and experiment register updates | Action items tracked |
| G | Promotion packets only after out-of-sample evidence | Human approval |

**Realistic targets:** soccer 64–66%, baseball 57–59%, NFL 66–68%, basketball
68–70%, rugby 74–76%, handball 71–73%, hockey 66–68%, tennis 66–68%, volleyball
76–78%, esports 66–68%. Accuracy is secondary to log loss, Brier and slope.

**First review findings (2026-11-20 holdout):**

- Soccer: 5,784 draws dominate the error profile; weakest leagues are Segunda
  Division (57.7%), League Two (59.5%) and Ligue 2 (60.2%); cold-start games
  fall to 59.2% versus 63.7% overall.
- Baseball: 2,067 coin-flip games and only one high-confidence miss; the model
  is close to its information ceiling without pitcher/bullpen data.
- NFL: 37 high-confidence misses and 162 rest-mismatch games; 2025 is the
  weakest season at 63.0%.
- Basketball: 205 high-confidence misses and 58 rest-mismatch games; 2024-25 is
  the weakest season at 66.4%.
- Rugby: 202 high-confidence misses; Premiership is weakest at 68.5%; rest
  mismatch drops accuracy to 70.4% from 73.4%.
- Handball: 2. HBL is weakest at 63.2%; 211 draws and 131 high-confidence misses.
- Segment calibration did not clear the 0.002 bar on Kaggle; rugby improved
  only 0.0005, so global calibration stays.

Next experiments are data-heavy: backfill hockey game-level shots and special
teams (the app table covers only 1,951 recent games; the NHL API has the full
history), backfill OpenDota and PandaScore history for the three esports
titles, add baseball starting-pitcher and bullpen quality from Retrosheet, and
add Understat xG for a soccer draw-specific block. Cold-start priors and a
two-stage draw model were tested and rejected (EXP-41, EXP-42). The Wayback
collector remains useful where no official feed exists but is off the critical
path.

**Do not:** chase accuracy with threshold tuning, use final lineups in an
earlier forecast, use odds or market-implied probabilities, promote on a small
segment, or add a feature without an out-of-sample interval.

## 8E. Lean influence and recurring pre-game anomalies

The build already computes a lean from factor and reasoning checks. Two layers
now let that information influence the final probability, and both are tested
on every sport in v3.

**Lean layer.** The lean is a transparent vote over standardized shared
factors (Elo, form, win rate, margin, rest, schedule load); coverage is the
share of factors available and agreement is the share of events where the lean
and the model point the same way. Two ways to apply it:

1. **Blend** — `p = (1-w)·p_model + w·p_lean`, with `w` chosen on validation.
2. **Agreement scale** — widen the model logit when the lean agrees and shrink
   it when it disagrees, with the strength chosen on validation.

The method with the lower validation log loss is selected, then evaluated on
the untouched test seasons with a paired bootstrap against the model alone.

**Anomaly block.** Recurring situational anomalies are encoded as flags: short
rest, long rest, congestion, cold start, neutral site, extreme streak, extreme
weather and high margin volatility. The block is added to the shared features
and compared with the same calibrated baseline.

**Gates.** EXP-35 (lean) and EXP-36 (anomalies) pass only if the test interval
excludes zero and calibration is not worse. Negative results stay recorded and
the layer is not adopted.

**Follow-ups (EXP-37 to EXP-40).** The minutes-weighted NBA block is rejected
(0.6080 vs 0.6080 with 89.5% player matching). Tennis adds court one-hots,
surface-specific Elo and handedness in v4 and improves locally to 0.6237 from
0.6254. The lean layer is applied on top of the anomaly model; LoL improves
locally to 0.6158 from 0.6189. Esports use a longer 40/15/45 holdout with a
slope diagnostic; early results show slopes from 0.56 to 1.44, which blocks any
promotion until calibration is stable.

## 9. Rules

1. No odds, prices or post-match features.
2. Walk forward only.
3. Do not mix sports or esports titles in one model.
4. Private Kaggle datasets only.
5. Tier C is not equal coverage.
6. Publish negative results.
7. No promotion without a confidence interval and human approval.
