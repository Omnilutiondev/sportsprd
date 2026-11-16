# Model card — Dota 2 moneyline

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2026-07-09)
Validation window: 2026-07-09 to 2026-09-08
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.61674,
  "base_val_log_loss": 0.69354,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 4746,
    "log_loss": 0.6770063408253463,
    "brier": 0.2421781569285681,
    "accuracy": 0.5676359039190898,
    "ece": 0.016152825679842008,
    "auc": 0.5942822617768913
  },
  "validation_calibrated": {
    "n": 248,
    "log_loss": 0.6167420059100612,
    "brier": 0.21425046510018683,
    "accuracy": 0.6653225806451613,
    "ece": 0.00016129032258081218,
    "auc": 0.7076737671812912
  },
  "test_calibrated": {
    "n": 330,
    "log_loss": 0.6476008654634116,
    "brier": 0.22751748061729313,
    "accuracy": 0.6181818181818182,
    "ece": 0.08335249477882789,
    "auc": 0.6966887908339205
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
