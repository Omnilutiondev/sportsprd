# Calibration shadow experiment

Generated: 2026-11-17T12:31:04.824557Z

Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.
Deltas are paired bootstrap differences in log loss versus the current served path.
Negative is better; a 95% interval entirely below zero is a significant improvement.

## hockey

Selected estimator: logistic; rows train/val/test 9755/2240/1195; OOF calibration rows 9596.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.6775 | 0.2423 | 0.267141 | 0.0152 | +0.0000 [-0.0020, +0.0022] |
| current_served | 0.6774 | 0.2423 | 0.285839 | 0.0150 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.6753 | 0.2413 | 0.234774 | 0.0192 | -0.0021 [-0.0063, +0.0021] |
| oof_isotonic | 0.6751 | 0.2411 | 0.272967 | 0.0239 | -0.0023 [-0.0060, +0.0012] |
| oof_platt | 0.6757 | 0.2414 | 0.277509 | 0.0246 | -0.0018 [-0.0049, +0.0016] |
| oof_beta | 0.6756 | 0.2414 | 0.271653 | 0.0245 | -0.0018 [-0.0049, +0.0013] |

## tennis

Selected estimator: gbm; rows train/val/test 21088/4933/2541; OOF calibration rows 20817.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.6238 | 0.2164 | 0.112683 | 0.0184 | -0.0193 [-0.0369, -0.0048] |
| current_served | 0.6431 | 0.2161 | 0.071943 | 0.0201 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.6190 | 0.2155 | 0.192573 | 0.0194 | -0.0241 [-0.0426, -0.0089] |
| oof_isotonic | 0.6201 | 0.2159 | 0.256941 | 0.0250 | -0.0230 [-0.0435, -0.0058] |
| oof_platt | 0.6208 | 0.2162 | 0.264631 | 0.0269 | -0.0223 [-0.0423, -0.0056] |
| oof_beta | 0.6206 | 0.2162 | 0.256635 | 0.0300 | -0.0225 [-0.0426, -0.0055] |

## volleyball

Selected estimator: logistic; rows train/val/test 5394/2289/2393; OOF calibration rows 6147.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.5135 | 0.1648 | 0.083064 | 0.0363 | +0.0038 [-0.0025, +0.0119] |
| current_served | 0.5097 | 0.1660 | 0.090974 | 0.0384 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.4961 | 0.1638 | 0.14617 | 0.0254 | -0.0136 [-0.0230, -0.0053] |
| oof_isotonic | 0.4979 | 0.1635 | 0.108713 | 0.0227 | -0.0118 [-0.0184, -0.0053] |
| oof_platt | 0.4948 | 0.1636 | 0.154789 | 0.0222 | -0.0149 [-0.0243, -0.0064] |
| oof_beta | 0.4948 | 0.1636 | 0.154266 | 0.0206 | -0.0149 [-0.0244, -0.0066] |

## esports

Selected estimator: gbm; rows train/val/test 4755/243/336; OOF calibration rows 3999.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |
|---|---:|---:|---:|---:|---:|
| current_eval | 0.6713 | 0.2397 | 0.092112 | 0.0790 | +0.0073 [-0.0152, +0.0299] |
| current_served | 0.6640 | 0.2364 | 0.098732 | 0.0834 | +0.0000 [+0.0000, +0.0000] |
| uncalibrated | 0.6595 | 0.2336 | 0.160985 | 0.0818 | -0.0045 [-0.0139, +0.0057] |
| oof_isotonic | 0.6687 | 0.2380 | 0.562415 | 0.0819 | +0.0047 [-0.0247, +0.0327] |
| oof_platt | 0.6699 | 0.2385 | 0.650246 | 0.0740 | +0.0058 [-0.0233, +0.0342] |
| oof_beta | 0.6695 | 0.2383 | 0.666429 | 0.0559 | +0.0054 [-0.0238, +0.0337] |
