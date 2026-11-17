# Glicko-2 rolling-origin shadow

Generated: 2026-11-17T13:50:33.032985Z

Tennis: base vs base + Glicko, both with OOF isotonic calibration.
Esports: base vs Glicko-only, both with legacy isotonic calibration.

## tennis

| Fold | Train | Test | Baseline | Candidate | Δ |
|---|---:|---:|---:|---:|---:|
| 1 | 14281 | 3570 | 0.6259 | 0.6255 | -0.0004 |
| 2 | 17851 | 3570 | 0.6195 | 0.6207 | +0.0011 |
| 3 | 21421 | 3570 | 0.6261 | 0.6261 | -0.0000 |
| 4 | 24991 | 3571 | 0.6227 | 0.6221 | -0.0006 |

Pooled delta +0.0000 [-0.0019, +0.0023]; fold wins 3/4; stable=False.

## esports

| Fold | Train | Test | Baseline | Candidate | Δ |
|---|---:|---:|---:|---:|---:|
| 1 | 2667 | 667 | 0.6892 | 0.6941 | +0.0049 |
| 2 | 3334 | 667 | 0.6895 | 0.6992 | +0.0097 |
| 3 | 4001 | 667 | 0.7584 | 0.7012 | -0.0572 |
| 4 | 4668 | 667 | 0.6469 | 0.6375 | -0.0094 |

Pooled delta -0.0130 [-0.0370, +0.0096]; fold wins 2/4; stable=False.
