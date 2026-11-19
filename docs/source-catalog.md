# Source Catalog

The Build Pod and Run Pod use this catalog as the source of truth for event
research. Structured feeds are preferred; search is a fallback for gaps.

## Priority rules

1. Check a structured feed or the app's serving database first.
2. Run up to two source-restricted searches for the event, in catalog order.
3. Run one broad web search only after the source-restricted queries.
4. Stop at `SEARCH_MAX_QUERIES_PER_EVENT` (default 3) and
   `SEARCH_DAILY_QUERY_BUDGET` (default 30) so free tiers are not exhausted.
5. Region-specific sources lead the catalog for their region: Liiga/SHL/DEL
   for European hockey, AIHL for Australian hockey, AVSL for Australian
   volleyball and CEV for European volleyball.
6. A source marked `internal` may inform research but never appears in the
   public API, brief, reasoning panel or evidence list. Prediction-market and
   sportsbook domains (Polymarket, Robinhood, Kalshi, DraftKings, FanDuel,
   BetMGM, Caesars, bet365, Pinnacle) are always internal.

## Catalog

| ID | Source | Sports | Access | Display | Use |
|---|---|---|---|---|---|
| `nhl` | NHL public API | hockey | free | public | schedules, scores, rosters, team summaries |
| `hockey-europe` | SHL, Liiga, DEL public APIs | hockey | free | public | European schedules, results, Liiga xG |
| `liiga` | Liiga | hockey | free web | public | Finnish Liiga fixtures, lineups and results |
| `shl` | SHL | hockey | free web | public | Swedish Hockey League fixtures, lineups and results |
| `del` | DEL | hockey | free web | public | German DEL fixtures, lineups and results |
| `aihl` | Australian Ice Hockey League | hockey | free web; Flashscore mirror | public | 2026 schedule and results |
| `moneypuck` | MoneyPuck | hockey | free CSV | public | 5v5 xG, Corsi, goalie GSAE |
| `puckpedia` | PuckPedia | hockey | free web; Cloudflare may block | public | line combinations, injury notes |
| `dailyfaceoff` | DailyFaceoff | hockey | free web; embedded JSON | public | projected lines, starting goalies, availability |
| `naturalstattrick` | Natural Stat Trick | hockey | free web; Cloudflare 403 | public | advanced 5v5 and special-teams metrics |
| `hockeyreference` | Hockey Reference | hockey | free web | public | historical team/player tables and splits |
| `therundown` | TheRundown | tennis | key, free tier | public | tennis fixtures and results |
| `livetennis` | Live Tennis API | tennis | key, free tier | public | tournament geography, fixtures, recent results |
| `sackmann` | Sackmann archive | tennis | free, CC BY-NC-SA 4.0 | public | results, surface, serve stats, handedness |
| `tennisabstract` | Tennis Abstract | tennis | free web; browser fetch | public | ace-based court-speed ratings |
| `flashscore` | Flashscore | tennis + all | free web | public | live scores, results, match stats |
| `ultimatetennisstatistics` | Ultimate Tennis Statistics | tennis | free web | public | ratings, surface splits, H2H, match logs |
| `volleybox` | Volleybox | volleyball | free web; Cloudflare may block | public | rosters and player profiles |
| `ncaa` | NCAA statistics | volleyball | free, 5 req/s | public | team and individual volleyball stats |
| `avsl` | Volleyball Australia Super League | volleyball | free Google Sheets | public | 2026 fixtures and set scores |
| `volleymetrics` | VolleyMetrics | volleyball | federation portals; direct access resets | public | advanced volleyball metrics |
| `cev` | CEV | volleyball | free web | public | European fixtures and rosters |
| `pandascore` | PandaScore | esports | key, free tier | public | Dota 2 fixtures, results, series scores |
| `opendota` | OpenDota | esports | free | public | match details, drafts, objectives, economy |
| `hltv` | HLTV | esports (CS2) | browser fetch; Cloudflare | public | CS2 results, rankings, match stats |
| `oracleselixir` | Oracle's Elixir | esports (LoL) | Cloudflare; GitHub mirrors | public | LoL pro match CSVs |
| `liquipedia` | Liquipedia | esports | free, CC-BY-SA 3.0; browser fetch may be blocked | public | Dota 2 fixtures and tournament pages |
| `polymarket` | Polymarket | all four | free web | **internal** | event context only; prices and implied odds are never displayed |

## Current access notes

- DailyFaceoff and Hockey Reference are reachable directly. DailyFaceoff's
  starting-goalies page and team line pages embed JSON, so the adapter reads
  projections without a browser. Natural Stat Trick returns Cloudflare 403 to
  automated clients.
- Volleybox and PuckPedia still return Cloudflare 403 to plain HTTP clients.
  They are searched through the provider, not scraped directly.
- Tennis Abstract is Cloudflare-protected but readable through headless Chromium;
  the surface-speed report is stored as a board fact every 24 hours. Flashscore
  and Ultimate Tennis Statistics are reachable. ATP/WTA tournament names are
  mapped to US, Europe, Australia or global regions so the board location filter
  works on the existing global tour data.
- SHL, Liiga and DEL expose full regular-season schedules without keys. Liiga
  also publishes expected goals per game. All three are ingested weekly and
  classified as Europe. The AIHL 2026 season is ingested from the Flashscore
  results mirror and classified as Australia. European volleyball remains
  uncatalogued because no free full-history source has been qualified.
- The Australian Volleyball Super League publishes its fixtures and set scores
  through a public Google Sheets CSV. The 2026 season and the 21 November
  finals are ingested and classified as Australia.
- Live Tennis API's free tier exposes the tournament catalogue (host city and
  country) and 20 completed-match calls per month. We use it for tournament
  geography and a one-time gap fill after the Sackmann archive ends. The Basic
  tier ($9.99/month) would add full completed-match history and point-by-point
  data; do not upgrade without approval.
- VolleyMetrics direct access resets; federation and league portals are the
  intended route.
- HLTV is readable through headless Chromium. Oracle's Elixir is Cloudflare
  protected; GitHub mirrors of the yearly CSVs are the fallback. Both are
  catalogued for future CS2 and LoL models; the current esports model is Dota 2.
- FIVB VIS and CEV are reachable; CEV is catalogued for future roster work.
- Polymarket pages are internal-only. The public evidence, brief and reasoning
  queries filter `flags` containing `internal`.
