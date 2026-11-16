# Model card — Dota 2 maps totals (over 2.5)

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2026-07-08)
Validation window: 2026-07-08 to 2026-09-07
Features: causal Elo, form, rest, matches played and rolling total length.
Cold-start teams are excluded. Tennis uses best-of-three matches only;
Dota 2 uses best-of-three series only.

## Gate
```json
{
  "model_val_log_loss": 0.6135,
  "base_val_log_loss": 0.6527,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 3710,
    "log_loss": 0.6689762058072783,
    "brier": 0.23819574886979755,
    "accuracy": 0.5876010781671159,
    "ece": 0.0032810794988820708,
    "auc": 0.5710853148598889
  },
  "validation_calibrated": {
    "n": 216,
    "log_loss": 0.6134982310853765,
    "brier": 0.21146730422831211,
    "accuracy": 0.6898148148148148,
    "ece": 4.2404351634988615e-17,
    "auc": 0.6183384088313666
  },
  "test_calibrated": {
    "n": 284,
    "log_loss": 0.7041669221480069,
    "brier": 0.25415537604749167,
    "accuracy": 0.573943661971831,
    "ece": 0.10612886093569371,
    "auc": 0.5074093130949318
  },
  "baselines": {
    "base_rate": {
      "n": 284,
      "log_loss": 0.6750443623188866,
      "brier": 0.24100246190564528,
      "accuracy": 0.5950704225352113,
      "ece": 0.006391177252192515,
      "auc": 0.5
    }
  },
  "line": 2.5
}
```

Not betting advice.
