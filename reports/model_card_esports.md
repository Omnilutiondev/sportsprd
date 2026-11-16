# Model card — Dota 2 moneyline

Selected estimator: gbm
Training window: through 2026-11-16 (walk-forward evaluation from 2026-07-10)
Validation window: 2026-07-10 to 2026-09-09
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.61758,
  "base_val_log_loss": 0.6935,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 4755,
    "log_loss": 0.5470631135301224,
    "brier": 0.18174835538894965,
    "accuracy": 0.7819137749737118,
    "ece": 0.1622093814649507,
    "auc": 0.862179379436194
  },
  "validation_calibrated": {
    "n": 243,
    "log_loss": 0.6175842849653171,
    "brier": 0.21564545467922375,
    "accuracy": 0.6460905349794238,
    "ece": 0.00041152263374492177,
    "auc": 0.7035341202007869
  },
  "test_calibrated": {
    "n": 329,
    "log_loss": 0.6729540116993226,
    "brier": 0.24029391094945532,
    "accuracy": 0.5775075987841946,
    "ece": 0.0838223394802665,
    "auc": 0.6228747203579419
  },
  "baselines": {
    "base_rate": {
      "n": 329,
      "log_loss": 0.6923718809271312,
      "brier": 0.2496123595603988,
      "accuracy": 0.547112462006079,
      "ece": 0.042801210691672975,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
