# Model card — tennis moneyline (shadow)

Training window: 2020-01-06 to 2026-05-25
Matches: 33455 (train 19322, validation 5893, test 8240)
Model: HistGradientBoostingClassifier with causal Elo, form and ranking features

## Held-out metrics
```json
{
  "n": 8240,
  "accuracy": 0.6564320388349515,
  "brier": 0.21455255491287906,
  "log_loss": 0.6173485787578761,
  "ece": 0.02688722929828061,
  "auc": 0.7178032288940093
}
```

## Status
Shadow. Results are shown in coverage and metrics only; no live tennis estimates are published
until future fixtures and a passing publish gate exist.

Not betting advice. No odds are used as inputs.
