# Follow-up experiments (EXP-37 to EXP-40)

Date: 2026-11-20
Dataset: `omnilution01/sportsprd-multisport-v4` (12 sports; tennis surface and
handedness added)
Kernels: `sportsprd-multisport-gbm` v14, `sportsprd-multisport-gpu-mlp` v7
Artifacts: `reports/kaggle_multisport_v4_calibrated.*`,
`reports/long_holdout_esports.*`, `reports/nba_minutes_weighted.*`

## 1. Minutes-weighted NBA availability (EXP-37) — rejected

Reported players were matched to prior-season average minutes from `nba_api`
player game logs (2017-18 to 2024-25). Match rate 89.5% after league-wide name
matching. The availability block became a minutes-weighted burden plus a
star-out flag.

| Variant | Test LL | Accuracy | AUC |
|---|---:|---:|---:|
| Base | 0.6080 | 66.85% | 0.726 |
| Minutes-weighted | 0.6080 | 66.85% | 0.725 |

CI [−0.0017, +0.0015]. Star weighting does not rescue the NBA report; day-of
statuses are noisy and the base model already absorbs season-long absences.

## 2. Tennis surface and handedness (EXP-38) — passed

v4 adds court one-hots (hard 60%, clay 29%, grass 10%), per-surface Elo and
match counts (99.4% coverage), a surface cold-start flag, and handedness (95%
coverage on matched players).

| Variant | Test LL | Accuracy | AUC | Slope |
|---|---:|---:|---:|---:|
| v3 tennis | 0.6254 | 63.98% | 0.702 | 1.089 |
| v4 tennis | **0.6238** | 64.43% | 0.701 | 1.110 |

The gain is small (0.0016) but consistent across CPU models; the GPU MLP is
unchanged at 0.6253, so the CPU blend is now the best tennis model. Calibration
stays inside the band.

## 3. Combined lean + anomaly (EXP-40) — passed for rugby, LoL, handball

The lean layer is applied on top of the anomaly model's probabilities.

| Sport | Anomaly LL | Combined LL | Δ CI95 | Verdict |
|---|---:|---:|---|---|
| Rugby | 0.5411 | **0.5374** | [−0.0057, −0.0015] | additive |
| LoL | 0.6189 | **0.6158** | [−0.0048, −0.0013] | additive |
| Handball | 0.5595 | **0.5573** | [−0.0036, −0.0007] | additive (equals lean alone) |
| Hockey | 0.6706 | 0.6703 | [−0.0006, 0.0000] | marginal |
| Tennis | 0.6237 | 0.6232 | [−0.0009, 0.0000] | marginal |
| Volleyball | 0.5324 | 0.5358 | [+0.0013, +0.0055] | worse |
| Dota 2 | 0.6593 | 0.6626 | [+0.0009, +0.0058] | worse |
| CS2 | 0.6552 | 0.6561 | [+0.0001, +0.0018] | worse |

Rugby reaches 0.5374, the best team-sport result in the program. The
combination is additive for rugby and LoL; for handball it matches the lean
alone, so the anomaly block adds nothing there.

## 4. Esports long holdout and slope constraint (EXP-39) — partially passed

A chronological 40/15/45 split gives a longer test than the default. The
calibrated probabilities are also rescaled by the check-set slope.

| Sport | Test rows | Test LL | Elo LL | Δ CI95 | Slope | Constrained LL | Constrained slope |
|---|---:|---:|---:|---|---:|---:|---:|
| Dota 2 | 3,727 | 0.6718 | 0.6728 | [−0.0046, +0.0022] | 1.436 | 0.6713 | 1.354 |
| CS2 | 6,786 | **0.6517** | 0.6627 | [−0.0151, −0.0073] | **0.828** | 0.6528 | 0.783 |
| LoL | 1,798 | **0.6493** | 0.6835 | [−0.0472, −0.0211] | 0.561 | 0.6564 | 0.529 |

CS2 is the only esports title that both beats Elo and calibrates inside the
0.8–1.2 band on the longer test. Dota 2 and LoL remain outside the band, and
the post-hoc slope rescaling does not fix them (it slightly helps Dota 2 and
hurts LoL and CS2). This blocks any Dota 2 or LoL promotion packet until the
calibration is rebuilt on more history or a different label.

The slope rescaling is not a global fix: on the main holdout it helps rugby
(0.5424, slope 0.998), handball (0.5589, 1.174) and tennis (0.6234, 1.067),
but hurts volleyball (0.5414) and CS2 (0.6650). Apply only where the
check-set slope is inside the band and the test confirms it.

## Net result

- Adopted in research: tennis surface/handedness; combined lean+anomaly for
  rugby and LoL; CS2 as the only esports promotion candidate.
- Rejected: minutes-weighted NBA availability; slope rescaling as a global
  calibration fix; Dota 2 and LoL promotion.
- The build's served sports remain model-only: hockey and tennis are marginal
  or neutral, volleyball and Dota 2 get worse with the extra layers.
