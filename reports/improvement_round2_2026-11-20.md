# Improvement round two — creative attempts and what failed

Date: 2026-11-20
Baseline: v4 champions (`docs/kaggle-champions.md`)
All comparisons use the same walk-forward split; validation is the selection
criterion. Everything below was reverted from the export and kernel after it
failed, so v4 remains the served research baseline.

## 1. Margin-weighted Elo (EXP-43) — rejected

Only soccer weighted the Elo update by margin. Applying `(diff+1)^0.7` (capped
at 4) to the other sports:

| Sport | v4 validation | Margin Elo | v4 test | Margin test |
|---|---:|---:|---:|---:|
| Hockey | **0.6678** | 0.6717 | **0.6704** | 0.6707 |
| Basketball | **0.6295** | 0.6316 | 0.6078 | **0.6064** |

Validation prefers the binary update in both. Blowout weighting amplifies
noise more than it improves strength estimates.

## 2. League base rates and head-to-head (EXP-44) — rejected

Prior league home/draw rates (99.7% coverage) and H2H record (87.1%) on soccer:
validation 0.6361 both, test 0.6332 vs 0.6331. The Elo and form block already
carries this information.

## 3. Prior-season hockey quality (EXP-45) — rejected

`hockey_team_seasons` already holds 2018–2025 MoneyPuck xG%, Corsi%, GSAE and
save% for every NHL team. Prior-season values were joined at 48% coverage
(NHL-only). Mixed-league validation 0.6678 → 0.6712; NHL-only 0.6659 → 0.6673.
Prior-season quality is already reflected in Elo.

## 4. Baseball pitcher and team quality (EXP-46) — marginal

Lahman prior-season starter ERA/WHIP and team ERA, with the Retrosheet→Lahman
ID map from `People.csv` (76.8% starter coverage). Validation 0.6787 → 0.6781;
test 0.6795 → 0.6791; paired-bootstrap CI [−0.0012, +0.0006]. Directionally
positive, not significant. A bullpen-specific model is the next attempt.

## 5. CPU + GPU ensemble (EXP-47) — rejected

Per-event predictions from both kernels, blend weight tuned on validation. The
blend beats the CPU model for basketball, rugby and LoL, but never beats the
GPU alone:

| Sport | CPU | GPU | Blend |
|---|---:|---:|---:|
| Basketball | 0.6078 | **0.6053** | 0.6058 |
| Rugby | 0.5459 | **0.5333** | 0.5351 |
| LoL | 0.6494 | **0.6227** | 0.6352 |
| Hockey | **0.6704** | 0.6727 | 0.6710 |

The two families are highly correlated; there is no ensemble gain.

## 6. Tuned logistic/GBM weight (EXP-48) — rejected

The fixed 50/50 blend was replaced by a validation-tuned weight. Tennis 0.6237
vs 0.6238; rugby test 0.5439 vs 0.5459 but its calibrated validation regressed
from 0.5459 to 0.5517. Not adopted.

## What we learned

- The current feature set is near its information ceiling for the sports where
  the model is strong. Adding more schedule/quality variants mostly adds noise.
- The remaining headroom is where the dataset lacks the *kind* of information
  that decides games: soccer xG, hockey game-level goalie/special teams, and a
  longer esports history.
- Model-family ensembles do not help because CPU and GPU learn the same
  structure from the same features.

## Next (data acquisition, not feature tweaks)

1. Understat xG for the top-five soccer leagues, tested as a draw-specific
   block.
2. NHL game-level shots, special teams and starting goalie (the app ingests
   boxscores; the table covers 1,951 of 13,216 games).
3. A longer Dota 2 history. OpenDota's pro-match feed is game-level, so series
   aggregation is required before it can join the current target.
4. A bullpen-specific baseball block on top of the marginal starter result.
