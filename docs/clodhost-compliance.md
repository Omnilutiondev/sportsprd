# ClodHost Compliance Review

Date: 2026-11-15  
Project: `/opt/sports-prediction`  
Public path: `/sportsprd/`

## Scope reviewed

- standalone sports prediction app on ClodHost
- hockey, tennis, volleyball, esports
- temporary GitHub/Dataverse data, Kaggle training
- odds APIs and search/evidence adapters
- Bet Builder
- prediction ledger, settlement, retraining
- Build Pod and Run & Improve Pod
- ClodHost hosting, Apache, systemd, local + Kaggle storage
- no paid plans, no multi-account, no agent-accepted ToS

## ClodHost terms reviewed

- https://clodhost.com/llms.txt
- https://clodhost.com/terms
- https://clodhost.com/faq

## Clear conflicts found

### 1. SSH deployment — conflict

ClodHost terms prohibit:

> “Access your server via SSH or any method other than the official ClodHost chat interface”

> “Direct SSH access to your server and any automated or programmatic use of the Claude account are strictly prohibited.”

The earlier plan included GitHub Actions SSH deployment and `DEPLOY_SSH_KEY`.

Status: **removed from the plan**. Deployment must be chat-driven through the official ClodHost interface. GitHub Actions may build and test, but not SSH into the server.

### 2. Automated Claude / sub-agent usage — conflict for free use

ClodHost free AI use requires:

1. submission through the ClodHost chat interface;
2. a human typing the prompt at that moment;
3. the included free default model.

Scripts, cron jobs, queues, webhooks, bots, relays, self-prompting agents, sub-agents, heartbeats, and idle timers are billed or prohibited.

The earlier “Run & Improve Pod” and daily background agents implied automated Claude/sub-agent use.

Status: **redesigned**. Background jobs are deterministic Python or authorized external API calls. No ClodHost Claude calls from automation. No background sub-agent loops.

### 3. Scraper-based search and odds — conflict

ClodHost terms prohibit:

> “Scrape, mine, or collect data in violation of third-party terms”

The earlier plan included OddsPortal/Pinnacle scrapers and a DuckDuckGo fallback.

Status: **removed from production**. Use authorized APIs and official RSS feeds. DuckDuckGo is manual-only. OddsPortal/Pinnacle scrapers are not part of the build.

### 4. Email/SMS daily brief — restriction

ClodHost limits:

- 100 emails and 100 texts per account per 24 hours
- US and Canada numbers only
- transactional messages only, not marketing or bulk mail

A daily newsletter or bulk brief would conflict.

Status: **parked**. If added later, it must be transactional, opt-in, and within limits.

## Not explicitly prohibited, but legal/risk review needed

### Sports betting / prediction app

ClodHost terms do **not** mention gambling, betting, wagering, or prediction markets. The relevant clauses are:

- “Build applications that violate any laws or regulations”
- “Create applications that facilitate illegal activities”

A non-commercial prediction/analytics app that does not accept bets, hold money, or integrate bookmaker accounts is lower risk. A Bet Builder that recommends wagering combinations may be treated differently depending on jurisdiction.

Required safeguards:

- non-commercial only
- no bet acceptance
- no money handling
- no bookmaker account integration
- no affiliate links
- no auto-bet
- age gate and jurisdiction notice
- responsible-gambling footer
- written confirmation from ClodHost support before launching Bet Builder

If ClodHost support says gambling-adjacent apps are not allowed, remove Bet Builder and pivot to “sports analytics” without wagering recommendations.

### Odds API and data licenses

- The Odds API, OddsPapi, MoviOdds, PandaScore, OddiWire, Tavily, and Firecrawl each have their own terms.
- Do not redistribute data beyond what their terms allow.
- Sackmann tennis data is CC BY-NC-SA 4.0; non-commercial use confirmed; attribution required.
- Harvard Dataverse data is CC BY 4.0; attribution required.

### Resource use

The server is 2 vCPU / 3.7 GB RAM / 25 GB free.

- keep 1 uvicorn worker
- maximum 2 search workers
- no training on ClodHost
- no large crawls
- no background sub-agent loops
- local hot data only; Kaggle for cold/training data

## Compliant parts

