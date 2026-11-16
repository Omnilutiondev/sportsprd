# Model card — Dota 2 maps totals (over 2.5)

Selected estimator: logistic
Training window: through 2026-11-16 (walk-forward evaluation from 2026-07-08)
Validation window: 2026-07-08 to 2026-09-07
Features: causal Elo, form, rest, matches played and rolling total length.
Cold-start teams are excluded. Tennis uses best-of-three matches only;
Dota 2 uses best-of-three series only.

## Gate
```json
{
  "model_val_log_loss": 0.61242,
  "base_val_log_loss": 0.6527,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 3710,
    "log_loss": 0.6689762187321987,
    "brier": 0.23819549949362306,
    "accuracy": 0.5878706199460917,
    "ece": 0.002590699403967858,
    "auc": 0.5710889154532668
  },
  "validation_calibrated": {
    "n": 216,
    "log_loss": 0.6124152063592448,
    "brier": 0.21096102581702963,
    "accuracy": 0.6898148148148148,
    "ece": 4.8829253397865676e-17,
    "auc": 0.6210506280928816
  },
  "test_calibrated": {
    "n": 286,
    "log_loss": 0.7091913806144177,
    "brier": 0.25653475207862,
    "accuracy": 0.5629370629370629,
    "ece": 0.11355566603338815,
    "auc": 0.5119354675567693
  },
  "baselines": {
    "base_rate": {
      "n": 286,
      "log_loss": 0.676536233517755,
      "brier": 0.24174050940159872,
      "accuracy": 0.5909090909090909,
      "ece": 0.002229845626072091,
      "auc": 0.5
    }
  },
  "line": 2.5
}
```

Not betting advice.
