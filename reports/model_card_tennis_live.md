# Model card — tennis moneyline (live)

Selected estimator: gbm
Training window: through 2026-11-18 (walk-forward evaluation from 2024-12-31)
Validation window: 2024-12-31 to 2025-12-31
Served calibration: oof_isotonic (isotonic)
Features: causal Elo, form, matches, rest, tour. No odds inputs.

## Gate
```json
{
  "model_val_log_loss": 0.61858,
  "base_val_log_loss": 0.69209,
  "pass": true,
  "oof_test_log_loss": 0.6255926689392185
}
```

## Metrics
```json
{
  "train": {
    "n": 21088,
    "log_loss": 0.6128096365111472,
    "brier": 0.21274509488676863,
    "accuracy": 0.6598539453717754,
    "ece": 0.018353167969635695,
    "auc": 0.7206243645536485
  },
  "validation_calibrated": {
    "n": 4933,
    "log_loss": 0.6185829404444944,
    "brier": 0.21570956492745333,
    "accuracy": 0.6472734644232718,
    "ece": 0.00018244475978109994,
    "auc": 0.7075760121500838
  },
  "test_calibrated": {
    "n": 2731,
    "log_loss": 0.6267100033239011,
    "brier": 0.21860189958505902,
    "accuracy": 0.6404247528377883,
    "ece": 0.016340448746151554,
    "auc": 0.7018616847041034
  },
  "test_oof_calibrated": {
    "n": 2731,
    "log_loss": 0.6255926689392185,
    "brier": 0.21846725118973565,
    "accuracy": 0.6393262541193702,
    "ece": 0.024837087060062494,
    "auc": 0.7001986319686313
  },
  "calibration": {
    "mode": "oof_isotonic",
    "method": "isotonic"
  },
  "baselines": {
    "base_rate": {
      "n": 2731,
      "log_loss": 0.692539954700214,
      "brier": 0.24969643434686878,
      "accuracy": 0.517759062614427,
      "ece": 0.0034378266116732448,
      "auc": 0.5
    }
  }
}
```

Not betting advice. No odds are used as inputs.
