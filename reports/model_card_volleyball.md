# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-20 (walk-forward evaluation from 2025-12-07)
Validation window: 2025-12-07 to 2026-09-30
Served calibration: oof_beta (beta)
Model structure: advanced features; time decay False (half-life 180 days)
Features: causal Elo, form, rest, matches played. Advanced schedule density, streak and margin volatility. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.5309,
  "base_val_log_loss": 0.68127,
  "pass": true,
  "oof_test_log_loss": 0.49618895009793873
}
```

## Metrics
```json
{
  "train": {
    "n": 5415,
    "log_loss": 0.5162988636180498,
    "brier": 0.17269148015116337,
    "accuracy": 0.7403508771929824,
    "ece": 0.01376831594911807,
    "auc": 0.8133600390815828
  },
  "validation_calibrated": {
    "n": 2288,
    "log_loss": 0.53090129943024,
    "brier": 0.1804766798368746,
    "accuracy": 0.7128496503496503,
    "ece": 0.0010227272727272685,
    "auc": 0.7931168607563236
  },
  "test_calibrated": {
    "n": 2446,
    "log_loss": 0.5010808651823672,
    "brier": 0.1649144076483978,
    "accuracy": 0.7579721995094031,
    "ece": 0.032647035467074904,
    "auc": 0.8348574666284873
  },
  "test_oof_calibrated": {
    "n": 2446,
    "log_loss": 0.49618895009793873,
    "brier": 0.16442911445113353,
    "accuracy": 0.7563368765331153,
    "ece": 0.02235934951159426,
    "auc": 0.8348716823953973
  },
  "calibration": {
    "mode": "oof_beta",
    "method": "beta"
  },
  "model_structure": {
    "features": "advanced",
    "time_decay": false,
    "half_life_days": 180
  },
  "baselines": {
    "base_rate": {
      "n": 2446,
      "log_loss": 0.687738851620646,
      "brier": 0.247294769062411,
      "accuracy": 0.5556009811937858,
      "ece": 0.019652943090609276,
      "auc": 0.5
    }
  }
}
```

Not betting advice.
