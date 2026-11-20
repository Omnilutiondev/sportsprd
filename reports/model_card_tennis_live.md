# Model card — tennis moneyline (live)

Selected estimator: blend
Training window: through 2026-11-19 (walk-forward evaluation from 2024-12-31)
Validation window: 2024-12-31 to 2025-12-31
Served calibration: oof_isotonic (isotonic)
Features: causal Elo, form, matches, rest, tour. No odds inputs.

## Gate
```json
{
  "model_val_log_loss": 0.61733,
  "base_val_log_loss": 0.69209,
  "pass": true,
  "oof_test_log_loss": 0.6226635684027076
}
```

## Metrics
```json
{
  "train": {
    "n": 21088,
    "log_loss": 0.6192375378976911,
    "brier": 0.2156337507753423,
    "accuracy": 0.6510811836115327,
    "ece": 0.01131130579484481,
    "auc": 0.7105765999564935
  },
  "validation_calibrated": {
    "n": 4933,
    "log_loss": 0.6173283038041476,
    "brier": 0.21522451467397546,
    "accuracy": 0.647070748023515,
    "ece": 0.00021082505574703306,
    "auc": 0.7090225409093455
  },
  "test_calibrated": {
    "n": 2739,
    "log_loss": 0.6237614611436892,
    "brier": 0.21725463829941138,
    "accuracy": 0.6440306681270537,
    "ece": 0.013957543942230154,
    "auc": 0.7061687167659684
  },
  "test_oof_calibrated": {
    "n": 2739,
    "log_loss": 0.6226635684027076,
    "brier": 0.2173008567991838,
    "accuracy": 0.6451259583789705,
    "ece": 0.021049147445811416,
    "auc": 0.707586168236274
  },
  "calibration": {
    "mode": "oof_isotonic",
    "method": "isotonic"
  },
  "baselines": {
    "base_rate": {
      "n": 2739,
      "log_loss": 0.6925133810596367,
      "brier": 0.2496831554902334,
      "accuracy": 0.5180722891566265,
      "ece": 0.0031246000694737375,
      "auc": 0.5
    }
  }
}
```

Not betting advice. No odds are used as inputs.
