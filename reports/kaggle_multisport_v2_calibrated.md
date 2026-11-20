# sportsprd multisport v2 — calibrated experiment

Walk-forward split; test seasons only. Calibration fitted on expanding out-of-fold train+validation predictions.

| Sport | Model | Cal | Features | Test LL | Elo LL | Δ CI95 | Brier | Acc@0.5 | Acc@T | T | Slope |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| soccer | blend | platt | 22 | 0.6331 | 0.6362 | [-0.0042, -0.0018] | 0.2217 | 0.6372 | 0.6372 | 0.5 | 0.997 |
| baseball | blend | beta | 23 | 0.6794 | 0.6803 | [-0.0021, 0.0003] | 0.2432 | 0.5674 | 0.5509 | 0.55 | 1.04 |
| americanfootball | logistic | beta | 23 | 0.6259 | 0.6428 | [-0.0309, -0.0035] | 0.2185 | 0.6495 | 0.6495 | 0.48 | 1.142 |
| basketball | logistic | beta | 17 | 0.6078 | 0.6221 | [-0.0189, -0.0096] | 0.2098 | 0.672 | 0.6625 | 0.45 | 1.033 |
| rugby | blend | isotonic | 17 | 0.5459 | 0.5588 | [-0.0237, -0.0022] | 0.1831 | 0.7336 | 0.7331 | 0.495 | 1.125 |
| handball | logistic | beta | 17 | 0.5594 | 0.5769 | [-0.0245, -0.0097] | 0.1903 | 0.6978 | 0.6991 | 0.455 | 1.198 |

Acc@0.5 uses the natural threshold; Acc@T uses the threshold tuned on validation.

## Segment calibration

| Sport | Leagues calibrated | Global LL | Segmented LL | Delta | Adopt |
|---|---|---:|---:|---:|---|
| soccer | Pro League, 2. Bundesliga, Championship, League One, League Two, National League, Ligue 2, Premiership, Premier League, Ligue 1, Eredivisie, Primeira Liga, La Liga, Segunda Division, Super Lig, Bundesliga, Super League, Serie B, Serie A | 0.6331 | 0.6332 | 0.0001 | no |
| baseball | MLB | 0.6794 | 0.6794 | 0.0 | no |
| americanfootball | NFL | 0.6259 | 0.6259 | 0.0 | no |
| basketball | NBA, NBA Playoffs | 0.6078 | 0.6082 | 0.0004 | no |
| rugby | Top 14, Premiership Rugby, United Rugby Championship, Super Rugby Pacific | 0.5459 | 0.5454 | -0.0005 | no |
| handball | 1. Handball-Bundesliga, 2. Handball-Bundesliga | 0.5594 | 0.5605 | 0.0011 | no |
