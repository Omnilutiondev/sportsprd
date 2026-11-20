# Model card — Dota 2 moneyline

Selected estimator: logistic
Training window: through 2026-11-14 (walk-forward evaluation from 2026-07-24)
Validation window: 2026-07-24 to 2026-09-13
Served calibration: legacy (isotonic)
Model structure: base features; time decay False (half-life 120 days)
Features: causal Elo, form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.58722,
  "base_val_log_loss": 0.69093,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 1878,
    "log_loss": 0.6091590214310564,
    "brier": 0.20935376232300304,
    "accuracy": 0.6815761448349308,
    "ece": 0.04310502141917187,
    "auc": 0.7365367676437471
  },
  "validation_calibrated": {
    "n": 744,
    "log_loss": 0.5872240508399296,
    "brier": 0.20256633638741153,
    "accuracy": 0.6895161290322581,
    "ece": 0.0007795698924732026,
    "auc": 0.7399728918296559
  },
  "test_calibrated": {
    "n": 310,
    "log_loss": 0.6353585138268544,
    "brier": 0.22199377911169757,
    "accuracy": 0.6419354838709678,
    "ece": 0.06179021568969465,
    "auc": 0.6886560846560846
  },
  "test_oof_calibrated": null,
  "calibration": {
    "mode": "legacy",
    "method": "isotonic"
  },
  "model_structure": {
    "features": "base",
    "time_decay": false,
    "half_life_days": 120
  },
  "baselines": {
    "base_rate": {
      "n": 310,
      "log_loss": 0.6898495318739325,
      "brier": 0.24835160167518427,
      "accuracy": 0.5645161290322581,
      "ece": 0.05013913222714628,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
