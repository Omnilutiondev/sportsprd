# Wayback Machine and GitHub sourcing for Kaggle factors and reasoning

Date: 2026-11-20
Scope: the six sports in `sportsprd-multisport-v2` (soccer, baseball, NFL,
basketball, rugby, handball) and the factor blocks in section 8B/8D of
`docs/kaggle-action-plan.md`.
Method: every endpoint below was probed from this server on 2026-11-20;
coverage counts come from the Wayback CDX API; parse checks used the archived
bytes, not search snippets.

## Headline findings

1. **The NBA availability experiment no longer needs Wayback.** The official
   NBA injury reports are still served as PDFs from 2018-12 to today, and a
   GitHub repo already holds 242,239 parsed rows for 2018–2023. EXP-23 can run
   on the 2024-25 test season with near-complete coverage.
2. **ESPN injury pages are archived far more densely than the pilot assumed.**
   NBA, NFL, MLB and NHL each have 2,200–2,600 daily captures since 2016, not
   the 512 used in the basketball pilot. The 2025 markup still parses.
3. **ESPN's summary API exposes historical starting lineups for soccer and
   rugby** (soccer: 11 starters per side, confirmed on a Jan 2025 match). This
   is the missing lineup source for two sports with no other free option.
4. **nflverse already publishes weekly depth charts and referee assignments**
   as GitHub release assets. Both are dated pre-match and are not yet in v2.
5. **Wayback replay is intermittent, not broken.** CDX and the availability
   API answer consistently; snapshot replay succeeds in bursts and then
   refuses connections for tens of minutes. The limit is per-IP.
6. **Several assumed sources are dead or blocked from this server:** the
   Sackmann `tennis_atp`/`tennis_wta` repos now 404, the FiveThirtyEight data
   repo 404s, FBref is Cloudflare-blocked, Transfermarkt blocks, and MLB
   StatsAPI's schedule endpoint returns 406 (its teams endpoint works).

## Wayback Machine

### Endpoint status

| Endpoint | Status | Notes |
|---|---|---|
| `web.archive.org/cdx/search/cdx` | 200, stable | Used for all coverage counts |
| `web.archive.org/web/<ts>id_/<url>` | 302 → 200 in bursts, then connection refused | Raw original bytes; gzip when the origin sent gzip |
| `archive.org/wayback/available` | 200, stable | Returns the closest capture and a replay URL |
| `timetravel.mementoweb.org` | unreachable (000) | Not usable |
| `arquivo.pt` | unreachable (000) | No ESPN coverage anyway |
| Common Crawl index | 504 | Retry later; heavy WARC parsing required |

The replay block is not permanent: it cleared during this session and 20 more
snapshots were fetched before refusing again. A polite collector (one or two
workers, 2–5 s spacing, cache-first, resume) is the right shape. Do not treat
a refusal as a dead end.

### Capture coverage (daily collapses, status 200)

| Page | Captures | First | Last |
|---|---:|---|---|
| ESPN NBA injuries | 2,292 | 2016-08 | 2026-11-17 |
| ESPN NFL injuries | 2,219 | 2016-08 | 2026-11-20 |
| ESPN MLB injuries | 2,644 | 2016-08 | 2026-11-18 |
| ESPN NHL injuries | 2,626 | 2016-08 | 2026-11-17 |
| Rotowire NBA lineups | 313 | 2018-11 | 2026-10 |
| Rotowire soccer lineups | 203 | 2018-09 | 2026-11 |
| Rotowire NBA injury report | 166 | 2019-03 | 2026-10 |
| Covers NBA injuries | 280 | 2020-03 | 2026-11 |
| Ourlads NFL depth charts (index) | 690 | 2011-09 | 2026-10 |
| Pro-Football-Reference injuries | 148 | 2016-07 | 2026-10 |
| Basketball-Reference injuries | 42 | 2017-02 | 2026-02 |
| RugbyPass news | 446 | 2018-12 | 2026-11 |
| Flashscore handball | 1,103 | 2008-07 | 2026-08 |
| EHF Champions League | 22 | 2024-07 | 2026-10 |
| ESPN soccer injuries | 0 | — | — |
| ESPN rugby injuries | 0 | — | — |
| HBL news | 0 | — | — |
| Transfermarkt injury pages | 0 | — | — |

### What parses

- **ESPN injuries (HTML):** `.ResponsiveTable.Table__league-injuries` still
  matches in a 2025-01-15 snapshot (28 team boxes, 510 player cells) and in
  2024 snapshots. The 2026 capture cadence is unchanged.
