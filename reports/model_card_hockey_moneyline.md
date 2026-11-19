# Model card — hockey moneyline

Version date: 2026-11-19T1456
Target: home win
Selected estimator: logistic
Training window: through 2026-11-19 (walk-forward evaluation from 2024-06-30)
Validation window: 2024-06-30 to 2025-12-31
Calibration: isotonic, fitted on validation only

## Candidate selection (validation log loss)
```json
{
  "gbm": {
    "validation_log_loss": 0.6784
  },
  "logistic": {
    "validation_log_loss": 0.67388
  }
}
```

## Held-out metrics
```json
{
  "train": {
    "n": 12531,
    "log_loss": 0.6677261066310913,
    "brier": 0.23759135971511094,
    "accuracy": 0.5926103263905514,
    "ece": 0.00872269887991916,
    "auc": 0.6166948176074813
  },
  "validation_uncalibrated": {
    "n": 4177,
    "log_loss": 0.6738832671322276,
    "brier": 0.24052825501088526,
    "accuracy": 0.5788843667704093,
    "ece": 0.017730800900477912,
    "auc": 0.5959526725150354
  },
  "validation_calibrated": {
    "n": 4177,
    "log_loss": 0.6688928615052693,
    "brier": 0.23830687201341655,
    "accuracy": 0.5812784294948528,
    "ece": 2.872875269339236e-05,
    "auc": 0.6011613613872994
  },
  "test_calibrated": {
    "n": 2258,
    "log_loss": 0.6694695581577972,
    "brier": 0.238438624040497,
    "accuracy": 0.5837023914969,
    "ece": 0.009302659557999611,
    "auc": 0.6155645762990503
  },
  "baselines": {
    "base_rate": {
      "n": 2258,
      "log_loss": 0.6894592941606268,
      "brier": 0.24815830450704818,
      "accuracy": 0.5429583702391497,
      "ece": 0.0019303058441634269,
      "auc": 0.5
    },
    "elo_favorite": {
      "n": 2258,
      "log_loss": 0.6738674266080813,
      "brier": 0.24058555512516855,
      "accuracy": 0.5642161204605846,
      "ece": 0.0428239987291065,
      "auc": 0.6159728018260683
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
