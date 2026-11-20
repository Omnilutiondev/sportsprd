# NFL availability experiment (EXP-30)

Paired bootstrap 95% CI of injury minus base log loss: [-0.0152, -0.0032] — **clears**.

| Variant | Model | Val LL | Test LL | Brier | Accuracy | AUC |
|---|---|---:|---:|---:|---:|---:|
| Base | logistic | 0.6459 | 0.6294 | 0.2201 | 0.645 | 0.704 |
| Injury | logistic | 0.648 | 0.6204 | 0.2158 | 0.647 | 0.7185 |

Rows: train 6407, val 285, test 719.

Injury-report coverage (share of games with a team-week report): train 0.5861, val 0.9719, test 1.0.

The final weekly report is published before kickoff, so the block is causal. Games without a report are filled as zero burden, which understates injury load in the train seasons.