- **Rotowire lineups:** div-based (`lineup is-nba`, `lineup__player`,
  `lineup__inj`); a 2026 snapshot yields 173 player entries and 12 team
  lineups. Soccer yields 346 entries. No tables, so parse by class.
- **Ourlads depth charts:** the index page links to per-team pages
  (`/nfldepthcharts/depthchart/BUF`); a team page has 6 tables and 52 rows and
  parses as static HTML.
- **Flashscore handball:** 697 KB but no `event__` markup; the content is
  loaded by JavaScript. Needs a headless browser and is low value.
- **Transfermarkt:** CDX finds no injury-page captures for the tested team
  path, and live requests return a 202 challenge.

### As-of rules that still apply

A capture is usable only when `captured_at <= start_time - 60 minutes`, it is
no more than seven days old, and it is not a recap or result page. Store URL,
capture time, digest and parsed values. Lineup pages are T-60 information, not
T-24h, and must be reported as a separate information state.

## GitHub and league endpoints

### Basketball — official NBA injury reports (best find)

Two complementary sources, both free:

1. `atlhawksfanatic/NBA-injury-reports` (GitHub): `raw_injury_reports.csv`,
   52 MB, **242,239 player-status rows across 3,023 reports and 944 game
   dates, 2018-12-17 to 2023-04-30**. Columns include report file, report
   header time, game date, game time, matchup, team, player, current status
   (Out/Questionable/Doubtful/Probable/Available) and reason. The repo's
   `download_results.csv` records the exact source URL for every report.
2. The NBA CMS still serves the PDFs: old pattern
   `Injury-Report_YYYY-MM-DD_HHPM.pdf` works from 2018-12 through 2025-12;
   the 15-minute pattern `Injury-Report_YYYY-MM-DD_HH_MMAM/PM.pdf` works from
   2026-01 onward. Probes confirmed 2024-01-15, 2025-01-15, 2025-11-15,
   2025-12-10 (old) and 2026-01-10, 2026-02-10, 2026-04-10, 2026-11-20 (new).
   `pdftotext -layout` produces clean rows (team appears once per block, so
   fill forward).

This covers the full 2024-25 and 2025-26 holdouts, so EXP-23 can be rerun
without Wayback. The last report before tip-off is the causal input.

### American football — nflverse depth charts and officials

- `depth_charts` release: one CSV per season (~3.4 MB for 2024) with
  `season, club_code, week, game_type, depth_team, position, depth_position,
  gsis_id, full_name`. Weekly, pre-match. Gives starter identity and depth
  quality (QB1 vs QB2, OL continuity).
- `officials` release: `game_id, official_name, position, official_id,
  season, week`. Referee assignments are published before the game; penalty
  tendency can be built from prior games.
- Already in v2: injuries, rest, division, roof, surface, temperature, wind.
- Still not in v2: depth chart continuity, referee, travel.

### Soccer — ESPN lineups and Understat xG

- ESPN summary API returns `rosters` with 11 starters per side for historical
  matches (`site.api.espn.com/apis/site/v2/sports/soccer/eng.1/summary?event=`);
  event ids come from the scoreboard by date. This is the only free,
  historical, dated lineup source found. It is T-60 information.
- Understat is reachable (200) and supplies per-match xG; use rolling prior
  matches only.
