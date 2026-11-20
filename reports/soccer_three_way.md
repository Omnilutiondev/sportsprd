# Soccer three-way experiment

H/D/A target; temperature scaling fitted on validation.

| Variant | Log loss | Brier | Accuracy | Draw predicted | Draw actual | Draw AUC |
|---|---:|---:|---:|---:|---:|---:|
| test_raw | 1.0125 | 0.6064 | 0.493 | 0.2596 | 0.2624 | 0.5511 |
| test_calibrated | 1.0126 | 0.6064 | 0.493 | 0.2593 | 0.2624 | 0.5511 |
| base_rate | 1.0763 | 0.6513 | 0.4332 | 0.266 | 0.2624 | 0.5 |

Selected model: blend; temperature 0.997.
Binary home-win log loss from the three-way model: 0.6336 vs 0.6331 for the dedicated binary model.

Confusion matrix (rows actual H/D/A, columns predicted):

```json
[[7918, 2, 1631], [4108, 2, 1674], [3762, 0, 2949]]
```
