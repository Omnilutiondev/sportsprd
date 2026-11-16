# Model card — NCAA women's volleyball sets totals (over 3.5)

Selected estimator: logistic
Training window: through 2026-11-15 (walk-forward evaluation from 2025-12-04)
Validation window: 2025-12-04 to 2026-09-26
Features: causal Elo, form, rest, matches played and rolling total length.
Cold-start teams are excluded. Tennis uses best-of-three matches only;
Dota 2 uses best-of-three series only.

## Gate
```json
{
  "model_val_log_loss": 0.67265,
  "base_val_log_loss": 0.69113,
  "pass": true
}
```

## Metrics
```json
{
  "train": {
    "n": 5375,
    "log_loss": 0.6828425649769024,
    "brier": 0.24485323939252518,
    "accuracy": 0.559813953488372,
    "ece": 0.015648911508431857,
    "auc": 0.5687426985473223
  },
  "validation_calibrated": {
    "n": 2252,
    "log_loss": 0.6726540182087578,
    "brier": 0.24049441042985178,
    "accuracy": 0.5763765541740675,
    "ece": 1.77619893428177e-05,
    "auc": 0.5860546356514494
  },
  "test_calibrated": {
    "n": 2444,
    "log_loss": 0.6883901864794685,
    "brier": 0.24657811345949798,
    "accuracy": 0.5613747954173486,
    "ece": 0.05737027557749415,
    "auc": 0.5392241049461515
  },
  "baselines": {
    "base_rate": {
      "n": 2444,
      "log_loss": 0.6881320927342031,
      "brier": 0.24749567266775777,
      "accuracy": 0.5527823240589198,
      "ece": 0.016782324058919884,
      "auc": 0.5
    }
  },
  "line": 3.5
}
```

Not betting advice.
