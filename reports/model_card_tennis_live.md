# Model card — tennis moneyline (live)

Selected estimator: gbm
Training window: through 2026-05-25 (walk-forward evaluation from 2024-12-31)
Validation window: 2024-12-31 to 2025-12-31
Features: causal Elo, form, matches, rest, tour. No odds inputs.

## Gate
```json
{
  "model_val_log_loss": 0.61929,
  "base_val_log_loss": 0.69209,
  "pass": true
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
    "n": 2537,
    "log_loss": 0.6221793340470315,
    "brier": 0.21651252429025222,
    "accuracy": 0.6495861253448956,
    "ece": 0.018438372026816537,
    "auc": 0.7104389154522289
  },
  "baselines": {
    "base_rate": {
      "n": 2537,
      "log_loss": 0.6923913032947139,
      "brier": 0.24962215319233383,
      "accuracy": 0.5195112337406386,
      "ece": 0.001685655485461568,
      "auc": 0.5
    }
  }
}
```

Not betting advice. No odds are used as inputs.
