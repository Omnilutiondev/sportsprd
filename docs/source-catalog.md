# Source Catalog

The Build Pod and Run Pod use this catalog as the source of truth for event
research. Structured feeds are preferred; search is a fallback for gaps.

## Priority rules

1. Check a structured feed or the app's serving database first.
2. Run up to two source-restricted searches for the event, in catalog order.
3. Run one broad web search only after the source-restricted queries.
4. Stop at `SEARCH_MAX_QUERIES_PER_EVENT` (default 3) and
   `SEARCH_DAILY_QUERY_BUDGET` (default 30) so free tiers are not exhausted.
5. A source marked `internal` may inform research but never appears in the
   public API, brief, reasoning panel or evidence list. Prediction-market and
   sportsbook domains (Polymarket, Robinhood, Kalshi, DraftKings, FanDuel,
   BetMGM, Caesars, bet365, Pinnacle) are always internal.

## Catalog

| ID | Source | Sports | Access | Display | Use |
|---|---|---|---|---|---|
| `nhl` | NHL public API | hockey | free | public | schedules, scores, rosters, team summaries |
| `moneypuck` | MoneyPuck | hockey | free CSV | public | 5v5 xG, Corsi, goalie GSAE |
| `puckpedia` | PuckPedia | hockey | free web; Cloudflare may block | public | line combinations, injury notes |
| `therundown` | TheRundown | tennis | key, free tier | public | tennis fixtures and results |
| `sackmann` | Sackmann archive | tennis | free, CC BY-NC-SA 4.0 | public | results, surface, serve stats, handedness |
| `tennisabstract` | Tennis Abstract | tennis | free web; browser fetch | public | ace-based court-speed ratings |
| `volleybox` | Volleybox | volleyball | free web; Cloudflare may block | public | rosters and player profiles |
| `ncaa` | NCAA statistics | volleyball | free, 5 req/s | public | team and individual volleyball stats |
| `cev` | CEV | volleyball | free web | public | European fixtures and rosters |
| `pandascore` | PandaScore | esports | key, free tier | public | Dota 2 fixtures, results, series scores |
| `opendota` | OpenDota | esports | free | public | match details, drafts, objectives, economy |
| `liquipedia` | Liquipedia | esports | free, CC-BY-SA 3.0 | public | Dota 2 fixtures and tournament pages |
| `polymarket` | Polymarket | all four | free web | **internal** | event context only; prices and implied odds are never displayed |

## Current access notes

- Volleybox and PuckPedia still return Cloudflare 403 to plain HTTP clients.
  They are searched through the provider, not scraped directly.
- Tennis Abstract is Cloudflare-protected but readable through headless Chromium;
  the surface-speed report is stored as a board fact every 24 hours.
- FIVB VIS and CEV are reachable; CEV is catalogued for future roster work.
- Polymarket pages are internal-only. The public evidence, brief and reasoning
  queries filter `flags` containing `internal`.
