# Rolling-origin shadow

Generated: 2026-11-17T13:30:27.638376Z

Expanding-window folds; test blocks are never used for fitting or calibration.
Tennis compares base + OOF isotonic with advanced + OOF isotonic.
Esports compares base legacy with advanced + 120-day decay legacy.

## esports

| Fold | Train | Test | Baseline | Advanced | Δ |
|---|---:|---:|---:|---:|---:|
| 1 | 2667 | 667 | 0.6892 | 0.6827 | -0.0066 |
| 2 | 3334 | 667 | 0.6895 | 0.7123 | +0.0228 |
| 3 | 4001 | 667 | 0.7584 | 0.7412 | -0.0172 |
| 4 | 4668 | 667 | 0.6469 | 0.6482 | +0.0013 |

Pooled delta +0.0001 [-0.0111, +0.0114]; fold wins 2/4; stable=False.

## tennis

| Fold | Train | Test | Baseline | Advanced | Δ |
|---|---:|---:|---:|---:|---:|
| 1 | 14281 | 3570 | 0.6350 | 0.6355 | +0.0006 |
| 2 | 17851 | 3570 | 0.6267 | 0.6258 | -0.0009 |
| 3 | 21421 | 3570 | 0.6294 | 0.6308 | +0.0013 |
| 4 | 24991 | 3571 | 0.6257 | 0.6255 | -0.0002 |

Pooled delta +0.0002 [-0.0010, +0.0013]; fold wins 2/4; stable=False.
