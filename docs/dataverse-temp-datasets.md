# Harvard Dataverse Temporary Datasets

Source collection: Harvard Dataverse, Bet Better Pty Ltd  
Fetched: 2026-11-15  
License: CC BY 4.0  
Status: temporary, pending Kaggle training data

## Files

```text
data/temp/dataverse/
├── manifest.json
├── line_movement/
│   ├── line_movement_h2h.csv
│   ├── line_movement_points.csv
│   └── distance_to_close.csv
└── bookmaker_margin/
    └── bookmaker_margin_panel.csv
```

## Attribution

Glush, Edward (2026). *Line Movement Dataset: how much betting lines actually move (11.7M odds snapshots)*. Harvard Dataverse, V1. https://doi.org/10.7910/DVN/AONGK9. CC BY 4.0.

Glush, Edward (2026). *Bookmaker Margin Panel: Daily Measured Betting Margins Across 22 Leagues and Player-Prop Markets*. Harvard Dataverse, V1. https://doi.org/10.7910/DVN/DPPU8O. CC BY 4.0.

## Coverage

| Sport | Coverage |
|---|---|
| Hockey | NHL |
| Tennis | ATP/WTA Wimbledon, Canadian Open, Washington Open 2026 |
| Volleyball | None |
| Esports | None |

## Intended use

- market-movement priors by sport and time-to-start
- bookmaker-margin benchmarks
- snapshot timing decisions
- CLV expectations
- no-vig sanity checks

## Not intended for

- event-level odds history
- team-level model training
- volleyball or esports predictions
- claiming full historical coverage

## Important finding

The line-movement dataset title references 11.7 million odds snapshots, but the published files are small aggregate tables. Do not treat them as raw odds history.

## Excluded

- AFL Player Match Statistics 2000–2023 — Australian football is out of scope.
- Player-prop margin panel — covers AFL, MLB, and WNBA only.

## Phase-out

When Kaggle datasets arrive:

1. train the challenger on Kaggle data;
2. shadow it against the provisional model;
3. promote only if calibration and CLV improve;
4. remove the provisional badge;
5. retain these aggregates only as auxiliary priors if they still add value.