- app hosted on ClodHost, not Vercel
- no paid plans or upgrades
- no multi-account quota evasion
- no credentials in chat or git
- no SSH if the plan changes are followed
- no automated Claude usage if the plan changes are followed
- no scraper-based production data
- local + Kaggle storage
- git history maintained
- headless browser testing planned
- responsible-gambling footer approved

## Required plan changes

1. No SSH deployment. Use chat-driven deployment.
2. No automated ClodHost Claude or sub-agent loops.
3. Deterministic background jobs only.
4. No OddsPortal/Pinnacle/DuckDuckGo automated scraping.
5. Park email/SMS until there is an opt-in transactional use case.
6. Ask ClodHost support for written confirmation on gambling-adjacent content.
7. Keep Bet Builder behind a feature flag until that confirmation.
8. Keep the app non-commercial, no money handling, no affiliate links, no auto-bet.

## External hosting boundary

Moving a feature to another host does **not** automatically make it allowed on ClodHost.

- ClodHost terms govern the use of ClodHost, including code built and data served from it.
- A separate frontend that consumes a ClodHost prediction API can reduce exposure, but it is not a guaranteed workaround.
- The ClodHost API should remain neutral: events, probabilities, model metadata, evidence, calibration. No bet-builder endpoint, no wagering recommendations, no bookmaker integration.
- Any external Bet Builder needs its own host with an acceptable-use policy that explicitly permits lawful gambling-adjacent content, plus legal review and age/jurisdiction controls.
- Vercel Hobby is not a safe harbor: it is non-commercial only, has an undefined “objectionable purpose” restriction, and can be disabled at Vercel’s discretion.
- Ask ClodHost support for written approval before exposing prediction data specifically for a betting frontend.

### Go / no-go

| Feature | ClodHost | External host |
|---|---|---|
| Sports statistics and model probabilities | Go | Go |
| Calibration, track record, CLV | Go | Go |
| Evidence and citations | Go | Go |
| Odds comparison | Conditional on provider terms | Conditional |
| Bet Builder / combination recommendations | No-go until written approval | Only with explicit gambling-friendly AUP and legal review |
| Affiliate links / bookmaker sign-up | No-go | Not recommended |
| Money handling / auto-bet | No-go | No-go |
| Scraper-based odds/search | No-go | No-go |
| SSH / automated ClodHost Claude | No-go | Not applicable |

### Three-provider split: ClodHost + Codespaces + Vercel

A possible split:

```text
ClodHost:
  PRD / documentation
  neutral read-only predictions API
  no Bet Builder logic
  no betting UI
  no affiliate links
  no money handling

GitHub Codespaces + Copilot:
  code authoring
  tests and CI
  no runtime hosting

Vercel:
  Bet Builder frontend/backend
  consumes ClodHost prediction API
  no raw data or model artifacts
  no ClodHost credentials in the browser
```

Assessment:

- **ClodHost:** lower exposure than hosting the Bet Builder there, but the API/data use still needs written approval. Building a prohibited feature on ClodHost can still be a terms issue even if it is hosted elsewhere.
- **GitHub Codespaces/Copilot:** GitHub’s AUP does not name gambling or betting. The relevant clauses are lawfulness and not promoting unlawful activity. Copilot terms incorporate the AUP. Codespaces is not a hosting service.
- **Vercel:** the AUP does not name gambling or betting. Hobby is non-commercial only, and the undefined “objectionable purpose” clause gives Vercel discretion to disable the project. This is not a safe harbor.
- **All three:** each provider can restrict independently. This is risk distribution, not elimination.

Required approvals before launch:

1. ClodHost support: written approval for a neutral prediction API consumed by a separate Bet Builder.
2. Vercel support: written confirmation that a non-commercial Bet Builder is not an “objectionable purpose.”
3. Legal review for target jurisdictions.
4. Age gate, jurisdiction notice, responsible-gambling footer.
5. No money, no affiliate, no bookmaker integration, no auto-bet.

## Bottom line

The core build does **not** inherently breach ClodHost’s terms, but the earlier plan contained three real conflicts:

- SSH deployment
- automated Claude/sub-agent usage
- scraper-based odds/search

Those are now removed. Gambling-adjacent content is not explicitly prohibited, but it needs legal review and written ClodHost confirmation before the Bet Builder is public.
