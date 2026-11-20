# Model card — Dota 2 moneyline

Selected estimator: blend
Training window: through 2026-11-20 (walk-forward evaluation from 2026-07-12)
Validation window: 2026-07-12 to 2026-09-12
Served calibration: oof_isotonic (isotonic)
Model structure: base features; time decay False (half-life 120 days)
Features: causal Elo, form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.59635,
  "base_val_log_loss": 0.69363,
  "pass": true,
  "oof_test_log_loss": 0.6435602349345891
}
```

## Metrics
```json
{
  "train": {
    "n": 4762,
    "log_loss": 0.6047103188403115,
    "brier": 0.20761098854227433,
    "accuracy": 0.7160856782864343,
    "ece": 0.13292983982071535,
    "auc": 0.7968051572468834
  },
  "validation_calibrated": {
    "n": 245,
    "log_loss": 0.5963460835375574,
    "brier": 0.20630836292958743,
    "accuracy": 0.673469387755102,
    "ece": 0.0005714285714286268,
    "auc": 0.7323910719059075
  },
  "test_calibrated": {
    "n": 357,
    "log_loss": 0.6502451052570104,
    "brier": 0.23022159544001716,
    "accuracy": 0.6386554621848739,
    "ece": 0.09944743200344075,
    "auc": 0.6762064385554362
  },
  "test_oof_calibrated": {
    "n": 357,
    "log_loss": 0.6435602349345891,
    "brier": 0.22688187755108166,
    "accuracy": 0.6526610644257703,
    "ece": 0.08558295761642229,
    "auc": 0.6930776041996078
  },
  "calibration": {
    "mode": "oof_isotonic",
    "method": "isotonic"
  },
  "model_structure": {
    "features": "base",
    "time_decay": false,
    "half_life_days": 120
  },
  "baselines": {
    "base_rate": {
      "n": 357,
      "log_loss": 0.6924530460612011,
      "brier": 0.24965294070604005,
      "accuracy": 0.5434173669467787,
      "ece": 0.039217450945098764,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
