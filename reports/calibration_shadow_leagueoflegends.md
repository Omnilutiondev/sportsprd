# Calibration shadow experiment

Generated: 2026-11-20T07:49:30.262640Z

Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.
Deltas are paired bootstrap differences in log loss versus the current served path.
Negative is better; a 95% interval entirely below zero is a significant improvement.

## esports

Selected estimator: logistic; rows train/val/test 1878/744/310; OOF calibration rows 2098.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.6346 | 0.2220 | 0.072681 | 0.0615 | -0.0054 [-0.0219, +0.0133] |
| current_served | 0.6400 | 0.2253 | 0.091544 | 0.0777 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.6475 | 0.2269 | 0.143085 | 0.0768 | +0.0075 [-0.0075, +0.0230] |
| oof_isotonic | 0.6373 | 0.2234 | 0.176959 | 0.0501 | -0.0027 [-0.0148, +0.0105] |
| oof_platt | 0.6365 | 0.2230 | 0.184391 | 0.0608 | -0.0035 [-0.0127, +0.0054] |
| oof_beta | 0.6360 | 0.2229 | 0.187782 | 0.0585 | -0.0039 [-0.0121, +0.0040] |
