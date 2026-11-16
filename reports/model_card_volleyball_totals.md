# Model card — NCAA women's volleyball sets totals (over 3.5)

Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2025-12-05)
Validation window: 2025-12-05 to 2026-09-27
Features: causal Elo, form, rest, matches played and rolling total length.
Cold-start teams are excluded. Tennis uses best-of-three matches only;
Dota 2 uses best-of-three series only.

## Gate
```json
{
  "model_val_log_loss": 0.67212,
  "base_val_log_loss": 0.69082,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 5394,
    "log_loss": 0.6825882389978897,
    "brier": 0.24473281078399073,
    "accuracy": 0.5615498702261772,
    "ece": 0.015923069730521197,
    "auc": 0.569842888129379
  },
  "validation_calibrated": {
    "n": 2288,
    "log_loss": 0.6721249967956479,
    "brier": 0.24000294567179115,
    "accuracy": 0.5834790209790209,
    "ece": 8.741258741339396e-06,
    "auc": 0.5855742746335936
  },
  "test_calibrated": {
    "n": 2392,
    "log_loss": 0.6840732990927706,
    "brier": 0.2454477450569869,
    "accuracy": 0.5765050167224081,
    "ece": 0.05350669218117697,
    "auc": 0.5395673283191651
  },
  "baselines": {
    "base_rate": {
      "n": 2392,
      "log_loss": 0.688259703757255,
      "brier": 0.24755928103438032,
      "accuracy": 0.552257525083612,
      "ece": 0.017033201761402217,
      "auc": 0.5
    }
  },
  "line": 3.5
}
```

Not betting advice.
