# GitHub Temporary Datasets

Fetched: 2026-11-15  
Status: temporary historical base  
Project: `/opt/sports-prediction`

## Added: Sackmann tennis subset

Source: `Aneeshers/tennis-sackmann-archive`  
Upstream: Jeff Sackmann tennis datasets  
License: **CC BY-NC-SA 4.0**  
Attribution: Jeff Sackmann; link back to the original repositories.  
Non-commercial use confirmed by the project owner.

Files:

```text
data/temp/github/tennis_sackmann/
├── atp/
│   ├── atp_matches_2020.csv ... atp_matches_2026.csv
│   ├── atp_players.csv
│   └── atp_rankings_20s.csv
└── wta/
    ├── wta_matches_2020.csv ... wta_matches_2026.csv
    ├── wta_players.csv
    └── wta_rankings_20s.csv
```

| Measure | Value |
|---|---:|
| Files | 18 |
| Logical bytes | 34,519,084 |
| On-disk usage | ~33 MB |
| Match rows | ~30,000 ATP/WTA |
| Player rows | ~137,000 |
| Ranking rows | ~929,000 |
| Odds included | No |

### Use

- recent ATP/WTA match history
- surface and player form features
- rankings and player metadata
- historical backtesting
- temporary training base until Kaggle data arrives

### Limits

- no betting odds
- no point-by-point data
- no live fixtures
- no current-day prices
- non-commercial only
- redistribution must carry CC BY-NC-SA 4.0

## Added: Dataverse market priors

Separate temporary dataset under `data/temp/dataverse/`:

- NHL and tennis line-movement aggregates
- NHL and tennis bookmaker-margin aggregates
- 23,862 bytes
- CC BY 4.0

See `docs/dataverse-temp-datasets.md`.

## Not added

| Repo | Reason |
|---|---|
| `0xsimulacra/MLT` | 20 MB tennis data but no clear license |
| `Akareps/tennis_match_predictor` | 6.8 MB data but no clear license |
| `GustavoBelaunde2004/volleyball-predictor-backend` | 110 KB volleyball sample but no clear license |
| `openvolley/datavolley` | parser and example files, not a reliable match dataset |
| `pnxenopoulos/awpy` | 300 MB repo, no bundled match data; demo files required |
| `oddiwire/oddiwire-sdk` | SDK only; use the API |
| `api-evangelist/pandascore` | API documentation only |
| `OddsHarvester` | scraper and test fixtures; no production odds dataset; ToS risk |
| `derrykid/oddsportal-scrape` | football odds only; not target sports |
| `aigeon-ai/pinnacle-odds` | MCP/API documentation only |
| `coreyjs/nhl-api-py` | Apache-2.0 client library, not a dataset; install as a dependency |
| `sportsdataverse/fastRhockey` | R package and fixtures; use NHL API directly |

## Current games and odds

GitHub is not a reliable source for current fixtures or current odds. The app will use:

| Sport | Current fixtures | Current odds |
|---|---|---|
| Hockey | NHL API | The Odds API / ESPN / PuckAPI fallback |
| Tennis | The Odds API / tournament feeds | The Odds API / OddsPapi / MoviOdds |
| Volleyball | Highlightly / OddsPapi / API-Volleyball | OddsPapi / MoviOdds / Highlightly |
| Esports | PandaScore / OddiWire / OpenDota / Leaguepedia | OddiWire / PandaScore / OddsPapi |

Without odds keys, the app can still show **model-only** hockey predictions from the NHL API. It cannot show edge or market comparison without odds.

## Storage impact

| Dataset | Size |
|---|---:|
| Sackmann tennis subset | 34.5 MB |
| Dataverse hockey/tennis priors | 23.9 KB |
| **Total temporary data** | **~34.6 MB** |
| Share of 25 GB free | **~0.14%** |

No bloat. The large items remain out of scope:

- Sackmann point-by-point files: hundreds of MB
- AFL dataset: 64 MB, irrelevant
- `awpy` repo: 300 MB, no data
- full odds scraper archives: tens of MB, wrong sports or ToS risk

## Phase-out

When Kaggle data arrives:

1. train the challenger on Kaggle data;
2. shadow it against the provisional model;
3. promote only if calibration and CLV improve;
4. remove the provisional badge;
5. retain Sackmann as historical reference if useful;
6. keep Dataverse aggregates only as auxiliary priors.
