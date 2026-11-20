# Kaggle champion configurations (v4)

What currently works, per sport, and what is deliberately left off. A layer is
listed only when it cleared its pre-registered interval on the untouched test.

| Sport | Model | Calibration | Extra layers | Test LL | Status |
|---|---|---|---:|---|
| Soccer | CPU blend | Platt | none | 0.6331 | research candidate |
| Baseball | CPU blend | Beta | none | 0.6794 | neutral, not a candidate |
| NFL | CPU logistic | Beta | injury block (EXP-31) | 0.6204 | candidate, small holdout |
| Basketball | GPU MLP | Platt | anomaly block | 0.6071 | candidate |
| Rugby | GPU MLP | Platt | lean + anomaly combined | 0.5374 | strongest candidate |
| Handball | CPU logistic | Beta | lean | 0.5573 | candidate |
| Hockey | CPU logistic | Beta | none | 0.6704 | thin edge, model-only |
| Tennis | CPU blend | Beta | surface Elo + handedness | 0.6238 | candidate |
| Volleyball | CPU blend | Platt | none | 0.5308 | candidate |
| Dota 2 | CPU logistic | Platt | none | 0.6576 | neutral, blocked |
| CS2 | GPU MLP | Platt | anomaly block | 0.6517 (long holdout) | candidate, in-band slope |
| LoL | GPU MLP | Platt | lean + anomaly combined | 0.6158 | blocked on calibration |

## Layers that did not generalize

- League-specific calibration (EXP-29).
- NBA availability, unweighted (EXP-23) and minutes-weighted (EXP-37).
- NFL depth charts and referee tendency (EXP-34).
- Lean for volleyball and CS2; anomalies for volleyball and Dota 2.
- Global slope rescaling: helps rugby/handball/tennis, hurts CS2/volleyball.
- Cold-start priors, career features and shrinkage (EXP-41): validation prefers
  v4, and the shrink factor chose no adjustment.
- Two-stage soccer draw model (EXP-42): 1.0475 three-way vs 1.0126 softmax, and
  a worse binary transfer.
- Margin-weighted Elo (EXP-43), league base rates and H2H (EXP-44), and
  prior-season hockey quality (EXP-45): all fail validation.
- CPU+GPU ensemble (EXP-47): never beats the better single model.
- Tuned logistic/GBM weight (EXP-48): marginal and the calibration validation
  regresses.
- Baseball pitcher/team quality (EXP-46) is directionally positive but its
  interval includes zero; not adopted.

## Build sports

None of hockey, tennis, volleyball or Dota 2 clears the lean gate for served
probabilities. Tennis has the strongest case for later adoption (surface block
improves the model), but it has not been wired live.

## Guardrails

No odds or prices; causal features only; walk-forward splits; a layer enters
this table only after a paired-bootstrap interval excluding zero on the
untouched holdout. Promotion still needs the app's champion/challenger gate and
human approval.
