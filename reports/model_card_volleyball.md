# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2025-12-04)
Validation window: 2025-12-04 to 2026-09-26
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.53258,
  "base_val_log_loss": 0.67922,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 5375,
    "log_loss": 0.5280150797622265,
    "brier": 0.17679130317057237,
    "accuracy": 0.7315348837209302,
    "ece": 0.013370929853229564,
    "auc": 0.8051474552378892
  },
  "validation_calibrated": {
    "n": 2252,
    "log_loss": 0.5325796889588376,
    "brier": 0.18139041501156425,
    "accuracy": 0.7135879218472468,
    "ece": 0.00074600355239793,
    "auc": 0.7905811363018451
  },
  "test_calibrated": {
    "n": 2444,
    "log_loss": 0.5092714707080321,
    "brier": 0.16767045330920377,
    "accuracy": 0.7463175122749591,
    "ece": 0.026911378932605368,
    "auc": 0.8287842544286621
  },
  "baselines": {
    "base_rate": {
      "n": 2444,
      "log_loss": 0.688188039540996,
      "brier": 0.24751879973693042,
      "accuracy": 0.5536006546644845,
      "ece": 0.019794694172724836,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
