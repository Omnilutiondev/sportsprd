# Factor Signal Audit

Directional factor leans scored against settled outcomes. Accuracy is the
share of leaned events where the flagged side won. Because home sides win
more than half of settled events, the useful number is **lift**: accuracy
minus the accuracy expected from home advantage alone. A lift interval that
contains zero means the item has no demonstrated edge.

Minimum leans to call an item measured: 30.

## Baseline

| Sport | Settled | Home win rate |
|---|---:|---:|
| esports | 8277 | 0.508 |
| hockey | 18975 | 0.547 |
| tennis | 34390 | 0.494 |
| volleyball | 11399 | 0.574 |

## Items

| Sport | Item | Leaned | Accuracy | Lift | Lift 95% CI | Home lean → home win | Away lean → home win | Status |
|---|---|---:|---:|---:|---|---:|---:|---|
| esports | Server location and ping tax (`conditions`) | 0 | — | — | — | — | — | insufficient |
| esports | Post-championship hangover (`hangover`) | 0 | — | — | — | — | — | insufficient |
| esports | LAN stage acclimation (`jet_lag`) | 0 | — | — | — | — | — | insufficient |
| esports | Scrim-rumour market collapse (`market_drift`) | 0 | — | — | — | — | — | insufficient |
| esports | Map/hero market discrepancy (`puck_line`) | 0 | — | — | — | — | — | insufficient |
| esports | Saving strategies before a major (`saving`) | 0 | — | — | — | — | — | insufficient |
| esports | Clutch legacy inflation (`sentiment`) | 0 | — | — | — | — | — | insufficient |
| hockey | Primary goalie quality gap (`goalie_quality`) | 8331 | 0.532 | +0.032 | +0.021 to +0.043 | 0.572 | 0.508 | positive |
| hockey | Extended road trip (`road_trip`) | 1953 | 0.554 | +0.007 | -0.015 to +0.029 | 0.554 | — | neutral |
| hockey | Time-zone jet lag (`jet_lag`) | 227 | 0.502 | +0.016 | -0.049 to +0.081 | 0.575 | 0.537 | neutral |
| hockey | Expected-margin asymmetry (`puck_line`) | 18 | 0.444 | -0.014 | -0.213 to +0.205 | 0.000 | 0.529 | insufficient |
| hockey | Market movement before puck drop (`market_drift`) | 7 | 0.857 | +0.377 | +0.007 to +0.494 | 1.000 | 0.200 | insufficient |
| hockey | Playoff clinch trap (`clinch`) | 0 | — | — | — | — | — | insufficient |
| hockey | Trade-deadline distraction (`trade_deadline`) | 0 | — | — | — | — | — | insufficient |
| tennis | Defending champion motivation (`defending_champion`) | 956 | 0.721 | +0.221 | +0.192 to +0.248 | 0.690 | 0.248 | positive |
| tennis | Qualifier fatigue (`qualifier_fatigue`) | 151 | 0.325 | -0.175 | -0.245 to -0.097 | 0.308 | 0.657 | inverted |
| tennis | Altitude and ball physics (`altitude`) | 0 | — | — | — | — | — | insufficient |
| tennis | Conditions shift (indoor/outdoor) (`conditions`) | 0 | — | — | — | — | — | insufficient |
| tennis | Favourite drift against the model (`market_drift`) | 0 | — | — | — | — | — | insufficient |
| tennis | Expected-margin divergence (`puck_line`) | 0 | — | — | — | — | — | insufficient |
| tennis | Young prodigy sentiment (`sentiment`) | 0 | — | — | — | — | — | insufficient |
| volleyball | Regional bus travel (`bus_travel`) | 2603 | 0.543 | -0.015 | -0.034 to +0.004 | 0.561 | 0.605 | neutral |
| volleyball | Ceiling height and depth perception (`conditions`) | 0 | — | — | — | — | — | insufficient |
| volleyball | Total-points market compression (`market_drift`) | 0 | — | — | — | — | — | insufficient |
| volleyball | Pool-stage strategic tanking (`pool_tanking`) | 0 | — | — | — | — | — | insufficient |
| volleyball | Set-margin drift (`puck_line`) | 0 | — | — | — | — | — | insufficient |
| volleyball | Relegation desperation (`relegation`) | 0 | — | — | — | — | — | insufficient |
| volleyball | National-team halo (`sentiment`) | 0 | — | — | — | — | — | insufficient |
