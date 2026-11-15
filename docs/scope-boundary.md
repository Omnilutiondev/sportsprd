# Scope Boundary

Date: 2026-11-15  
Project: `/opt/sports-prediction`  
Public path: `/sportsprd/`

## ClodHost: sportsprd

ClodHost hosts the sports analytics and prediction product:

- hockey, tennis, volleyball, and esports data
- model probabilities and fair odds
- calibration, track record, and CLV
- evidence and citations
- fixtures, model metadata, and data freshness
- neutral read-only predictions API
- responsible-gambling footer
- age gate and jurisdiction notice
- in-app alerts
- deterministic background jobs for ingestion, settlement, metrics, and retraining

The Bet Builder is a separate local build. See `docs/bet-builder-prd.md`.

## Separate local build: Bet Builder

The Bet Builder is built and hosted on the owner’s local machine.

- consumes the ClodHost read-only predictions API
- no auto-betting
- no money handling
- no bookmaker account integration
- no affiliate links
- age gate and jurisdiction notice
- responsible-gambling footer

## Data sharing

ClodHost exposes neutral prediction data only:

```text
/api/v1/events
/api/v1/predictions
/api/v1/models
/api/v1/evidence
/api/v1/calibration
```

Shared fields:

- event IDs
- teams and start times
- model probability
- fair odds
- confidence
- model version
- data freshness
- calibration metrics
- evidence URLs and snippets

Controls:

- read-only scoped key
- server-to-server auth
- rate limits
- short cache TTL
- audit log
- no secrets in the browser
- instant revocation

## Operating model

- all server interaction uses the official ClodHost chat interface
- background jobs are deterministic Python or authorized external API calls
- data sources are authorized APIs and official RSS feeds
- email and SMS are transactional only
- local hot storage plus Kaggle cold/training storage
- non-commercial use

## Build ownership

- Build Pod: features, architecture, data, models, UI, tests
- Run & Improve Pod: daily deterministic jobs, reliability, data quality, model improvement
- Bet Builder: separate local build with its own PRD and deployment
