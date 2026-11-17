# Glicko-2 shadow

Generated: 2026-11-17T13:49:42.365844Z

Shadow only. Deltas are paired bootstrap log-loss differences versus the Elo baseline.
Negative is better; a 95% interval entirely below zero is significant.

## hockey

Rows train/val/test 9755/2240/1195.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |
|---|---:|---:|---:|---:|---:|
| baseline | 0.6775 | 0.2423 | 0.267141 | 0.0152 | +0.0000 [+0.0000, +0.0000] |
| base_plus_glicko | 0.6757 | 0.2414 | 0.289555 | 0.0209 | -0.0018 [-0.0039, +0.0004] |
| glicko_only | 0.6763 | 0.2417 | 0.196788 | 0.0228 | -0.0012 [-0.0072, +0.0053] |

## tennis

Rows train/val/test 21088/4933/2541.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |
|---|---:|---:|---:|---:|---:|
| baseline | 0.6238 | 0.2164 | 0.112683 | 0.0184 | +0.0000 [+0.0000, +0.0000] |
| base_plus_glicko | 0.6171 | 0.2148 | 0.132775 | 0.0206 | -0.0068 [-0.0151, -0.0003] |
| glicko_only | 0.6209 | 0.2164 | 0.175206 | 0.0285 | -0.0029 [-0.0116, +0.0043] |

## volleyball

Rows train/val/test 5394/2289/2393.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |
|---|---:|---:|---:|---:|---:|
| baseline | 0.5135 | 0.1648 | 0.083064 | 0.0363 | +0.0000 [+0.0000, +0.0000] |
| base_plus_glicko | 0.5023 | 0.1673 | 0.101696 | 0.0179 | -0.0111 [-0.0263, +0.0023] |
| glicko_only | 0.5061 | 0.1660 | 0.080968 | 0.0311 | -0.0074 [-0.0248, +0.0088] |

## esports

Rows train/val/test 4755/245/335.

| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |
|---|---:|---:|---:|---:|---:|
| baseline | 0.6756 | 0.2415 | 0.089389 | 0.0886 | +0.0000 [+0.0000, +0.0000] |
| base_plus_glicko | 0.7263 | 0.2462 | 0.047569 | 0.1137 | +0.0508 [-0.0146, +0.1368] |
| glicko_only | 0.6182 | 0.2145 | 0.223827 | 0.0762 | -0.0574 [-0.1029, -0.0137] |
