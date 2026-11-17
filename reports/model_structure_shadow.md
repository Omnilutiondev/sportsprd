# Model structure shadow experiment

Generated: 2026-11-17T12:58:40.432127Z

Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.
All variants use legacy isotonic calibration to isolate features, weighting and blending.
Deltas are paired bootstrap log-loss differences versus the current baseline.
Negative is better; a 95% interval entirely below zero is a significant improvement.

## hockey

Rows train/val/test 9755/2240/1195; half-life 365.0 days; ensemble weights [0.05, 0.95].

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline (95% CI) |
|---|---:|---:|---:|---:|---:|
| baseline_current | 0.6775 | 0.2423 | 0.267141 | 0.0152 | +0.0000 [+0.0000, +0.0000] |
| advanced_single | 0.6779 | 0.2426 | 0.254958 | 0.0146 | +0.0004 [-0.0020, +0.0030] |
| advanced_weighted | 0.6769 | 0.2420 | 0.265562 | 0.0228 | -0.0006 [-0.0042, +0.0029] |
| ensemble_weighted | 0.6766 | 0.2419 | 0.268648 | 0.0168 | -0.0009 [-0.0043, +0.0026] |
| ensemble_unweighted | 0.6779 | 0.2426 | 0.254958 | 0.0146 | +0.0004 [-0.0020, +0.0030] |

## tennis

Rows train/val/test 21088/4933/2541; half-life 365.0 days; ensemble weights [0.45, 0.55].

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline (95% CI) |
|---|---:|---:|---:|---:|---:|
| baseline_current | 0.6238 | 0.2164 | 0.112683 | 0.0184 | +0.0000 [+0.0000, +0.0000] |
| advanced_single | 0.6227 | 0.2149 | 0.109775 | 0.0125 | -0.0012 [-0.0106, +0.0099] |
| advanced_weighted | 0.6187 | 0.2143 | 0.114351 | 0.0121 | -0.0052 [-0.0140, +0.0042] |
| ensemble_weighted | 0.6192 | 0.2147 | 0.117446 | 0.0172 | -0.0047 [-0.0131, +0.0044] |
| ensemble_unweighted | 0.6218 | 0.2143 | 0.110018 | 0.0135 | -0.0021 [-0.0116, +0.0089] |

## volleyball

Rows train/val/test 5394/2289/2393; half-life 180.0 days; ensemble weights [0.0, 1.0].

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline (95% CI) |
|---|---:|---:|---:|---:|---:|
| baseline_current | 0.5135 | 0.1648 | 0.083064 | 0.0363 | +0.0000 [+0.0000, +0.0000] |
| advanced_single | 0.5130 | 0.1646 | 0.081007 | 0.0408 | -0.0005 [-0.0087, +0.0087] |
| advanced_weighted | 0.5133 | 0.1648 | 0.080651 | 0.0378 | -0.0002 [-0.0084, +0.0095] |
| ensemble_weighted | 0.5133 | 0.1648 | 0.080651 | 0.0378 | -0.0002 [-0.0084, +0.0095] |
| ensemble_unweighted | 0.5143 | 0.1647 | 0.081043 | 0.0296 | +0.0008 [-0.0071, +0.0099] |

## esports

Rows train/val/test 4755/243/336; half-life 120.0 days; ensemble weights [0.45, 0.55].

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline (95% CI) |
|---|---:|---:|---:|---:|---:|
| baseline_current | 0.6713 | 0.2397 | 0.092112 | 0.0790 | +0.0000 [+0.0000, +0.0000] |
| advanced_single | 0.6428 | 0.2214 | 0.08451 | 0.0750 | -0.0286 [-0.0766, +0.0250] |
| advanced_weighted | 0.6322 | 0.2224 | 0.09615 | 0.0784 | -0.0391 [-0.0775, -0.0029] |
| ensemble_weighted | 0.6736 | 0.2260 | 0.057163 | 0.0851 | +0.0023 [-0.0591, +0.0798] |
| ensemble_unweighted | 0.6494 | 0.2304 | 0.079583 | 0.0775 | -0.0220 [-0.0520, +0.0078] |
