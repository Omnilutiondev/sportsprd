# Kaggle training report — all twelve sports

Date: 2026-11-20
Dataset: `omnilution01/sportsprd-multisport-v3` (private, 363,630 rows)
Kernels: `sportsprd-multisport-gbm` v13 (CPU) and `sportsprd-multisport-gpu-mlp` v6 (CUDA)
Artifacts: `reports/kaggle_multisport_v3_calibrated.*`, `reports/kaggle_multisport_gpu_mlp.*`,
`reports/lean_anomaly_v3.md`, `reports/kaggle_post_event_review.*`

## Method

Every sport uses the same recipe. Features are causal (computed from earlier
matches only). The split is walk-forward: season cuts for soccer, baseball,
NFL, basketball, rugby, handball, hockey and tennis; date cuts for volleyball
and esports, where history is short. Three candidates (logistic, GBM,
soft-voting blend) are fitted on train and chosen on validation. Probabilities
are calibrated on expanding out-of-fold train+validation predictions with the
best of isotonic, Platt or beta. The untouched test seasons are scored on log
loss, Brier, AUC, accuracy and calibration slope. Every comparison against Elo
uses a 1,000-sample paired bootstrap (95% interval).

Two extra layers are tested on every sport: a **lean influence** (a transparent
factor vote blended into the probability or used to scale agreement) and a
**pre-game anomaly block** (short/long rest, congestion, cold start, neutral
site, extreme streak, extreme weather, margin volatility).

No odds, prices or post-match features are used.

## Summary

| Sport | Rows | Test rows | Best model | Cal | Test LL | Elo LL | Δ CI95 | Acc | AUC | Slope |
|---|---:|---:|---|---|---:|---:|---|---:|---:|---:|
| Soccer | 144,042 | 22,046 | CPU blend | Platt | **0.6331** | 0.6362 | [−0.0042, −0.0018] | 63.7% | 0.675 | 0.997 |
| Baseball | 61,628 | 4,859 | CPU blend | Beta | 0.6794 | 0.6803 | [−0.0021, +0.0003] | 56.7% | 0.586 | 1.040 |
| NFL | 7,411 | 719 | CPU logistic | Beta | **0.6259** | 0.6428 | [−0.0309, −0.0035] | 65.0% | 0.703 | 1.142 |
| Basketball | 33,400 | 2,619 | GPU MLP | Platt | **0.6053** | 0.6221 | [−0.0233, −0.0107] | 67.0% | 0.728 | 0.997 |
| Rugby | 5,505 | 1,982 | GPU MLP | Platt | **0.5333** | 0.5588 | [−0.0344, −0.0165] | 74.8% | 0.740 | 0.983 |
| Handball | 19,487 | 2,310 | CPU logistic | Beta | **0.5594** | 0.5769 | [−0.0245, −0.0097] | 69.8% | 0.779 | 1.198 |
| Hockey | 18,987 | 3,739 | CPU logistic | Beta | **0.6704** | 0.6727 | [−0.0041, −0.0004] | 58.0% | 0.614 | 1.070 |
| Tennis | 34,397 | 9,072 | CPU blend | Beta | **0.6238** | 0.6364 | [−0.0167, −0.0089] | 64.4% | 0.701 | 1.110 |
| Volleyball | 11,419 | 4,775 | CPU blend | Platt | **0.5308** | 0.5689 | [−0.0480, −0.0282] | 72.5% | 0.804 | 0.891 |
| Dota 2 | 8,282 | 1,080 | CPU logistic | Platt | 0.6576 | 0.6584 | [−0.0076, +0.0058] | 60.5% | 0.668 | 1.603 |
| CS2 | 15,078 | 5,471 | GPU MLP | Platt | 0.6574 | 0.6641 | [−0.0124, −0.0012] | 61.3% | 0.643 | 0.749 |
| League of Legends | 3,994 | 1,519 | GPU MLP | Platt | **0.6227** | 0.6846 | [−0.0806, −0.0410] | 67.1% | 0.723 | 0.673 |

Bold = the model beats Elo with an interval excluding zero. Baseball, Dota 2
and CS2 (CPU) are statistically neutral; CS2's GPU MLP clears. Best model per
sport is the lower of CPU and GPU test log loss; tennis now favors the CPU
blend (0.6238 vs 0.6253) after the v4 surface block.

## Per-sport notes

### Soccer (144,042 rows; 2000–2026)
Blend + Platt, 0.6331 vs Elo 0.6362, 63.7% accuracy, AUC 0.675, slope 0.997.
The edge is real but small; draws remain the error driver. The three-way head
(EXP-30) is well calibrated but does not beat the binary model on the served
metric, so binary stays. Lean neutral, anomalies neutral.

### Baseball (61,628 rows; 2000–2025)
Blend + beta, 0.6794 vs 0.6803; the interval includes zero. 56.7% accuracy,
AUC 0.586 — close to the information ceiling without starting-pitcher and
bullpen data. The post-event review finds 2,067 coin-flip games and almost no
high-confidence misses. Not a candidate.

### NFL (7,411 rows; 1999–2026)
Logistic + beta, 0.6259 vs 0.6428, 65.0% accuracy, AUC 0.703, slope 1.142.
Only 719 test rows, so the interval is wide; the nflverse injury block
(EXP-31) adds a further 0.6204 vs 0.6294 and is the strongest availability
result in the program. Depth charts and referees add nothing (EXP-34).
Lean and anomalies neutral.

### Basketball (33,400 rows; 2000–2026)
GPU MLP + Platt, 0.6053 vs 0.6221, 67.0% accuracy, AUC 0.728, slope 0.997.
The anomaly block clears (0.6071 vs 0.6078), the only sport where it does so
without also clearing the lean. The official injury report (EXP-23) does not
add value as unweighted counts; a minutes-weighted version is next.

