# Improvement exploration — cold start and soccer draws

Date: 2026-11-20
Baseline: v4 champions (`docs/kaggle-champions.md`)
Both experiments were pre-registered on validation before looking at the test.

## Cold start (EXP-41) — rejected

Cold events are those with a side that has fewer than five prior matches:
tennis 1,393 test events, Dota 2 436, CS2 1,165, volleyball 596.

Two changes were tested together: career-count features (`home_matches`,
`away_matches`, `cold_min`, `cold_uncertainty`) and a league-prior Elo for
teams with no history. A third change, shrinking cold probabilities toward
0.5, was tuned on validation.

| Sport | v4 validation | Cold features | Cold features + prior |
|---|---:|---:|---:|
| Tennis | **0.6215** | 0.6228 | 0.6226 |
| Dota 2 | **0.6755** | 0.6756 | 0.6759 |
| CS2 | **0.6413** | 0.6418 | 0.6431 |

Validation prefers v4 in every sport. The shrinkage factor chose 1.0 (no
adjustment) everywhere, which means cold probabilities are already calibrated.
Test moved in mixed directions (CS2 improved, tennis and Dota 2 slipped), but
validation is the selection criterion, so the block is not adopted. v4 stays
the champion; the cold-prior flag is disabled.

## Two-stage soccer draw model (EXP-42) — rejected

A dedicated draw classifier (GBM) combined with the calibrated home-win model:

- P(draw) = d
- P(home) = (1-d)·p
- P(away) = (1-d)·(1-p)

The draw classifier is well calibrated: log loss 0.5715, AUC 0.549, predicted
draw rate 0.260 vs actual 0.262. But the combination is worse than the existing
heads:

| Variant | Three-way LL | Binary home-win LL |
|---|---:|---:|
| Softmax three-way (EXP-30) | 1.0126 | 0.6336 |
| Two-stage draw | 1.0475 | 0.6587 |
| Dedicated binary | — | **0.6331** |

Draws are predictable in rate but not in direction, and multiplying the draw
probability into the home/away split destroys the binary calibration. The
binary model stays.

## What this tells us

- Cold start is not a feature problem; the model's cold probabilities are
  already calibrated. Improving cold accuracy needs better priors (rankings,
  league strength), not shrinkage.
- Soccer draws need information the current features do not carry (xG,
  low-scoring profiles, congestion), not a different decomposition.
- The remaining high-value areas are data-heavy: hockey goalie and special
  teams, baseball pitcher and bullpen, and a longer esports history.

## Next candidates

1. Backfill hockey game-level shots and special teams (the app table covers
   only 1,951 recent games; the NHL API has the full history).
2. Backfill OpenDota and PandaScore history for the three esports titles.
3. Baseball starting-pitcher quality and bullpen strength from Retrosheet.
4. Soccer xG from Understat for the top-five leagues, tested as a draw-specific
   block only.
