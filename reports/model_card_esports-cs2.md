# Model card — Dota 2 moneyline

Selected estimator: logistic
Training window: through 2026-11-20 (walk-forward evaluation from 2026-07-04)
Validation window: 2026-07-04 to 2026-09-04
Served calibration: legacy (isotonic)
Model structure: base features; time decay False (half-life 120 days)
Features: causal Elo, form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.65554,
  "base_val_log_loss": 0.68551,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 6954,
    "log_loss": 0.6523308568648593,
    "brier": 0.23029336162110167,
    "accuracy": 0.6143226919758412,
    "ece": 0.010965498717364767,
    "auc": 0.6520474935822023
  },
  "validation_calibrated": {
    "n": 1745,
    "log_loss": 0.6555416277030975,
    "brier": 0.2321230872999884,
    "accuracy": 0.6097421203438396,
    "ece": 4.584527220632568e-05,
    "auc": 0.6322422120937832
  },
  "test_calibrated": {
    "n": 2493,
    "log_loss": 0.6544963476606606,
    "brier": 0.2314856289467801,
    "accuracy": 0.609707180104292,
    "ece": 0.020223316369273017,
    "auc": 0.6456061255966341
  },
  "test_oof_calibrated": null,
  "calibration": {
    "mode": "legacy",
    "method": "isotonic"
  },
  "model_structure": {
    "features": "base",
    "time_decay": false,
    "half_life_days": 120
  },
  "baselines": {
    "base_rate": {
      "n": 2493,
      "log_loss": 0.6868853985389592,
      "brier": 0.24687531430386167,
      "accuracy": 0.5563578018451665,
      "ece": 0.007177473976313742,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
