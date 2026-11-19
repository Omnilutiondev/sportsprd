# Model card — hockey totals

Version date: 2026-11-19T1456
Target: total goals >= 6
Selected estimator: logistic
Training window: through 2026-11-19 (walk-forward evaluation from 2024-06-30)
Validation window: 2024-06-30 to 2025-12-31
Calibration: isotonic, fitted on validation only

## Candidate selection (validation log loss)
```json
{
  "gbm": {
    "validation_log_loss": 0.69316
  },
  "logistic": {
    "validation_log_loss": 0.69138
  },
  "poisson": {
    "validation_log_loss": 0.69299
  }
}
```

## Held-out metrics
```json
{
  "train": {
    "n": 12531,
    "log_loss": 0.6878034464948541,
    "brier": 0.24736566995824677,
    "accuracy": 0.5416965924507222,
    "ece": 0.0018453937614767704,
    "auc": 0.5493945160353866
  },
  "validation_uncalibrated": {
    "n": 4177,
    "log_loss": 0.6913830376932389,
    "brier": 0.2491050590704119,
    "accuracy": 0.5336365812784295,
    "ece": 0.006053887048203357,
    "auc": 0.5372896079473335
  },
  "validation_calibrated": {
    "n": 4177,
    "log_loss": 0.6894246909808536,
    "brier": 0.2481427173711032,
    "accuracy": 0.5389035192722049,
    "ece": 0.0,
    "auc": 0.5440291747317527
  },
  "test_calibrated": {
    "n": 2258,
    "log_loss": 0.6816302434787637,
    "brier": 0.24427284834841556,
    "accuracy": 0.5677590788308238,
    "ece": 0.027471606664704634,
    "auc": 0.584496079152894
  },
  "baselines": {
    "base_rate": {
      "n": 2258,
      "log_loss": 0.6893245428326557,
      "brier": 0.24808992684431286,
      "accuracy": 0.5518157661647476,
      "ece": 0.027835237874906382,
      "auc": 0.5
    }
  }
}
```

## Intended use
Statistical estimates for display. Not betting advice. No odds are used as inputs.
Trained on NHL public API data.
