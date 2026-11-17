# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-17 (walk-forward evaluation from 2025-12-05)
Validation window: 2025-12-05 to 2026-09-28
Served calibration: oof_beta (beta)
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.5301,
  "base_val_log_loss": 0.68032,
  "pass": true,
  "oof_test_log_loss": 0.4947367678684218
}
```

## Metrics
```json
{
  "train": {
    "n": 5394,
    "log_loss": 0.5181820306034668,
    "brier": 0.1733431655259378,
    "accuracy": 0.7385984427141268,
    "ece": 0.011367497407613676,
    "auc": 0.8122312571542943
  },
  "validation_calibrated": {
    "n": 2289,
    "log_loss": 0.5300960277469831,
    "brier": 0.18038774551241343,
    "accuracy": 0.7134119702927042,
    "ece": 0.0011708169506334594,
    "auc": 0.7933691059764553
  },
  "test_calibrated": {
    "n": 2393,
    "log_loss": 0.501709478360932,
    "brier": 0.16463878256461117,
    "accuracy": 0.7538654408692018,
    "ece": 0.03395591983762789,
    "auc": 0.834341779957795
  },
  "test_oof_calibrated": {
    "n": 2393,
    "log_loss": 0.4947367678684218,
    "brier": 0.16358739561328858,
    "accuracy": 0.7584621813623067,
    "ece": 0.02127473102093891,
    "auc": 0.8366380115073235
  },
  "calibration": {
    "mode": "oof_beta",
    "method": "beta"
  },
  "baselines": {
    "base_rate": {
      "n": 2393,
      "log_loss": 0.6877079739562821,
      "brier": 0.24728018858647707,
      "accuracy": 0.5553698286669453,
      "ece": 0.018601250309695394,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
