# Sports Prediction App — Build Plan

Version: 1.0  
Date: 2026-11-15  
Project root: `/opt/sports-prediction`  
Public path: `/sportsprd/`  
Launch target: Wednesday, 2026-11-18  
Mode: standalone ClodHost app, free-tier-first, non-commercial, local + Kaggle storage

## 1. Executive summary

Build a standalone sports prediction app with:

- four sports: hockey, tennis, volleyball, esports;
- hockey as the live launch sport;
- tennis as a second live candidate if data quality holds;
- volleyball and esports in shadow mode;
- temporary GitHub/CSV data now, replaced by Kaggle datasets;
- odds ingestion and cleaning before any model or UI use;
- a promptable Bet Builder;
- search-backed evidence and citations;
- a prediction ledger, settlement engine, debriefs, and learning loop;
- ClodHost hosting for API and frontend;
- local hot storage and Kaggle cold/training storage;
- no paid plans, no multi-account, no agent-accepted ToS.

Wednesday is realistic for the hockey vertical slice, dashboard, health, deploy, basic evidence, and Bet Builder MVP. Full four-sport live coverage and full auto-retraining are post-launch.

## 2. Reuse audit from the existing Paperclip work

The sports app is standalone. Reuse **patterns and contracts**, not the Paperclip runtime or database.

| Existing asset | Decision | Sports-app use |
|---|---|---|
| `queue` | **Port pattern** | SQLite WAL job queue for ingestion, settlement, training, search, deploy |
| `run-journal` | **Port pattern** | Durable run records for predictions, ingestion, backtests, deploys |
| `game-layer` | **Adapt concepts** | Evidence claims, vetting, source reputation, model reputation, debriefs |
| `context-builder` | **Adapt concept** | Evidence briefs and explanation bundles with citations |
| `model-allocator` | **Adapt concept** | LLM/search provider routing, fallback, health, cooldowns |
| `shared/upstash.ts` | **Port locally** | Rate limits, locks, idempotency in SQLite; do not add Upstash as a dependency |
| `shared/design-tokens.css` | **Reuse** | Consistent UI tokens if useful |
| `shared/ui.tsx` | **Optional reuse** | UI primitives if the frontend stack matches |
| `shared/schema.sqlite.sql` | **Reference only** | Table ideas, not the Paperclip schema |
| `worker-wrapper` | **Skip** | Not needed for sports-app runtime |
| `orchestrator/session-manager` | **Skip** | Not needed for sports-app runtime |
| LiteLLM / OpenCode / OpenWebUI | **Skip** | Too heavy for 3.7 GB; call providers directly |
| Mastra | **Skip** | Not needed |
| Upstash service | **Skip** | Local SQLite patterns instead |
| SubQ | **Add** | Optional publish/abstain/risk decision gate |
| Tavily / Firecrawl / official RSS | **Add** | Evidence and vetting layer; DuckDuckGo manual only |

## 3. Architecture

```text
Apache /sportsprd/
        |
        v
FastAPI app
  api/
  services/
    predictions
    odds
    settlement
    evidence
    bet_builder
    model_registry
  adapters/
    sports_data
    odds
    search
    llm
    subq
    queue
    journal
    evidence
    storage
    notifications
  sqlite/
    sports.sqlite
    jobs.sqlite
```

```text
ClodHost
  FastAPI, SQLite, current models, recent snapshots
  systemd timers for ingestion, settlement, search, metrics

Kaggle
  full datasets, training, backtests, old artifacts

GitHub
  code, CI, workflows, manifests, checksums

Frontend
  served from ClodHost at /sportsprd/
  no auth in launch build
```

## 4. Bounded contexts

```text
ingestion
odds
features
models
predictions
settlement
evidence
bet_builder
registry
api
ui
ops
```

Rules:

- no cross-context database access
- contracts are explicit
- adapters implement ports
- dependencies point inward
- no circular dependencies
- import-linter or equivalent boundary test in CI

## 5. Adapters to build

| Adapter | Responsibility |
|---|---|
| `SportsDataProvider` | NHL, tennis, volleyball, esports fixtures/results |
| `OddsProvider` | The Odds API, OddsPapi, MoviOdds, ESPN/PuckAPI, OddiWire/PandaScore |
| `SearchProvider` | Tavily primary, Firecrawl optional, official RSS fallback; DuckDuckGo manual only |
| `LLMProvider` | Optional prompt parsing and explanation generation |
| `SubQDecisionProvider` | Publish/abstain, risk, conflict decisions |
| `QueueStore` | SQLite WAL jobs, leases, retries, dead letter |
| `RunJournalStore` | Run records, steps, checkpoints, attempts |
| `EvidenceStore` | Claims, sources, citations, reliability |
| `ModelRegistry` | Artifacts, manifests, hashes, metrics, status |
| `StorageAdapter` | Local hot storage and Kaggle export/import |
| `NotificationAdapter` | Later: daily brief and alerts via ClodHost API |

