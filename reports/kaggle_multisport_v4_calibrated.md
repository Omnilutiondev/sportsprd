# sportsprd multisport v3 — calibrated experiment

Walk-forward split; test seasons only. Calibration fitted on expanding out-of-fold train+validation predictions.

| Sport | Model | Cal | Features | Test LL | Elo LL | Δ CI95 | Brier | Acc@0.5 | Acc@T | T | Slope |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| soccer | blend | platt | 22 | 0.6331 | 0.6362 | [-0.0042, -0.0018] | 0.2217 | 0.6372 | 0.6372 | 0.5 | 0.997 |
| baseball | blend | beta | 23 | 0.6794 | 0.6803 | [-0.0021, 0.0003] | 0.2432 | 0.5674 | 0.5509 | 0.55 | 1.04 |
| americanfootball | logistic | beta | 23 | 0.6259 | 0.6428 | [-0.0309, -0.0035] | 0.2185 | 0.6495 | 0.6495 | 0.48 | 1.142 |
| basketball | logistic | beta | 17 | 0.6078 | 0.6221 | [-0.0189, -0.0096] | 0.2098 | 0.672 | 0.6625 | 0.45 | 1.033 |
| rugby | blend | isotonic | 17 | 0.5459 | 0.5588 | [-0.0237, -0.0022] | 0.1831 | 0.7336 | 0.7331 | 0.495 | 1.125 |
| handball | logistic | beta | 17 | 0.5594 | 0.5769 | [-0.0245, -0.0097] | 0.1903 | 0.6978 | 0.6991 | 0.455 | 1.198 |
| hockey | logistic | beta | 17 | 0.6704 | 0.6727 | [-0.0041, -0.0004] | 0.2388 | 0.5798 | 0.5595 | 0.41 | 1.07 |
| tennis | blend | beta | 28 | 0.6238 | 0.6364 | [-0.0167, -0.0089] | 0.2176 | 0.6443 | 0.6437 | 0.535 | 1.11 |
| volleyball | blend | platt | 17 | 0.5308 | 0.5689 | [-0.048, -0.0282] | 0.1789 | 0.7248 | 0.7248 | 0.48 | 0.891 |
| esports_dota2 | logistic | platt | 17 | 0.6576 | 0.6584 | [-0.0076, 0.0058] | 0.2326 | 0.6046 | 0.5981 | 0.455 | 1.603 |
| esports_cs2 | logistic | isotonic | 17 | 0.6618 | 0.6641 | [-0.0096, 0.0069] | 0.2314 | 0.6167 | 0.6167 | 0.495 | 0.759 |
| esports_lol | logistic | beta | 17 | 0.6266 | 0.6846 | [-0.0744, -0.0409] | 0.2151 | 0.6623 | 0.6577 | 0.54 | 0.691 |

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
| hockey | DEL, Liiga, SHL, NHL | 0.6704 | 0.6692 | -0.0012 | no |
| tennis | ATP, WTA | 0.6238 | 0.6238 | 0.0 | no |
| volleyball | NCAA | 0.5308 | 0.5308 | 0.0 | no |
| esports_dota2 | none | 0.6576 | 0.6576 | 0.0 | no |
| esports_cs2 | Season 1 2026 | 0.6618 | 0.6618 | 0.0 | no |
| esports_lol | none | 0.6266 | 0.6266 | 0.0 | no |

## Lean influence on the final probability

A transparent factor vote (Elo, form, win rate, margin, rest, schedule load)
is blended into the calibrated model probability, with the weight and the
agreement-scale strength tuned on validation. A negative delta means the
lean-adjusted probability is better than the model alone.

| Sport | Coverage | Agreement | Method | Weight/Lambda | Lean LL | Δ vs model CI95 |
|---|---:|---:|---|---:|---:|---|
| soccer | 0.9962 | 0.7266 | blend | 0.05 | 0.6332 | [-0.0001, 0.0003] |
| baseball | 0.9992 | 0.7244 | blend | 0.15 | 0.6798 | [-0.0002, 0.0009] |
| americanfootball | 0.9917 | 0.8192 | agreement_scale | 0.15 | 0.625 | [-0.002, 0.0003] |
| basketball | 0.9985 | 0.7957 | agreement_scale | 0.2 | 0.608 | [-0.0009, 0.0013] |
| rugby | 0.9915 | 0.6917 | agreement_scale | 0.5 | 0.5422 | [-0.0058, -0.0014] |
| handball | 0.9931 | 0.8225 | agreement_scale | 0.3 | 0.5573 | [-0.0036, -0.0006] |
| hockey | 0.9952 | 0.7023 | blend | 0.1 | 0.6698 | [-0.0012, 0.0] |
| tennis | 0.9618 | 0.7343 | agreement_scale | 0.25 | 0.6233 | [-0.0009, 0.0] |
| volleyball | 0.9919 | 0.792 | agreement_scale | 0.5 | 0.5339 | [0.001, 0.0052] |
| esports_dota2 | 0.9273 | 0.8139 | agreement_scale | 0.5 | 0.6558 | [-0.0039, 0.0002] |
| esports_cs2 | 0.9693 | 0.6715 | agreement_scale | 0.5 | 0.6659 | [0.002, 0.0067] |
| esports_lol | 0.9807 | 0.7986 | blend | 0.05 | 0.622 | [-0.0067, -0.0025] |

