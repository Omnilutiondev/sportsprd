# Calibration shadow experiment

Generated: 2026-11-20T07:49:43.509841Z

Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.
Deltas are paired bootstrap differences in log loss versus the current served path.
Negative is better; a 95% interval entirely below zero is a significant improvement.

## esports

Selected estimator: logistic; rows train/val/test 6954/1745/2493; OOF calibration rows 6960.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.6544 | 0.2315 | 0.120105 | 0.0201 | +0.0013 [-0.0010, +0.0037] |
| current_served | 0.6531 | 0.2312 | 0.158944 | 0.0179 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.6531 | 0.2309 | 0.203218 | 0.0313 | -0.0000 [-0.0032, +0.0033] |
| oof_isotonic | 0.6527 | 0.2307 | 0.208738 | 0.0207 | -0.0005 [-0.0028, +0.0019] |
| oof_platt | 0.6526 | 0.2307 | 0.234288 | 0.0252 | -0.0005 [-0.0029, +0.0018] |
| oof_beta | 0.6525 | 0.2306 | 0.233916 | 0.0249 | -0.0006 [-0.0030, +0.0017] |
