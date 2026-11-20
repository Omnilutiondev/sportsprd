# Likelihood research — 2026-11-20

Scope: port the build's prediction process into Kaggle training, test richer
features and calibration on completed events, and improve served likelihoods.

## What the build does

- Causal features: Elo, 5/10-game form, season and career match counts, rest,
  margin, cold-start flags, schedule density, streak and volatility.
- Model selection: logistic and GBM compared on a chronological validation
  window; the lower validation log loss wins.
- Calibration: isotonic on validation (legacy) or expanding out-of-fold
  isotonic/Platt/beta for tennis, volleyball and now esports.
- Gate: calibrated validation log loss must beat the base rate by 0.005;
  champion/challenger compares against the active model for the same title.

## Build experiments on completed events

| Sport | Variant | Validation LL | Test LL | Accuracy | ECE | Decision |
|---|---|---:|---:|---:|---:|---|
| Tennis | logistic/GBM blend | 0.6173 | 0.6238 | 64.4% | 0.014 | deployed |
| Esports (Dota 2) | GBM, legacy calibration | — | 0.6842 | 58.3% | 0.069 | superseded |
| Esports | blend, legacy calibration | 0.5964 | 0.6502 | 63.9% | 0.099 | improved |
| Esports | blend, OOF isotonic | 0.5964 | 0.6436 (OOF) | 65.3% | 0.086 | deployed |
| Volleyball | logistic, base features | 0.5311 | 0.4967 (OOF) | 75.6% | 0.021 | unchanged |
| Volleyball | logistic, advanced features | 0.5309 | 0.4962 (OOF) | 75.6% | 0.022 | not adopted |

The blend is a soft-voting logistic + GBM. It is selected only when its
validation log loss is lower, so sports that prefer logistic are unchanged.
Advanced features add 0.0005 log loss for volleyball and are worse for esports;
they stay research-only.

## Kaggle refactor

- Export now carries the app's advanced team features (margin, cold start,
  schedule density, streak, volatility), career and season match counts, plus
  source blocks: NFL rest/division/roof/surface/temperature/wind, baseball
  starting-pitcher rest and prior start win rate, soccer shot/corner/card form.
- Kernels auto-select numeric features with at least 20% coverage, compare
  logistic, GBM and a soft-voting blend on validation, fit calibration on
  expanding out-of-fold predictions, and report calibrated log loss, Brier,
  accuracy at 0.5, accuracy at a validation-tuned threshold, ECE and slope.
- Calibration slope is measured with a logistic fit, not OLS, because OLS
  attenuates the slope on binary outcomes.

## Kaggle holdout results

| Sport | Best model | Test LL | Elo LL | Accuracy | Slope |
|---|---|---:|---:|---:|---:|
| Soccer | CPU blend + Platt | 0.6331 | 0.6362 | 63.7% | 0.997 |
| NFL | CPU logistic + beta | 0.6259 | 0.6428 | 65.0% | 1.142 |
| Basketball | GPU MLP + Platt | 0.6053 | 0.6221 | 67.0% | 0.997 |
| Rugby | GPU MLP + Platt | 0.5333 | 0.5588 | 74.8% | 0.983 |
| Handball | CPU logistic + beta | 0.5594 | 0.5769 | 69.8% | 1.198 |
| Baseball | CPU blend + beta | 0.6794 | 0.6803 | 56.7% | 1.040 |

Five sports beat Elo with a confidence interval excluding zero; baseball is
neutral. The NFL holdout is only 719 rows.

## Leakage controls

- Features use only earlier matches.
- Calibration is fitted on train+validation out-of-fold predictions; the test
  season is untouched.
- Threshold tuning uses validation only.
- No odds, prices or post-match fields are inputs.
