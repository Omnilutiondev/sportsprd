# Model card — tennis moneyline (live)

Selected estimator: gbm
Training window: through 2026-11-16 (walk-forward evaluation from 2024-12-31)
Validation window: 2024-12-31 to 2025-12-31
Served calibration: oof_isotonic (isotonic)
Features: causal Elo, form, matches, rest, tour. No odds inputs.

## Gate
```json
{
  "model_val_log_loss": 0.61929,
  "base_val_log_loss": 0.69209,
  "pass": true,
  "oof_test_log_loss": 0.6200520871148056
}
```

## Metrics
```json
{
  "train": {
    "n": 21088,
    "log_loss": 0.6170556609500042,
    "brier": 0.2144419882758888,
    "accuracy": 0.6571035660091047,
    "ece": 0.020146055856386683,
    "auc": 0.7162492389016244
  },
  "validation_calibrated": {
    "n": 4933,
    "log_loss": 0.619291542624046,
    "brier": 0.21600177922370453,
    "accuracy": 0.6458544496249746,
    "ece": 0.00018244475978110536,
    "auc": 0.7062755940791402
  },
  "test_calibrated": {
    "n": 2541,
    "log_loss": 0.6219035525288714,
    "brier": 0.21638402386654637,
    "accuracy": 0.650137741046832,
    "ece": 0.01856764503936328,
    "auc": 0.7107934878791301
  },
  "test_oof_calibrated": {
    "n": 2541,
    "log_loss": 0.6200520871148056,
    "brier": 0.21586194353028101,
    "accuracy": 0.6513183785911059,
    "ece": 0.023781471909186204,
    "auc": 0.711248338523057
  },
  "calibration": {
    "mode": "oof_isotonic",
    "method": "isotonic"
  },
  "baselines": {
    "base_rate": {
      "n": 2541,
      "log_loss": 0.692327133438655,
      "brier": 0.24959008749488307,
      "accuracy": 0.5202676111767021,
      "ece": 0.0009292780493980191,
      "auc": 0.5
    }
  }
}
```

Not betting advice. No odds are used as inputs.