### Rugby (5,505 rows; 2018–2026)
GPU MLP + Platt, 0.5333 vs 0.5588, 74.8% accuracy, AUC 0.740, slope 0.983.
The strongest team-sport result. It is also the only sport where both extra
layers clear: lean 0.5422 vs 0.5459 and anomalies 0.5411 vs 0.5459. A combined
test is the natural next step.

### Handball (19,487 rows; 1966–2026)
Logistic + beta, 0.5594 vs 0.5769, 69.8% accuracy, AUC 0.779, slope 1.198
(edge of the 0.8–1.2 band). The lean clears (0.5573 vs 0.5594); anomalies are
neutral. 2. HBL is the weakest league; draws remain a review tag.

### Hockey (18,987 rows; 2017–2026)
Logistic + beta, 0.6704 vs 0.6727, 58.0% accuracy, AUC 0.614, slope 1.070.
The weakest accuracy of the team sports, consistent with hockey's variance.
The lean is marginal (CI [−0.0012, 0.0000]); anomalies are neutral. This is
the build's flagship sport, so the thin edge matters: the app model and the
Kaggle model agree on direction but the information ceiling is low.

### Tennis (34,397 rows; 2020–2026)
CPU blend + beta, 0.6238 vs 0.6364, 64.4% accuracy, AUC 0.701, slope 1.110.
The v4 surface and handedness block (court one-hots, per-surface Elo, 95%
handedness coverage) improved the CPU model from 0.6254; the GPU MLP is
unchanged at 0.6253, so the CPU blend is now the best tennis model. Lean and
anomalies are marginal.

### Volleyball (11,419 rows; 2024–2026)
CPU blend + Platt, 0.5308 vs 0.5689, 72.5% accuracy, AUC 0.804, slope 0.891.
The largest gain over Elo of any sport, on the shortest history. Both extra
layers make it worse (lean +0.001 to +0.005, anomalies +0.0005 to +0.0027), so
the model stays plain. The build's served volleyball model already matches
this family.

### Dota 2 (8,282 rows; 2025-12 to 2026-11)
CPU logistic + Platt, 0.6576 vs 0.6584 — neutral. Only 1,080 test rows and a
slope of 1.603, so probabilities are under-confident and unstable. Anomalies
make it worse. The GPU MLP is worse than Elo. Not a candidate yet; needs more
history before any conclusion.

### CS2 (15,078 rows; 2021–2026)
GPU MLP + Platt, 0.6574 vs 0.6641, 61.3% accuracy, AUC 0.643, slope 0.749.
The GPU clears; the CPU logistic is neutral. Calibration slope is low
(over-confident), so the beta/isotonic choice matters. The anomaly block
clears strongly (0.6552 vs 0.6618); the lean makes it worse.

### League of Legends (3,994 rows; 2020–2026)
GPU MLP + Platt, 0.6227 vs 0.6846, 67.1% accuracy, AUC 0.723, slope 0.673.
The largest log-loss gain over Elo (0.062), but the slope shows over-confidence
and the test set is small (1,519). Both extra layers clear: lean 0.6220 and
anomalies 0.6189. The title-specific model is promising but needs calibration
work before promotion.

## Cross-sport findings

1. **All twelve sports beat Elo numerically; nine clear the interval.**
   Baseball, Dota 2 and CS2 (CPU) are statistically neutral; CS2's GPU MLP
   clears, so only baseball and Dota 2 remain neutral on the best model.
2. **Calibration is the differentiator.** Soccer, basketball, rugby, hockey
   and tennis sit inside the 0.8–1.2 slope band. Handball is at the edge;
   volleyball is slightly low; Dota 2 (1.60), CS2 (0.76) and LoL (0.67) are
   outside and should not be served without recalibration.
3. **The GPU MLP is not uniformly better.** It wins for basketball, rugby,
   CS2 and LoL; the CPU logistic/blend wins for soccer, baseball, NFL,
   handball, hockey, tennis, volleyball and Dota 2.
4. **The lean helps where the model is weaker or the factor vote is more
   informative** (rugby, handball, LoL). It hurts where the model is already
   strong and the lean duplicates its inputs (volleyball, CS2).
5. **Anomalies help a different set** (basketball, rugby, CS2, LoL). Rugby and
   LoL pass both layers; the combination is untested.
6. **The build's served sports do not clear the lean gate** (hockey marginal,
   tennis neutral, volleyball worse, Dota 2 neutral), which is why live
   probabilities remain model-only.

## Caveats

- Test sets range from 719 (NFL) to 22,046 (soccer). Small-holdout results
  (NFL, Dota 2, LoL, rugby) need another season before promotion.
- Esports calibration is the weakest part of the program; the slope, not the
  log loss, is the blocking issue.
- Hockey and baseball have low accuracy by nature; their value is calibrated
  probabilities, not hit rate.
- Volleyball and esports use date splits, so their train windows are short and
  not directly comparable to the season-split sports.
- No sport has a production adapter or served model from Kaggle. These are
  research candidates; promotion needs the app's champion/challenger gate and
  human approval.

## Recommended next tests

1. Combine the passing lean and anomaly layers for rugby and LoL and check
   whether the gain is additive.
2. Minutes-weighted NBA availability (EXP-23 follow-up).
3. Surface and handedness blocks for tennis.
4. Recalibrate esports with a longer holdout and a slope constraint before any
   promotion packet.
5. Keep hockey on the model-only path; revisit only with goalie and special
   teams data.
