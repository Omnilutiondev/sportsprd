# Experiment Register

Date: 2026-11-20
Owner: Research Pod
Status values: `proposed`, `running`, `passed`, `rejected`, `deployed`, `monitoring`.

Every experiment states its hypothesis, split, metric and pass gate before it
runs. A result clears only on the pre-registered holdout. Promotion stays with
MLOps and the Product Owner.

| ID | Hypothesis | Data and split | Metric and gate | Status | Result | Decision |
|---|---|---|---|---|---|---|
| EXP-01 | Lean strength should be computed over available checks, not diluted by missing ones | Settled predictions, live board | Coverage reported separately; strength shrunk by available weight | deployed | Lean coverage 5–7% is now shown next to strength; a 5% coverage event no longer reads as a 5% Lean | Shipped in `c51a884` |
| EXP-02 | Totals can be published once discrimination clears a bar | Walk-forward per sport | Test AUC ≥ 0.58, Brier ≤ 0.235, calibration slope 0.8–1.2 | rejected | Hockey AUC 0.5845 but Brier 0.2443; tennis AUC 0.528/Brier 0.245; volleyball 0.540/0.245; Dota 2 0.512/0.257 | All totals stay `shadow`; revisit with new features |
| EXP-03 | Pooling NHL, SHL/Liiga/DEL and AIHL with league identity improves hockey | Chronological hockey archive; validation through 2024-12-31, test after | Validation and test log loss; AUC | deployed | Validation 0.66889 vs 0.66994; test log loss 0.66947 vs 0.67705; AUC 0.6156 vs 0.5974 | Active in `f0d9bd4` |
| EXP-04 | Handedness features improve tennis when known | Sackmann archive; hands known for 27% ATP, 10% WTA | Test log loss and AUC on the same split | deployed | Full test log loss 0.62671 (unchanged), AUC 0.70186 vs 0.70224; known-hand subset also neutral | Kept as neutral features; revisit when coverage rises |
| EXP-05 | Rest gap and late-season load can replace uncomputable volleyball factors | 11,400 settled volleyball events | Lean direction beats the home-advantage baseline | rejected | Rest edge 44.1% accuracy over 1,752 leans; late-season load 20.4% over 152. Both track team strength, not fatigue | Removed; items reverted |
| EXP-06 | Roster continuity separates esports sides | OpenDota match details, 5 recent maps per team | `lineup_stability` populated for both sides | monitoring | Live profiles show 40% vs 100% continuity; 24-hour refresh builds coverage | Checklist item active; model feature deferred |
| EXP-07 | A multi-sport Kaggle MLP beats the app models | Kaggle multi-sport dataset, backtested | App log loss minus MLP log loss; positive means worse | rejected | Hockey −0.0001, tennis +0.0043, volleyball +0.0155, esports +0.0155 | Keep app models; see `reports/kaggle_multisport_backtest.md` |
| EXP-08 | Glicko-2 rating features improve tennis | Expanding folds | Stable gain across folds | rejected | Single-holdout gain; pooled rolling-origin result near zero | No live use |
| EXP-09 | Advanced features plus time decay improve team sports | Expanding folds | Stable gain across folds | rejected | No stable gain; 2/4 fold wins | Base features retained |
| EXP-10 | Adaptive beta calibration improves served probabilities | Settled predictions, 150-row minimum | Held-out log-loss improvement | monitoring | Tennis −0.0064, volleyball −0.0183; hockey and esports not significant | Shadow mode until the gate and approval |
| EXP-11 | Per-surface tennis calibration helps | Surface segments | Better than global calibration | rejected | Overfits; worse than global | Not used |
| EXP-12 | Advanced tennis stats with out-of-fold calibration help | Expanding folds | Stable gain across folds | rejected | Neutral across folds | Base features retained |
| EXP-13 | Factor leans beat home advantage | 73,000 settled events, all four sports | Lift over baseline with a 95% interval above zero | monitoring | Hockey goalie quality +3.2 pp; tennis defending champion +22.1 pp; bus travel, road trip and jet lag neutral; tennis match load −17.5 pp | `scripts/factor_signal.py`; see `reports/factor_signal.md` |
| EXP-14 | Tennis match load should not lean | 151 leaned tennis events | Lean direction is not inverted | deployed | Loaded players won more (32.5% accuracy); load tracks advancement, not fatigue | Item now reports load with no lean |
| EXP-15 | Per-title esports models beat the base rate | 12 months of PandaScore history; chronological split | Validation log loss improves by 0.005 | deployed | CS2 test 0.6545 vs 0.6869 base, AUC 0.646; LoL 0.6354 vs 0.6898, AUC 0.689 | Active and title-scoped; LoL calibration is the next refit |
| EXP-16 | Out-of-fold calibration improves LoL and CS2 | Locked holdout; paired bootstrap | 95% interval below zero versus served isotonic | monitoring | LoL OOF beta −0.0039 log loss [−0.0121, +0.0040], ECE 0.0585 vs 0.0777; CS2 OOF beta −0.0006 [−0.0030, +0.0017], ECE 0.0179 served | No switch; revisit after live LoL settlements |
| EXP-20 | Shared derived features add value over an Elo-only baseline for soccer, baseball, NFL, basketball, rugby and handball | Bulk history 1966–2026; chronological by season; train ≤2021/2022, val 2022/2023, test after | GBM log loss below Elo with a 95% paired-bootstrap interval excluding zero; calibration slope 0.8–1.2 | passed (basketball); rejected (soccer, baseball, NFL, rugby, handball) | Kaggle: basketball 0.6170 vs 0.6221, CI [−0.0087, −0.0015], slope 1.074; soccer 0.6361 vs 0.6362, CI [−0.0009, +0.0009], slope 0.984; handball 0.5778 vs 0.5769, CI [−0.0048, +0.0069], slope 1.007; baseball 0.6816 vs 0.6803, CI [−0.0002, +0.0028]; NFL 0.6396 vs 0.6428, CI [−0.0255, +0.0206], slope 0.781; rugby 0.6446 vs 0.5588, CI [+0.0662, +0.1066], slope 0.406 | Basketball is the only promotion candidate. Soccer's earlier edge disappeared after the Elo draw fix (draws now count 0.5, not 0). Rugby and handball Elo are strong and the shared features add nothing. See `reports/kaggle_multisport_v2_gbm.md` |
| EXP-21 | Sport-specific factor blocks improve on shared features | Same walk-forward holdout per sport; schedule factors first, then sport-specific sources | GBM with factor block beats shared-feature GBM with a 95% paired-bootstrap interval excluding zero; calibration slope 0.8–1.2 | proposed | — | Research Pod to map each app factor and reasoning item to a historical source, exclude confirmation-dependent items, and run per-sport blocks. Basketball stays in the same dataset and kernel. |
| EXP-22 | A GPU MLP adds value over the Elo baseline and the CPU GBM | Six-sport v2 dataset; same walk-forward holdout; CUDA T4-class GPU | Paired-bootstrap 95% interval below zero versus Elo; calibration slope 0.8–1.2 | passed (NFL, basketball); rejected (soccer, baseball, rugby, handball) | NFL 0.6227 vs 0.6428 Elo, CI [−0.0305, −0.0098], slope 1.199; basketball 0.6152 vs 0.6221, CI [−0.0105, −0.0033], slope 1.037; soccer CI [−0.0015, +0.0001]; baseball CI [−0.0008, +0.0013]; rugby CI [−0.0107, +0.0016]; handball CI [−0.0072, +0.0021] | NFL is a new candidate but has only 719 test rows and the slope sits at the 1.2 edge; needs another season before any packet. Basketball confirms the GBM result. See `reports/kaggle_multisport_gpu_mlp.md` |
| EXP-23 | Archived injury context improves the basketball model | NBA 2023-24 train, 2024-25 test; ESPN injury snapshots joined at least 60 minutes before tip-off | GBM with injury burden beats the base GBM with a 95% paired-bootstrap interval excluding zero | running (paused) | Wayback lists 512 daily captures, 2023-10 to 2025-06; parser validated, 56 snapshots cached before the archive began refusing connections from this server | Resume the cached run when Wayback access returns; expand to NFL/MLB if it clears, then league previews for soccer/rugby/handball |

## Proposed next

| ID | Hypothesis | Gate | Notes |
|---|---|---|---|
| EXP-17 | Tennis hand features help once coverage passes 60% | Test log loss improves by 0.002 with AUC not worse | Needs a second handedness source |
| EXP-18 | Esports lineup stability improves CS2 or LoL | Validation log loss improves by 0.002 | Roster continuity is live in the Dota checklist; CS2/LoL lineups still to source |
| EXP-19 | Kaggle multi-sport dataset adds value as external pre-training | Promotion packet clears the existing walk-forward gate | Dataset export refreshed locally: 6 sport/title files, 77,383 rows, 15 MB; Kaggle compute still pending |

## Reporting rules

- Record the split dates, row counts and the exact gate before running.
- Report both validation and holdout numbers; a validation-only win is not a pass.
- Negative results stay in the register; they are the evidence for not repeating
  the work.
- Link the report artifact (`reports/*.md` or `reports/*.json`) in the result.
