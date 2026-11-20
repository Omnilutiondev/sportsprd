# Minutes-weighted NBA availability (EXP-37)

Follow-up to EXP-23. The unweighted official report counts treated a star and a
bench player equally. Each reported player is matched to their prior-season
average minutes from `nba_api` player game logs (2017-18 to 2024-25), and the
availability block is rebuilt as a minutes-weighted burden plus a star-out flag
(out/doubtful with at least 28 prior-season minutes).

Coverage: 89.5% of reported players matched to prior-season minutes (league-wide
name matching, suffix-stripped). Test seasons 2024-25 and 2025-26, 2,380 covered
games.

| Variant | Model | Val LL | Test LL | Brier | Accuracy | AUC |
|---|---|---:|---:|---:|---:|---:|
| Base | logistic | 0.6130 | 0.6080 | 0.2099 | 66.85% | 0.726 |
| Minutes-weighted | logistic | 0.6138 | 0.6080 | 0.2099 | 66.85% | 0.725 |

Paired bootstrap 95% CI of weighted minus base log loss:
**[-0.0017, +0.0015]** — no gain.

Verdict: **rejected**. Even with star weighting and near-complete name
matching, the official report does not add information beyond the base model on
this holdout. The base model already absorbs season-long absences through Elo
and form, and the report's day-of statuses may be too noisy (probable and
questionable players often play). A player-level availability model (minutes
projection) would be a different experiment.

The NFL injury block (EXP-31) remains the only availability result that clears.