## 5A. Harvard Dataverse temporary data

Added under `data/temp/dataverse/` from the Bet Better Pty Ltd Dataverse collection.

### Included

| Dataset | DOI | Rows kept | Size | Coverage |
|---|---|---:|---:|---|
| Line Movement: head-to-head | `10.7910/DVN/AONGK9` | 17 | 818 B | NHL, ATP/WTA Wimbledon, Canadian Open, Washington Open |
| Line Movement: spread/total points | `10.7910/DVN/AONGK9` | 7 | 406 B | NHL, same tennis events |
| Distance to close | `10.7910/DVN/AONGK9` | 2 | 186 B | NHL |
| Bookmaker Margin Panel | `10.7910/DVN/DPPU8O` | 343 | 22 KB | NHL, same tennis events |

Total extracted size: **23,862 bytes**.

### Excluded

- AFL Player Match Statistics 2000–2023 — Australian football is out of scope.
- Player-prop margin panel — props cover AFL, MLB, and WNBA only.

### Limitations

- These are **aggregate studies**, not raw event-level odds snapshots.
- The line-movement title references 11.7M snapshots, but the published files are small aggregate tables.
- Tennis coverage is limited to three 2026 tournaments.
- No volleyball or esports coverage.
- Use only for market-movement priors, margin benchmarks, snapshot timing, and CLV expectations.
- Do not use as team-level historical odds for model training.

License: **CC BY 4.0**. Attribution required.

## 5B. GitHub temporary data

Added under `data/temp/github/tennis_sackmann/`.

| Item | Value |
|---|---:|
| Source | `Aneeshers/tennis-sackmann-archive` |
| License | CC BY-NC-SA 4.0 |
| Files | 18 |
| Size | 34,519,084 bytes (~33 MB on disk) |
| Coverage | ATP/WTA matches 2020–2026, players, 2020s rankings |
| Odds included | No |
| Use | recent match history, surface/player features, rankings, backtesting |

Excluded:

- `0xsimulacra/MLT` — 20 MB but no clear license
- `Akareps/tennis_match_predictor` — 6.8 MB but no clear license
- `GustavoBelaunde2004/volleyball-predictor-backend` — 110 KB but no clear license
- `openvolley/datavolley` — parser/examples, not a reliable match dataset
- `pnxenopoulos/awpy` — 300 MB repo, no bundled match data
- `OddsHarvester`, `oddsportal-scrape`, `pinnacle-odds` — scrapers/docs/fixtures, not current odds
- `coreyjs/nhl-api-py` — Apache-2.0 client library, not a dataset
- `sportsdataverse/fastRhockey` — R package/fixtures, use NHL API directly

Current games and odds are **not** sourced from GitHub. They come from live APIs:

- Hockey: NHL API + The Odds API/ESPN/PuckAPI
- Tennis: The Odds API/OddsPapi/MoviOdds
- Volleyball: Highlightly/OddsPapi/API-Volleyball
- Esports: PandaScore/OddiWire/OpenDota/Leaguepedia

## 6. Data model

Core tables:

```text
events
teams
players
odds_raw
odds_normalized
odds_validated
odds_snapshots
odds_quarantine
predictions
outcomes
settlements
feature_snapshots
model_versions
model_metrics
evidence
source_reliability
vetting_queue
debriefs
bet_builder_runs
bet_builder_legs
jobs
run_journal
run_steps
run_checkpoints
provider_attempts
data_quality_checks
drift_metrics
```

Rules:

- UTC timestamps
- decimal odds at boundaries
- probability 0–1
- stable event IDs
- immutable predictions
- source and license recorded
- provisional data tagged
- no full articles or HTML

## 7. SubQ integration

SubQ is optional and never on the critical path.

Use it for:

- `publish_gate`: publish, abstain, or review
- `risk_tier`: low, medium, high
- `source_conflict`: trust model, trust source, or abstain
- `bet_builder_intent`: classify constraints when the prompt is ambiguous

Do not use it for:

- numeric probability prediction
- final Bet Builder optimization
- replacing deterministic rules
- anything that blocks the app if SubQ is unavailable

Fallback:

```text
SubQ unavailable -> deterministic policy -> human review if high risk
```

Record every decision: prompt hash, model, response, latency, fallback reason.

## 8. Search and evidence

Pipeline:

```text
query template -> SearchProvider -> extract -> dedupe -> evidence table
-> source reliability -> vetting flags -> UI citations
```

Query templates:

- hockey: injury report, starting goalie, back-to-back
- tennis: withdrawal, retirement, surface, fatigue
- esports: roster change, stand-in, patch
- volleyball: lineup, setter, injury

