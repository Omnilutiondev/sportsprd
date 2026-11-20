# Lean influence and pre-game anomaly block (EXP-35, EXP-36)

Dataset: `omnilution01/sportsprd-multisport-v3`, 12 sports, 363,630 rows.
Kernel: `omnilution01/sportsprd-multisport-gbm` version 13. Test seasons only;
every comparison is paired on the same holdout against the calibrated model.

## Lean influence

The lean is a transparent vote over standardized shared factors (Elo, form,
win rate, margin, rest, schedule load). Coverage is the share of factors
available; agreement is the share of events where the lean and the model point
the same way. The method (blend or agreement scale) and its strength are chosen
on validation; the table reports the untouched test result.

| Sport | Coverage | Agreement | Method | Weight/λ | Model LL | Lean LL | Δ CI95 | Verdict |
|---|---:|---:|---|---:|---:|---:|---|---|
| soccer | 0.996 | 0.727 | blend | 0.05 | 0.6331 | 0.6332 | [−0.0001, +0.0003] | neutral |
| baseball | 0.999 | 0.724 | blend | 0.15 | 0.6794 | 0.6798 | [−0.0002, +0.0009] | neutral |
| NFL | 0.992 | 0.819 | agreement scale | 0.15 | 0.6259 | 0.6250 | [−0.0020, +0.0003] | neutral |
| basketball | 0.999 | 0.796 | agreement scale | 0.20 | 0.6078 | 0.6080 | [−0.0009, +0.0013] | neutral |
| rugby | 0.992 | 0.692 | agreement scale | 0.50 | 0.5459 | 0.5422 | [−0.0058, −0.0014] | **passes** |
| handball | 0.993 | 0.823 | agreement scale | 0.30 | 0.5594 | 0.5573 | [−0.0036, −0.0006] | **passes** |
| hockey | 0.995 | 0.702 | blend | 0.10 | 0.6704 | 0.6698 | [−0.0012, 0.0000] | marginal |
| tennis | 0.962 | 0.738 | agreement scale | 0.15 | 0.6254 | 0.6253 | [−0.0004, +0.0002] | neutral |
| volleyball | 0.992 | 0.792 | agreement scale | 0.50 | 0.5308 | 0.5339 | [+0.0010, +0.0052] | worse |
| Dota 2 | 0.927 | 0.814 | agreement scale | 0.50 | 0.6576 | 0.6558 | [−0.0039, +0.0002] | neutral |
| CS2 | 0.969 | 0.672 | agreement scale | 0.50 | 0.6618 | 0.6659 | [+0.0020, +0.0067] | worse |
| LoL | 0.981 | 0.799 | blend | 0.05 | 0.6266 | 0.6220 | [−0.0067, −0.0025] | **passes** |

The lean helps where the factor vote is informative and the model has less
signal: rugby, handball and LoL. It hurts volleyball and CS2, where the model
is already well calibrated and the lean duplicates its inputs. Hockey is
marginal: the interval touches zero.

## Pre-game anomaly block

Flags: short rest, long rest, congestion, cold start, neutral site, extreme
streak, extreme weather, high margin volatility. The block is added to the
model and compared with the same calibrated baseline.

| Sport | Model | Model LL | Anomaly LL | Δ CI95 | Verdict |
|---|---|---:|---:|---|---|
| soccer | blend | 0.6331 | 0.6332 | [0.0000, +0.0001] | neutral |
| baseball | blend | 0.6794 | 0.6794 | [−0.0002, +0.0002] | neutral |
| NFL | logistic | 0.6259 | 0.6253 | [−0.0021, +0.0010] | neutral |
| basketball | logistic | 0.6078 | 0.6071 | [−0.0014, −0.0002] | **passes** |
| rugby | blend | 0.5459 | 0.5411 | [−0.0084, −0.0013] | **passes** |
| handball | logistic | 0.5594 | 0.5595 | [−0.0004, +0.0005] | neutral |
| hockey | logistic | 0.6704 | 0.6706 | [−0.0004, +0.0009] | neutral |
| tennis | blend | 0.6254 | 0.6254 | [−0.0009, +0.0009] | neutral |
| volleyball | blend | 0.5308 | 0.5324 | [+0.0005, +0.0027] | worse |
| Dota 2 | logistic | 0.6576 | 0.6593 | [+0.0003, +0.0032] | worse |
| CS2 | blend | 0.6618 | 0.6552 | [−0.0149, −0.0001] | **passes** |
| LoL | logistic | 0.6266 | 0.6189 | [−0.0115, −0.0040] | **passes** |

## What this means

- **Adopt in research:** lean for rugby, handball and LoL; anomalies for
  basketball, rugby, CS2 and LoL. Rugby and LoL pass both.
- **Do not adopt:** lean for volleyball and CS2; anomalies for volleyball and
  Dota 2. Both make the holdout worse.
- **Build sports:** the served sports are hockey, tennis, volleyball and Dota 2.
  None clears the lean gate (hockey is marginal), so the app's served
  probabilities stay model-only. Tennis and hockey are neutral; volleyball is
  worse. This is the evidence needed before any live change.
- **Next test:** combine the passing lean and anomaly layers for rugby and LoL,
  and check whether the combination is additive or redundant.