- StatsBomb open data has 80 competition-seasons with lineups (20 players per
  team) and event data, but only selected competitions (e.g. Bundesliga
  2023-24, Champions League, women's tournaments).
- FBref is Cloudflare-blocked from this server (403 challenge), so
  `soccerdata`-style scraping will fail without a browser.
- No archived ESPN soccer injury page exists.

### Baseball — status quo plus park/weather

- Retrosheet remains the bulk source; no new GitHub injury feed was found.
- MLB StatsAPI `teams` answers but `schedule` returns 406 from this server;
  do not depend on it.
- Park factors and weather remain derivable (Open-Meteo by venue).

### Rugby — ESPN summary rosters

- ESPN rugby scoreboard (`rugby/270557/scoreboard?dates=YYYYMMDD`) returns
  historical events; the summary endpoint returns `rosters` (46 athletes for a
  URC match). There is no `starter` flag, so starters must be inferred from
  position/jersey order.
- No GitHub bulk rugby dataset with lineups was found; `sportsdataverse` has
  no rugby repository.
- RugbyPass news is archived (446 captures) but is unstructured team news.

### Handball — venue and rest only

- No GitHub bulk source, no archived injury/lineup page, HBL pages not
  archived. The HBL and EHF APIs already in the export remain the source.
- Flashscore has 1,103 archived captures but is JavaScript-rendered.
- Venue, travel and cup congestion are derivable from the existing API fields.

### Tennis and hockey (context)

- `JeffSackmann/tennis_atp` and `tennis_wta` now return 404; only
  `tennis_MatchChartingProject` remains. The app's local Sackmann copy still
  works, but fresh pulls are at risk. Tennis is not in v2.
- NHL: ESPN NHL injuries has 2,626 captures; `fastRhockey` and MoneyPuck remain
  available. Hockey is not in v2.

## What this adds per sport

| Sport | New factor block | Source | Information state |
|---|---|---|---|
| Basketball | Official injury report (out/questionable/doubtful/probable, player burden, star-out) | NBA CMS PDFs + GitHub CSV | T-1h to T-24h, timestamped |
| NFL | Starter/depth continuity, QB1 status, referee | nflverse depth_charts, officials | Weekly pre-match |
| Soccer | Confirmed XI, lineup continuity, referee | ESPN summary API | T-60min |
| Rugby | Match-day squad and continuity | ESPN summary API | T-60min |
| Handball | Venue/travel/congestion | HBL/EHF APIs | Pre-match |
| Baseball | Park, weather (no new availability source) | Open-Meteo, venue | Pre-match |

## Recommended experiments, ranked

1. **EXP-23 rerun with official NBA reports.** Build the 2018-2025 report
   panel from the GitHub CSV plus generated PDF URLs, join the last pre-game
   report, and compare base vs availability on the 2024-25 holdout. Gate:
   paired-bootstrap interval excluding zero. This replaces the blocked Wayback
   pilot and has near-complete coverage.
2. **EXP-31 extension: NFL depth charts and officials.** Add QB1/OL continuity
   and referee penalty tendency to the injury block that already cleared.
   Report coverage per season; gate on the same holdout with the interval
   excluding zero.
3. **EXP-32: soccer confirmed-XI block.** Join ESPN lineups as T-60
   information, test on matches where both sides have coverage, and report the
   binary model separately from the T-24h model. Gate: interval excluding zero
   with calibration not worse.
4. **EXP-33: rugby squad block.** Same pattern with ESPN rosters; starters must
   be inferred, so report inference error.
5. **Wayback enrichment (background).** Collect ESPN injury pages for
   NFL/MLB/NHL with a one-worker, 5-second-spacing, cache-first collector over
   several days; use it for seasons where no official feed exists and as a
   cross-check on the NBA PDFs. Do not block the above experiments on it.
6. **Handball venue/travel block.** Derive from existing HBL/EHF fields; low
   expected gain, low effort.

## What not to use

- Any odds or prices from these sources (`HandballDataset_EloForecasting`
  ships a betting_odds.csv; ESPN summaries include `odds`). Excluded by rule.
- Retrospective injury spell tables (Kaggle "NBA injury stats", Transfermarkt
  end dates): the return date is future information at match time.
- Post-match box scores or lineups as if they were known at T-24h. Lineups are
  T-60 and must be labelled.
- Search snippets as evidence. Only dated captures or API rows with timestamps.
- Flashscore without a headless browser; the archived HTML is a shell.

## Open questions

- Does ESPN's summary API return rosters for older seasons (pre-2020)? The
  test used 2025; coverage should be measured before committing to EXP-32/33.
- How many NBA report PDFs are missing for 2023-2025? Generate URLs and count
  404/403 before building the panel.
- Does the NBA switch to the 15-minute pattern apply to the whole 2025-26
  season from January, or only the 2026-27 season? Probe a week of dates at
  the boundary.
- Wayback throughput: how many snapshots per hour before the block returns?
  Measure with a small overnight run.

## Suggested next actions

1. Write `scripts/nba_official_reports.py` (download, `pdftotext` parse, panel
   build) and run EXP-23 on the existing split.
2. Extend `kaggle_source_export.py` with NFL depth-chart and referee features
   for the next dataset version.
3. Prototype the ESPN soccer lineup join on one league and season, measure
   coverage, then decide on EXP-32.
4. Keep the Wayback collector at one worker and run it as a background job;
   it is enrichment, not a dependency.

## Update after the experiments ran

- NBA reports were collected for 1,561 game dates (2018-12 to 2026-06) and the
  panel is now a private dataset (`omnilution01/sportsprd-nba-injury-reports`).
  EXP-23 ran on Kaggle: unweighted status counts do **not** improve the base
  model (0.6076 vs 0.6080, CI [−0.0022, +0.0013]). The next block must weight
  by minutes or usage.
- NFL depth charts and officials were tested (EXP-34): no gain beyond the
  injury block (depth minus injury CI [−0.0072, +0.0089]).
- The six-sport CPU and GPU kernels were rerun and reproduce the previous
  results exactly.
