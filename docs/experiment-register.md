# Experiment Register

Date: 2026-11-19
Owner: Research Pod
Status values: `proposed`, `running`, `passed`, `rejected`, `deployed`, `monitoring`.

Every experiment states its hypothesis, split, metric and pass gate before it
runs. A result clears only on the pre-registered holdout. Promotion stays with
MLOps and the Product Owner.

| ID | Hypothesis | Data and split | Metric and gate | Status | Result | Decision |
|---|---|---|---|---|---|---|
| EXP-01 | Lean strength should be computed over available checks, not diluted by missing ones | Settled predictions, live board | Coverage reported separately; strength shrunk by available weight | deployed | Lean coverage 5–7% is now shown next to strength; a 5% coverage event no longer reads as a 5% Lean | Shipped in `c51a884` |
| EXP-02 | Totals can be published once discrimination clears a bar | Walk-forward per sport | Test AUC ≥ 0.58, Brier ≤ 0.235, calibration slope 0.8–1.2 | monitoring | Hockey totals test AUC 0.5845, Brier 0.2443; validation log loss does not beat base | Totals stay `shadow` |
| EXP-03 | Pooling NHL, SHL/Liiga/DEL and AIHL with league identity improves hockey | Chronological hockey archive; validation through 2024-12-31, test after | Validation and test log loss; AUC | deployed | Validation 0.66889 vs 0.66994; test log loss 0.66947 vs 0.67705; AUC 0.6156 vs 0.5974 | Active in `f0d9bd4` |
| EXP-04 | Handedness features improve tennis when known | Sackmann archive; hands known for 27% ATP, 10% WTA | Test log loss and AUC on the same split | deployed | Full test log loss 0.62671 (unchanged), AUC 0.70186 vs 0.70224; known-hand subset also neutral | Kept as neutral features; revisit when coverage rises |
| EXP-05 | Rest gap and late-season load can replace uncomputable volleyball factors | Volleyball events with completed history | Item availability and directional detail | deployed | Factor availability 3/7, up from 1/7 | Active in `bd284f0` |
| EXP-06 | Roster continuity separates esports sides | OpenDota match details, 5 recent maps per team | `lineup_stability` populated for both sides | monitoring | Live profiles show 40% vs 100% continuity; 24-hour refresh builds coverage | Checklist item active; model feature deferred |
| EXP-07 | A multi-sport Kaggle MLP beats the app models | Kaggle multi-sport dataset, backtested | App log loss minus MLP log loss; positive means worse | rejected | Hockey −0.0001, tennis +0.0043, volleyball +0.0155, esports +0.0155 | Keep app models; see `reports/kaggle_multisport_backtest.md` |
| EXP-08 | Glicko-2 rating features improve tennis | Expanding folds | Stable gain across folds | rejected | Single-holdout gain; pooled rolling-origin result near zero | No live use |
| EXP-09 | Advanced features plus time decay improve team sports | Expanding folds | Stable gain across folds | rejected | No stable gain; 2/4 fold wins | Base features retained |
| EXP-10 | Adaptive beta calibration improves served probabilities | Settled predictions, 150-row minimum | Held-out log-loss improvement | monitoring | Tennis −0.0064, volleyball −0.0183; hockey and esports not significant | Shadow mode until the gate and approval |
| EXP-11 | Per-surface tennis calibration helps | Surface segments | Better than global calibration | rejected | Overfits; worse than global | Not used |
| EXP-12 | Advanced tennis stats with out-of-fold calibration help | Expanding folds | Stable gain across folds | rejected | Neutral across folds | Base features retained |

## Proposed next

| ID | Hypothesis | Gate | Notes |
|---|---|---|---|
| EXP-13 | Tennis hand features help once coverage passes 60% | Test log loss improves by 0.002 with AUC not worse | Needs a second handedness source |
| EXP-14 | Esports lineup stability and title partition improve Dota 2 | Validation log loss improves by 0.002 | Requires esports-specific feature builder and retrain |
| EXP-15 | Volleyball rest and load factors carry directional signal | Lean direction agrees with outcome above 55% on settled rows | Measure before any model feature |
| EXP-16 | Kaggle multi-sport dataset adds value as external pre-training | Promotion packet clears the existing walk-forward gate | Private dataset; no keys in kernels |

## Reporting rules

- Record the split dates, row counts and the exact gate before running.
- Report both validation and holdout numbers; a validation-only win is not a pass.
- Negative results stay in the register; they are the evidence for not repeating
  the work.
- Link the report artifact (`reports/*.md` or `reports/*.json`) in the result.
