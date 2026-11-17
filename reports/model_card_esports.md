# Model card — Dota 2 moneyline

Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2026-07-10)
Validation window: 2026-07-10 to 2026-09-09
Served calibration: legacy (isotonic)
Model structure: advanced features; time decay True (half-life 120 days)
Features: causal Elo, form, rest, matches played. Advanced schedule density, streak and margin volatility. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.62348,
  "base_val_log_loss": 0.6935,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 4755,
    "log_loss": 0.6753052888793174,
    "brier": 0.2414403479627694,
    "accuracy": 0.5646687697160884,
    "ece": 0.012565551608658878,
    "auc": 0.5982872518217168
  },
  "validation_calibrated": {
    "n": 243,
    "log_loss": 0.6234802080563527,
    "brier": 0.2176907516478332,
    "accuracy": 0.6460905349794238,
    "ece": 0.00016460905349794465,
    "auc": 0.6966490299823633
  },
  "test_calibrated": {
    "n": 336,
    "log_loss": 0.6325886194726426,
    "brier": 0.22245629795998892,
    "accuracy": 0.6190476190476191,
    "ece": 0.07876398518663055,
    "auc": 0.6904353726918818
  },
  "test_oof_calibrated": null,
  "calibration": {
    "mode": "legacy",
    "method": "isotonic"
  },
  "model_structure": {
    "features": "advanced",
    "time_decay": true,
    "half_life_days": 120
  },
  "baselines": {
    "base_rate": {
      "n": 336,
      "log_loss": 0.6924144703314754,
      "brier": 0.249633653734824,
      "accuracy": 0.5446428571428571,
      "ece": 0.04033160582845108,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
