# Model card — hockey totals

Version date: 2026-11-16T0441
Target: total goals >= 6
Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2024-06-30)
Validation window: 2024-06-30 to 2025-12-31
Calibration: isotonic, fitted on validation only

## Candidate selection (validation log loss)
```json
{
  "gbm": {
    "validation_log_loss": 0.70587
  },
  "logistic": {
    "validation_log_loss": 0.69125
  },
  "poisson": {
    "validation_log_loss": 0.69245
  }
}
```

## Held-out metrics
```json
{
  "train": {
    "n": 9755,
    "log_loss": 0.6857886302561046,
    "brier": 0.24635477863990946,
    "accuracy": 0.5526396719630958,
    "ece": 0.0022050192137046086,
    "auc": 0.5353306551675869
  },
  "validation_uncalibrated": {
    "n": 2240,
    "log_loss": 0.6912457185462677,
    "brier": 0.2490279898870399,
    "accuracy": 0.5339285714285714,
    "ece": 0.016781225463733535,
    "auc": 0.5097049318724777
  },
  "validation_calibrated": {
    "n": 2240,
    "log_loss": 0.6883299706529129,
    "brier": 0.24767403776832161,
    "accuracy": 0.5415178571428572,
    "ece": 1.785714285714393e-05,
    "auc": 0.5229572777559768
  },
  "test_calibrated": {
    "n": 1191,
    "log_loss": 0.6854772281599828,
    "brier": 0.24541700694697732,
    "accuracy": 0.5827036104114189,
    "ece": 0.039394645648403455,
    "auc": 0.5015980226823601
  },
  "baselines": {
    "base_rate": {
      "n": 1191,
      "log_loss": 0.6816694530058653,
      "brier": 0.24427638556398912,
      "accuracy": 0.5818639798488665,
      "ece": 0.03127453853671891,
      "auc": 0.5
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
