# NFL depth-chart and referee experiment (EXP-34)

Kaggle kernel `omnilution01/sportsprd-nfl-depth-referee`. Walk-forward split;
test seasons 2024-2026, 719 rows. Depth-chart continuity is built from the
weekly release (2002-2024) and the dated snapshot release (2025+), joined to
the same week or the last snapshot before the game. Referee tendency is the
expanding prior-game home-win and total-points rate for the assigned referee.

| Variant | Model | Val LL | Test LL | Brier | Accuracy | AUC |
|---|---|---:|---:|---:|---:|---:|
| Base | logistic | 0.6459 | 0.6294 | 0.2201 | 64.5% | 0.704 |
| Injury (EXP-31) | logistic | 0.6480 | 0.6204 | 0.2158 | 64.7% | 0.719 |
| Injury + depth | blend | 0.6465 | 0.6202 | 0.2161 | 64.5% | 0.712 |
| Injury + depth + referee | blend | 0.6456 | 0.6226 | 0.2167 | 65.9% | 0.713 |

Paired bootstrap, 95% CI of the log-loss difference:

- Depth minus injury: **[-0.0082, +0.0082]** — no gain.
- Depth + referee minus injury: **[-0.0062, +0.0111]** — no gain.
- Depth + referee minus base: **[-0.0169, +0.0038]** — the gain is the injury block, not these features.

Coverage: depth 79.3% train / 96.8% test; referee 33.3% train (officials start
in 2015) / 81.2% test; injury 58.6% train / 100% test.

Verdict: **rejected**. Depth continuity and referee tendency do not clear the
pre-registered interval on the 719-row holdout. Accuracy moves in the right
direction for the full block (65.9%) but log loss and AUC do not, and the
interval includes zero. The injury block from EXP-31 remains the NFL
candidate. Revisit only with a larger holdout or a stronger referee feature
(penalties per game from play-by-play).