Rules:

- official sources first
- no full article storage
- citations required
- cache required
- prompt-injection tests required
- no direct probability change from one article

## 9. Bet Builder

MVP:

- prompt or form constraints
- max 3 legs
- independent probability
- minimum edge filter
- one leg per event
- no same-game parlay
- safest / best value / balanced modes
- correlation warnings
- no auto-bet

Full version:

- cross-sport correlation
- max 6 legs
- beam search or dynamic programming
- bookmaker parlay price validation
- backtested combo performance

## 10. Learning loop

```text
Publish -> Settle -> Score -> Diagnose -> Retrain -> Shadow -> Promote -> Monitor
```

Tables and services:

- prediction ledger
- outcome ingestion
- settlement engine
- Brier, log loss, calibration, CLV
- debrief taxonomy
- drift detection
- model registry
- champion/challenger
- promotion gates

Retraining schedule:

- daily: settlement and metrics
- weekly: challenger retrain and shadow
- monthly: full retrain, dependency review, restore test

## 11. Build phases

### Phase 0 — Foundation

Owners: `lead-architect`, `backend-engineer`, `devops-engineer`, `qa-engineer`

Deliverables:

- FastAPI skeleton
- config and `.env` loading
- SQLite schema and migrations
- `/healthz`
- structured logging
- CI workflow
- secret scan
- test harness

Gate:

- app starts
- health check passes
- unit test passes
- no secret in repo

Estimate: 4–6 hours.

### Phase 1 — Temporary data and odds cleaning

Owners: `data-engineer`, `data-quality-engineer`, `sports-domain-analyst`

Deliverables:

- four sport adapters
- temporary data manifest
- odds raw/normalized/validated tables
- quarantine table
- coverage report
- idempotent ingestion
- source and license metadata

Gate:

- ingestion runs twice without duplicates
- coverage report exists
- bad odds quarantined
- no raw odds reach the UI

Estimate: 8–12 hours.

### Phase 2 — Baseline models and Kaggle

Owners: `data-scientist`, `mlops-engineer`, `data-engineer`

Deliverables:

- hockey totals baseline
- tennis baseline
- shadow esports/volleyball baselines
- walk-forward backtest
- calibration artifact
- model manifest and hash
- Kaggle notebook and private dataset

Gate:

- baseline beats trivial baseline
- calibration recorded
- artifact hash verified
- model card written

Estimate: 8–12 hours.

### Phase 3 — Serving API and frontend

Owners: `backend-engineer`, `frontend-engineer`, `ux-engineer`, `qa-engineer`

Deliverables:

- fixtures endpoint
- predictions endpoint
- model metadata endpoint
- track record endpoint
- evidence endpoint
- frontend at `/sportsprd/`
- footer on every page
- loading, empty, stale, error states

Gate:

- E2E main flow passes
- mobile and desktop
- keyboard accessible
- no guaranteed-win copy
- footer present

Estimate: 10–14 hours.

### Phase 4 — Evidence, search, and SubQ

Owners: `ai-search-engineer`, `security-engineer`, `data-quality-engineer`

Deliverables:

- Tavily adapter
- Firecrawl adapter
- official RSS/allowlisted fallback; DuckDuckGo manual only
- evidence extraction
- citations
- source reliability
- SubQ publish gate with deterministic fallback

Gate:

- prompt-injection tests pass
- citations stored
- fallback works
- no direct probability change from one source

Estimate: 8–10 hours.

### Phase 5 — Learning loop and operations

Owners: `mlops-engineer`, `sre`, `data-scientist`, `devops-engineer`

Deliverables:

- settlement engine
- metrics
- debriefs
- drift checks
- systemd timers
- Apache config
- backups and restore
- rollback
- monitoring

Gate:

- settlement tests pass
- rollback tested
- restore tested
- health check covers DB, model, data freshness

Estimate: 8–10 hours.

### Phase 6 — Launch

Owners: `product-owner`, `release-manager`, `sre`, `qa-engineer`

Deliverables:

- hockey live
- tennis shadow
- volleyball/esports shadow
- Bet Builder MVP
- launch checklist
- status page

Gate:

- P0 checklist complete
- no critical security issue
- rollback ready
- owner on call

Estimate: 4–6 hours.

### Phase 7 — Run & Improve

Owners: `sre`, `mlops-engineer`, `data-quality-engineer`, `data-scientist`, `qa-engineer`, `security-engineer`, `product-owner`

Deliverables:

- daily automated jobs
- weekly challenger retrain
- monthly full retrain
- model promotion gates
- incident postmortems
- dependency updates

## 12. Wednesday timeline

### Sunday, Nov 15
- Phase 0
- Phase 1 start
- schema and temporary data manifest
- frontend shell at `/sportsprd/`
- GitHub repo setup once authenticated

