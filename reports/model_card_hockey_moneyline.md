# Model card — hockey moneyline

Version date: 2026-11-16T0441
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
    "n": 1191,
    "log_loss": 0.6764230859209481,
    "brier": 0.24179235616191339,
    "accuracy": 0.5768261964735516,
    "ece": 0.01662234942052236,
    "auc": 0.5990579923461877
  },
  "baselines": {
    "base_rate": {
      "n": 1191,
      "log_loss": 0.6914186107579012,
      "brier": 0.24913590203267638,
      "accuracy": 0.5306465155331654,
      "ece": 0.008666657198766914,
      "auc": 0.5
    },
    "elo_favorite": {
      "n": 1191,
      "log_loss": 0.6819654238984679,
      "brier": 0.24447600827022128,
      "accuracy": 0.5507976490344249,
      "ece": 0.05294558310892061,
      "auc": 0.6001307714952107
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
