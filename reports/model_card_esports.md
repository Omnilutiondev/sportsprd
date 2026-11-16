# Model card — Dota 2 moneyline

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2026-07-09)
Validation window: 2026-07-09 to 2026-09-08
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.61636,
  "base_val_log_loss": 0.69354,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 4746,
    "log_loss": 0.6771339689835554,
    "brier": 0.24224478193090598,
    "accuracy": 0.5672144964180362,
    "ece": 0.019433768938862027,
    "auc": 0.5935137944066515
  },
  "validation_calibrated": {
    "n": 248,
    "log_loss": 0.6163602715267756,
    "brier": 0.21376477837516128,
    "accuracy": 0.6653225806451613,
    "ece": 8.064516129039197e-05,
    "auc": 0.7120383036935706
  },
  "test_calibrated": {
    "n": 330,
    "log_loss": 0.6486779899586571,
    "brier": 0.22753050755143395,
    "accuracy": 0.6121212121212121,
    "ece": 0.07906426742568494,
    "auc": 0.6804850012977863
  },
  "baselines": {
    "base_rate": {
      "n": 330,
      "log_loss": 0.6923281781135805,
      "brier": 0.2495905092114662,
      "accuracy": 0.5484848484848485,
      "ece": 0.044060069723786566,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