### Monday, Nov 16
- Phase 1 complete
- Phase 2
- Phase 3 start
- hockey predictions API and dashboard

### Tuesday, Nov 17
- Phase 3 complete
- Phase 4
- Phase 5
- integration, tests, deploy, rollback
- shadow sports

### Wednesday, Nov 18
- Phase 6 launch
- monitor freshness, latency, memory, disk
- freeze non-critical changes
- post-launch Run & Improve handoff

## 13. P0 / P1 / P2

### P0 — launch blockers
- repo, CI, secret scan
- schema and migrations
- temporary data adapters
- odds cleaning
- hockey predictions
- API and dashboard
- footer
- health check
- deploy and rollback
- no-secret verification

### P1 — launch differentiators
- search evidence and citations
- SubQ publish gate
- Bet Builder MVP
- track record
- tennis shadow
- data-quality dashboard

### P2 — after launch
- full Bet Builder optimizer
- cross-sport correlation
- automated retraining
- champion/challenger promotion
- ensemble weighting
- volleyball/esports live
- auth
- Vercel frontend
- daily email/SMS brief

## 14. Testing and quality gates

- TDD for domain logic, settlement, probability math, Bet Builder
- BDD for product behavior
- unit, contract, integration, E2E, smoke, property-based, load
- import-linter boundary tests
- secret scan
- dependency scan
- no flaky network tests in the default suite
- critical-path coverage, not coverage theater

## 15. Storage and retention

ClodHost:

- hot tier
- 90–180 days of detailed snapshots
- current models
- serving SQLite
- recent evidence
- backups

Kaggle:

- full history
- training datasets
- backtests
- old artifacts

Retention:

- predictions and outcomes: forever
- odds: 12 months, decision-point snapshots
- features: 12 months
- evidence: 12 months
- search cache: 7–30 days
- logs: 14–30 days
- models: champion + 2 challengers
- backups: 7 daily, 4 weekly, 3 monthly

## 15A. ClodHost compliance constraints

These are hard constraints from the ClodHost terms.

- **No SSH.** All server interaction goes through the official ClodHost chat interface. Do not add SSH deploy keys or GitHub Actions SSH deployment.
- **No automated use of the included Claude account.** Do not use ClodHost chat credentials from scripts, cron, queues, webhooks, bots, relays, or self-prompting agents.
- **No background sub-agent loops.** The Run & Improve Pod uses deterministic Python jobs. If an LLM is needed, use a separate user-supplied external API key, not the included ClodHost Claude account.
- **No scraping in violation of third-party terms.** Use authorized APIs and official RSS feeds. Do not ship OddsPortal, Pinnacle, or DuckDuckGo scrapers as automated production sources.
- **Email/SMS are transactional only.** ClodHost limits: 100 emails and 100 texts per account per 24 hours. No marketing or bulk mail. Park email/SMS until there is an opt-in transactional use case.
- **Gambling is not specifically named in the terms.** The relevant clauses are law compliance and not facilitating illegal activity. Keep the app non-commercial, no bet acceptance, no money handling, no bookmaker integration, no affiliate links, age gate, and jurisdiction restrictions. Keep the Bet Builder behind a feature flag and ask ClodHost support for written confirmation before making it public.
- **Resource limits.** The S plan is 4 GB RAM / 40 GB disk. Keep the app within 1 uvicorn worker, 2 search workers, and the local/Kaggle split.

## 16. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Temporary data coverage is thin | Shadow mode for volleyball/esports; provisional badges |
| Odds free-tier limits | Provider fallback; cache; coverage report |
| Model quality not proven by Wednesday | Baseline + calibration + abstain gate; no overclaim |
| 3.7 GB RAM | 1 uvicorn worker; 2 search workers; memory caps |
| 25 GB disk | Hot/cold split; retention; no raw demos locally |
| Search ToS and prompt injection | Official feeds first; allowlist; cache; injection tests |
| SubQ quota or outage | Deterministic fallback; not on critical path |
| Kaggle automation limits | Weekly training; artifact manifest; last-known-good |
| GitHub auth not ready | Local git continues; remote push when authenticated |

## 17. Open blockers

- GitHub CLI authentication
- private repo creation and remote push
- Kaggle token and private dataset
- odds provider keys
- search provider keys
- GitHub Actions secrets
- chat-driven deploy path (no SSH)
- final confirmation of volleyball/esports shadow mode

## 18. Definition of done for launch

- hockey predictions visible at `/sportsprd/`
- every pick has probability, odds, confidence, timestamp, model version, freshness
- responsible-gambling footer on every page
- no raw odds in the UI
- health check green
- deploy and rollback tested
- no secrets in repo, logs, or frontend
- tests pass
- P0 checklist complete
