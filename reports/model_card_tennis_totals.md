# Model card — ATP/WTA games totals (over 22.5)

Selected estimator: gbm
Training window: through 2026-05-25 (walk-forward evaluation from 2024-05-27)
Validation window: 2024-05-27 to 2025-05-18
Features: causal Elo, form, rest, matches played and rolling total length.
Cold-start teams are excluded. Tennis uses best-of-three matches only;
Dota 2 uses best-of-three series only.

## Gate
```json
{
  "model_val_log_loss": 0.67051,
  "base_val_log_loss": 0.684,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 15772,
    "log_loss": 0.667903367682762,
    "brier": 0.23777454399732653,
    "accuracy": 0.5809662693380675,
    "ece": 0.022462430312024002,
    "auc": 0.6093303274792059
  },
  "validation_calibrated": {
    "n": 4392,
    "log_loss": 0.6705070101339884,
    "brier": 0.23930954554720787,
    "accuracy": 0.5712659380692168,
    "ece": 1.4478147480739034e-17,
    "auc": 0.5790917042706413
  },
  "test_calibrated": {
    "n": 4552,
    "log_loss": 0.6851910149400212,
    "brier": 0.2454441748310187,
    "accuracy": 0.5584358523725835,
    "ece": 0.04538796839147945,
    "auc": 0.5284229208172869
  },
  "baselines": {
    "base_rate": {
      "n": 4552,
      "log_loss": 0.6812748008908169,
      "brier": 0.24408688758048824,
      "accuracy": 0.5771089630931459,
      "ece": 0.005716622235930557,
      "auc": 0.5
    }
  },
  "line": 22.5
}
```

Not betting advice.
