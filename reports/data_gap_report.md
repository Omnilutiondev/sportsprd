# Data gap report

Generated: 2026-11-18T07:01:18.862057Z

## Event coverage

| Sport | Final events | First | Last | Missing scores | Missing detail |
|---|---:|---|---|---:|---:|
| hockey | 18803 | 2017-09-16T21:00:00Z | 2026-11-18T03:00:00Z | 0 | 13201 |
| tennis | 34370 | 2020-01-06T12:00:00Z | 2026-11-17T13:10:00Z | 0 | 0 |
| volleyball | 11342 | 2024-08-27T23:00Z | 2026-11-18T03:30Z | 0 | 0 |
| esports | 8261 | 2025-12-02T02:22:52Z | 2026-11-17T19:00:00Z | 0 | 0 |

## Phase 1 detail coverage

- NHL finals with period/first-goal/shot detail: 408/408
- Volleyball finals with per-set point detail: 4220/4694

## Tennis stats coverage

- 2025-04: 401 events, 401 with stats
- 2025-05: 560 events, 560 with stats
- 2025-06: 658 events, 658 with stats
- 2025-07: 492 events, 492 with stats
- 2025-08: 611 events, 611 with stats
- 2025-09: 491 events, 491 with stats
- 2025-10: 557 events, 557 with stats
- 2025-11: 98 events, 98 with stats
- 2025-12: 15 events, 15 with stats
- 2026-01: 554 events, 554 with stats
- 2026-02: 677 events, 677 with stats
- 2026-03: 539 events, 539 with stats
- 2026-04: 414 events, 414 with stats
- 2026-05: 648 events, 560 with stats
- 2026-06: 260 events, 0 with stats
- 2026-08: 6 events, 0 with stats
- 2026-10: 270 events, 0 with stats
- 2026-11: 123 events, 0 with stats

Gap months with 20+ events and no stats:
- 2026-06: 260 events
- 2026-10: 270 events
- 2026-11: 123 events

## Advanced data facts

- moneypuck_team_stats: {'present': True, 'updated_at': '2026-11-18T06:40:00Z', 'counts': {'teams': 32, 'season': 2026}}
- moneypuck_goalie_stats: {'present': True, 'updated_at': '2026-11-18T06:40:00Z', 'counts': {'goalies': 32, 'season': 2026}}
- moneypuck_history: {'present': True, 'updated_at': '2026-11-17T13:55:11Z', 'counts': {}}
- dailyfaceoff_goalies: {'present': True, 'updated_at': '2026-11-18T01:37:27Z', 'counts': {'games': 11}}
- dailyfaceoff_lines: {'present': True, 'updated_at': '2026-11-18T01:37:27Z', 'counts': {'teams': 32}}
- ncaa_volleyball_stats: {'present': True, 'updated_at': '2026-11-18T05:10:36Z', 'counts': {'teams': 343}}
- ncaa_volleyball_players: {'present': True, 'updated_at': '2026-11-18T05:10:36Z', 'counts': {'teams': 331}}
- tennis_surface_speed: {'present': True, 'updated_at': '2026-11-18T05:15:14Z', 'counts': {'events': 62}}
- opendota_profiles: {'present': True, 'updated_at': '2026-11-18T05:15:12Z', 'counts': {'profiles': 32}}

## Label checks

- Tennis retirements/walkovers: 1171
- Tennis surfaces: [{'surface': 'Hard', 'n': 20332}, {'surface': 'Clay', 'n': 9989}, {'surface': 'Grass', 'n': 3134}, {'surface': 'hard', 'n': 388}, {'surface': 'grass', 'n': 211}, {'surface': None, 'n': 205}, {'surface': 'clay', 'n': 137}]
- Hockey detail: [{'label': 'OT', 'n': 3753}, {'label': 'SO', 'n': 1849}, {'label': 'other', 'n': 13201}]
- Esports detail: [{'label': 'other', 'n': 8261}]