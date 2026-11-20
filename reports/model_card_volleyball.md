# Model card — NCAA women's volleyball moneyline

Selected estimator: logistic
Training window: through 2026-11-20 (walk-forward evaluation from 2025-12-07)
Validation window: 2025-12-07 to 2026-09-30
Served calibration: oof_beta (beta)
Model structure: base features; time decay False (half-life 180 days)
Features: causal Elo, form, rest, matches played. No prices.
Cold-start teams (fewer than 5 prior matches) are excluded.

## Gate
```json
{
  "model_val_log_loss": 0.53108,
  "base_val_log_loss": 0.68127,
  "pass": true,
  "oof_test_log_loss": 0.49666593326166714
}
```

## Metrics
```json
{
  "train": {
    "n": 5415,
    "log_loss": 0.5171035336095438,
    "brier": 0.17293360577123046,
    "accuracy": 0.739612188365651,
    "ece": 0.011107704820474422,
    "auc": 0.8129126945355573
  },
  "validation_calibrated": {
    "n": 2288,
    "log_loss": 0.5310786175137212,
    "brier": 0.180814691064511,
    "accuracy": 0.7119755244755245,
    "ece": 0.00114510489510491,
    "auc": 0.792609331955923
  },
  "test_calibrated": {
    "n": 2446,
    "log_loss": 0.5031071690737471,
    "brier": 0.1653987297740767,
    "accuracy": 0.7530662305805397,
    "ece": 0.026591936075509845,
    "auc": 0.8332537927327646
  },
  "test_oof_calibrated": {
    "n": 2446,
    "log_loss": 0.49666593326166714,
    "brier": 0.16443879180872478,
    "accuracy": 0.7555192150449714,
    "ece": 0.021468847886991684,
    "auc": 0.8350707031321396
  },
  "calibration": {
    "mode": "oof_beta",
    "method": "beta"
  },
  "model_structure": {
    "features": "base",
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
