# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2025-12-04)
Validation window: 2025-12-04 to 2026-09-26
Features: causal Elo, 5- and 10-game form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.52961,
  "base_val_log_loss": 0.67922,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 5375,
    "log_loss": 0.5186428452260237,
    "brier": 0.1734833247548013,
    "accuracy": 0.7400930232558139,
    "ece": 0.012357373454360278,
    "auc": 0.811994324062201
  },
  "validation_calibrated": {
    "n": 2252,
    "log_loss": 0.5296091663530008,
    "brier": 0.1803683897511709,
    "accuracy": 0.7140319715808171,
    "ece": 0.0012344582593250353,
    "auc": 0.7927874333992071
  },
  "test_calibrated": {
    "n": 2444,
    "log_loss": 0.50289472499775,
    "brier": 0.16501313143037039,
    "accuracy": 0.7508183306055647,
    "ece": 0.02604117591500333,
    "auc": 0.8332371353877692
  },
  "baselines": {
    "base_rate": {
      "n": 2444,
      "log_loss": 0.688188039540996,
      "brier": 0.24751879973693042,
      "accuracy": 0.5536006546644845,
      "ece": 0.019794694172724836,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
