# Sportsprd Data Analysis

Generated: 2026-11-15T15:35:28.463772+00:00

## Temporary tennis base

- Matches: **33,455**
- Date range: **2020-01-06 to 2026-05-25**
- Train: **19,322**; validation: **5,893**; test: **8,240**
- Tours: {'ATP': 17514, 'WTA': 15941}
- Surfaces: {'hard': 20332, 'clay': 9989, 'grass': 3134}

### Missingness

| Field | Missing |
|---|---:|
| rank | 0.7% |
| rank_points | 1.5% |
| age | 0.1% |
| height | 19.8% |

### Top winners

| Player | Wins |
|---|---:|
| Jannik Sinner | 352 |
| Iga Swiatek | 338 |
| Alexander Zverev | 334 |
| Daniil Medvedev | 318 |
| Aryna Sabalenka | 315 |
| Andrey Rublev | 303 |
| Carlos Alcaraz | 302 |
| Elena Rybakina | 284 |
| Novak Djokovic | 283 |
| Casper Ruud | 281 |
| Stefanos Tsitsipas | 280 |
| Jessica Pegula | 271 |
| Taylor Fritz | 266 |
| Coco Gauff | 264 |
| Alex De Minaur | 258 |

## Baseline metrics

| Model | Split | Accuracy | Brier | Log loss | ECE | AUC |
|---|---|---:|---:|---:|---:|---:|
| Coin flip | test | 0.4890 | 0.2500 | 0.6931 | 0.0110 | 0.5000 |
| Rank favourite | test | 0.6336 | 0.2323 | 0.6573 | 0.0195 | 0.6349 |
| HGB | validation | 0.6484 | 0.2161 | 0.6198 | 0.0273 | 0.7104 |
| HGB train-only | test | 0.6578 | 0.2158 | 0.6208 | 0.0347 | 0.7161 |
| HGB final | test | 0.6564 | 0.2146 | 0.6173 | 0.0269 | 0.7178 |

## Dataverse priors

| File | Rows | Sports |
|---|---:|---|
| data/temp/dataverse/bookmaker_margin/bookmaker_margin_panel.csv | 343 | icehockey_nhl, tennis_atp_wimbledon, tennis_wta_wimbledon, tennis_atp_washington_open, tennis_wta_washington_open, tennis_atp_canadian_open, tennis_wta_canadian_open |
| data/temp/dataverse/line_movement/distance_to_close.csv | 2 | icehockey_nhl |
| data/temp/dataverse/line_movement/line_movement_h2h.csv | 17 | tennis_atp_canadian_open, tennis_atp_washington_open, tennis_atp_wimbledon, tennis_wta_canadian_open, tennis_wta_washington_open, tennis_wta_wimbledon, icehockey_nhl |
| data/temp/dataverse/line_movement/line_movement_points.csv | 7 | icehockey_nhl, tennis_atp_canadian_open, tennis_atp_washington_open, tennis_atp_wimbledon, tennis_wta_canadian_open, tennis_wta_washington_open, tennis_wta_wimbledon |

## Limitations

- Tennis data has no betting odds.
- Dataverse files are aggregate priors, not event-level odds.
- No volleyball or esports data is present in this temporary base.
- Current-game predictions require live fixtures and authorized odds APIs.
- This is a baseline, not a production model.
