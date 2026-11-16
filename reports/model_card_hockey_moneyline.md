# Model card — hockey moneyline

Version date: 2026-11-16T2330
Target: home win
Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2024-06-30)
Validation window: 2024-06-30 to 2025-12-31
Calibration: isotonic, fitted on validation only

## Candidate selection (validation log loss)
```json
{
  "gbm": {
    "validation_log_loss": 0.70265
  },
  "logistic": {
    "validation_log_loss": 0.67798
  }
}
```

## Held-out metrics
```json
{
  "train": {
    "n": 9755,
    "log_loss": 0.6678772788649702,
    "brier": 0.23768600753863595,
    "accuracy": 0.59128651973347,
    "ece": 0.009951316407145671,
    "auc": 0.6183691711020298
  },
  "validation_uncalibrated": {
    "n": 2240,
    "log_loss": 0.6779753091582321,
    "brier": 0.24251908680407844,
    "accuracy": 0.571875,
    "ece": 0.023976227033421164,
    "auc": 0.5886050837049575
  },
  "validation_calibrated": {
    "n": 2240,
    "log_loss": 0.6699405592432308,
    "brier": 0.23891069714680171,
    "accuracy": 0.575,
    "ece": 5.3571428571479106e-05,
    "auc": 0.598313989564747
  },
  "test_calibrated": {
    "n": 1193,
    "log_loss": 0.6770503534030308,
    "brier": 0.2420787867282993,
    "accuracy": 0.575859178541492,
    "ece": 0.015534611705767767,
    "auc": 0.5973834913112165
  },
  "baselines": {
    "base_rate": {
      "n": 1193,
      "log_loss": 0.691426706675858,
      "brier": 0.24913994163622638,
      "accuracy": 0.5305951383067896,
      "ece": 0.00871803442514274,
      "auc": 0.5
    },
    "elo_favorite": {
      "n": 1193,
      "log_loss": 0.6824911482010376,
      "brier": 0.24471379669702212,
      "accuracy": 0.5507124895222129,
      "ece": 0.053081602944888125,
      "auc": 0.5985245994132249
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
