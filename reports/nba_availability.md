# NBA official availability experiment (EXP-23)

Official NBA injury reports (2018-12 to 2026-06) joined to each game by date
and matchup. The report captured at 5 PM ET is used; games that tipped before
6 PM ET are excluded, and G League/two-way assignments are removed. Test
seasons 2024-25 and 2025-26, 2,380 covered games.

| Variant | Model | Val LL | Test LL | Brier | Accuracy | AUC |
|---|---|---:|---:|---:|---:|---:|
| Base | logistic | 0.6130 | 0.6080 | 0.2099 | 66.9% | 0.726 |
| Availability | logistic | 0.6144 | 0.6076 | 0.2098 | 66.8% | 0.726 |

Paired bootstrap 95% CI of availability minus base log loss:
**[-0.0022, +0.0013]** — no gain.

Coverage: 18.2% train (reports start in December 2018), 93.5% validation,
90.9% test.

Verdict: **rejected** as constructed. The report counts every listed player
equally, so a star and a bench player carry the same weight, and the base
model already absorbs season-long absences through Elo and form. The next
version should weight by prior-season minutes or usage and flag star absences;
that is a different feature block and needs its own pre-registration.

The NFL result (EXP-31) remains the evidence that availability works when the
feature carries the right weight.
