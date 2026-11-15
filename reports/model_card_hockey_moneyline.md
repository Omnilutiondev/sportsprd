# Model card — hockey moneyline

Version date: 2026-11-15T2308
Target: home win
Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2024-06-30)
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
    "n": 1188,
    "log_loss": 0.676542513128954,
    "brier": 0.2418523118558831,
    "accuracy": 0.5757575757575758,
    "ece": 0.015485432567131844,
    "auc": 0.5985250611594698
  },
  "baselines": {
    "base_rate": {
      "n": 1188,
      "log_loss": 0.6914727364559727,
      "brier": 0.24916290902104268,
      "accuracy": 0.5303030303030303,
      "ece": 0.00901014242890219,
      "auc": 0.5
    },
    "elo_favorite": {
      "n": 1188,
      "log_loss": 0.6823132431414595,
      "brier": 0.24464724101735838,
      "accuracy": 0.5496632996632996,
      "ece": 0.05332609065256218,
      "auc": 0.59905273937532
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
