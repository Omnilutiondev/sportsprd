# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2025-12-05)
Validation window: 2025-12-05 to 2026-09-27
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.53028,
  "base_val_log_loss": 0.68037,
  "pass": true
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
    "n": 2288,
    "log_loss": 0.5302794166116356,
    "brier": 0.1804618028826922,
    "accuracy": 0.7132867132867133,
    "ece": 0.0011713286713286547,
    "auc": 0.7932239793545878
  },
  "test_calibrated": {
    "n": 2392,
    "log_loss": 0.5017449257902539,
    "brier": 0.16466361978319416,
    "accuracy": 0.7537625418060201,
    "ece": 0.034086962425688955,
    "auc": 0.8342924712276328
  },
  "baselines": {
    "base_rate": {
      "n": 2392,
      "log_loss": 0.6876387682408411,
      "brier": 0.24724583966887045,
      "accuracy": 0.5556020066889632,
      "ece": 0.018369072287677368,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