## Pre-game anomaly block

Recurring situational anomalies (short/long rest, congestion, cold start,
neutral site, extreme streak, weather, volatility) are added to the model
and tested against the same calibrated baseline.

| Sport | Model | Flags | Test LL | Δ vs model CI95 |
|---|---|---:|---:|---|
| soccer | blend | 8 | 0.6332 | [0.0, 0.0001] |
| baseball | blend | 8 | 0.6794 | [-0.0002, 0.0002] |
| americanfootball | logistic | 8 | 0.6253 | [-0.0021, 0.001] |
| basketball | logistic | 8 | 0.6071 | [-0.0014, -0.0002] |
| rugby | blend | 8 | 0.5411 | [-0.0084, -0.0013] |
| handball | logistic | 8 | 0.5595 | [-0.0004, 0.0005] |
| hockey | logistic | 8 | 0.6706 | [-0.0004, 0.0009] |
| tennis | blend | 8 | 0.6237 | [-0.0002, 0.0] |
| volleyball | blend | 8 | 0.5324 | [0.0005, 0.0027] |
| esports_dota2 | logistic | 8 | 0.6593 | [0.0003, 0.0032] |
| esports_cs2 | blend | 8 | 0.6552 | [-0.0149, -0.0001] |
| esports_lol | logistic | 8 | 0.6189 | [-0.0115, -0.004] |

## Combined lean + anomaly

The lean layer is applied on top of the anomaly model's calibrated
probabilities. A negative delta means the combination beats anomalies alone.

| Sport | Combined LL | Δ vs anomaly CI95 |
|---|---:|---|
| soccer | 0.6333 | [-0.0001, 0.0003] |
| baseball | 0.6798 | [-0.0002, 0.0009] |
| americanfootball | 0.624 | [-0.0028, 0.0003] |
| basketball | 0.6071 | [-0.001, 0.0012] |
| rugby | 0.5374 | [-0.0057, -0.0015] |
| handball | 0.5573 | [-0.0036, -0.0007] |
| hockey | 0.6703 | [-0.0006, -0.0] |
| tennis | 0.6232 | [-0.0009, 0.0] |
| volleyball | 0.5358 | [0.0013, 0.0055] |
| esports_dota2 | 0.6626 | [0.0009, 0.0058] |
| esports_cs2 | 0.6561 | [0.0001, 0.0018] |
| esports_lol | 0.6158 | [-0.0048, -0.0013] |

## Slope-constrained calibration

The calibrated probabilities are rescaled by the out-of-fold calibration
slope. This is the recommended fix where the served slope falls outside
0.8-1.2 (Dota 2, CS2, LoL).

| Sport | OOF slope | Test LL | Constrained LL | Constrained slope |
|---|---:|---:|---:|---:|
| soccer | 0.997 | 0.6331 | 0.6331 | 0.999 |
| baseball | 1.108 | 0.6794 | 0.6795 | 0.939 |
| americanfootball | 0.994 | 0.6259 | 0.6259 | 1.148 |
| basketball | 0.939 | 0.6078 | 0.608 | 1.099 |
| rugby | 1.127 | 0.5459 | 0.5424 | 0.998 |
| handball | 1.021 | 0.5594 | 0.5589 | 1.174 |
| hockey | 0.975 | 0.6704 | 0.6704 | 1.098 |
| tennis | 1.04 | 0.6238 | 0.6234 | 1.067 |
| volleyball | 1.2 | 0.5308 | 0.5414 | 0.742 |
| esports_dota2 | 1.293 | 0.6576 | 0.6537 | 1.241 |
| esports_cs2 | 1.141 | 0.6618 | 0.665 | 0.665 |
| esports_lol | 0.97 | 0.6266 | 0.6249 | 0.713 |
