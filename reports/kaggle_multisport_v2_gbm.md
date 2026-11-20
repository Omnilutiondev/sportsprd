# sportsprd multisport v2 — GBM experiment

Walk-forward split; test seasons only. Lower log loss is better.

| Sport | Test rows | Constant LL | Elo LL | GBM LL | GBM−Elo CI95 | GBM AUC | Elo AUC | GBM slope |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| soccer | 22046 | 0.6846 | 0.6362 | 0.6361 | [-0.0009, 0.0009] | 0.6691 | 0.6695 | 0.984 |
| baseball | 4859 | 0.6912 | 0.6803 | 0.6816 | [-0.0002, 0.0028] | 0.5783 | 0.5814 | 0.973 |
| americanfootball | 719 | 0.6944 | 0.6428 | 0.6396 | [-0.0255, 0.0206] | 0.6926 | 0.6849 | 0.781 |
| basketball | 2619 | 0.6917 | 0.6221 | 0.617 | [-0.0087, -0.0015] | 0.7173 | 0.7095 | 1.074 |
| rugby | 1982 | 0.6194 | 0.5588 | 0.6446 | [0.0662, 0.1066] | 0.6649 | 0.7251 | 0.406 |
| handball | 2310 | 0.6957 | 0.5769 | 0.5778 | [-0.0048, 0.0069] | 0.7647 | 0.7684 | 1.007 |

A sport is a candidate only when the GBM−Elo confidence interval excludes
zero on the negative side and the calibration slope sits in 0.8–1.2.
