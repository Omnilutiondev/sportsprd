# Bet Builder — Product Requirements Document

Version: 1.0  
Date: 2026-11-15  
Status: separate local build  
Host: owner’s local machine  
ClodHost role: neutral read-only predictions API only

## 1. Purpose

Build a promptable Bet Builder that accepts a natural-language request and returns a compiled list of candidate combinations across hockey, tennis, volleyball, and esports, using prediction statistics from the sportsprd API.

The Bet Builder is a separate local application. It is not hosted on ClodHost and does not write to ClodHost.

## 2. Goals

- accept a prompt such as “build the safest 3-leg combo across hockey and tennis”
- convert the prompt into validated constraints
- fetch current predictions and odds metadata from the sportsprd API
- filter stale, low-confidence, or unsupported candidates
- generate combinations under user constraints
- show combined odds, modeled joint probability, edge, confidence, and warnings
- explain why each leg is included
- support safest, best-value, and balanced modes
- keep the user in control
- no auto-betting

## 3. Non-goals

- no bet placement
- no bookmaker account integration
- no money handling
- no affiliate links
- no auto-betting
- no guarantee of profit
- no in-play betting
- no public multi-user accounts in the first version
- no raw data redistribution

## 4. Users

### Primary user
A statistically literate sports fan who wants a constrained combination from model probabilities.

### Secondary user
The app owner, testing and comparing combinations against market prices.

## 5. User stories

- As a user, I can type a prompt and get a combination that matches my constraints.
- As a user, I can set maximum legs, sports, risk level, minimum edge, and time window.
- As a user, I can see why each leg was selected.
- As a user, I can see correlation and freshness warnings.
- As a user, I can compare safest, best-value, and balanced results.
- As a user, I can copy or save a combination.
- As a user, I can see that no bet is placed automatically.

## 6. Functional requirements

### 6.1 Prompt input

The UI provides:

- free-text prompt
- example prompt chips
- constraint controls
- “Build combination” button

Example prompts:

- “Safest 3-leg combo across hockey and tennis tonight.”
- “Best value combo, max 4 legs, minimum 3% edge.”
- “Volleyball and esports only, max 2 legs, low risk.”
- “Avoid same-game legs and stale odds.”

### 6.2 Constraint parsing

Parse into:

```json
{
  "sports": ["hockey", "tennis"],
  "max_legs": 3,
  "objective": "max_probability",
  "min_joint_probability": 0.5,
  "min_edge": 0.03,
  "risk": "low",
  "exclude_same_game": true,
  "time_window_hours": 24
}
```

Rules:

- deterministic parser first
- optional LLM parser only for ambiguous natural language
- validate with Pydantic
- fall back to form controls if parsing fails
- never let the parser invent sports, markets, or constraints

### 6.3 Candidate fetch

Fetch from sportsprd API:

```text
GET /api/v1/events?status=upcoming&sports=...
GET /api/v1/predictions?event_id=...
GET /api/v1/models
GET /api/v1/evidence?event_id=...
```

Candidate fields:

- event ID
- sport
- start time
- market
- selection
- line
- model probability
- fair odds
- book odds
- confidence
- model version
- data freshness
- evidence summary

### 6.4 Candidate filtering

Reject candidates when:

- event has started
- odds are stale
- prediction is stale
- confidence is below threshold
- market is unsupported
- line is missing
- model version is retired
- evidence contradicts the pick
- no current odds exist

### 6.5 Correlation rules

Default:

- one leg per event
- no same team or player
- no opposite outcomes
- no same-game parlay
- penalize same-sport legs
- reject duplicate selections

Correlation warnings:

- same sport
- same start time
- same player/team
- same market family
- contradictory evidence

### 6.6 Optimization modes

#### Safest
Maximize modeled joint probability.

#### Best value
Maximize expected value:

```text
EV = joint_probability × combined_decimal_odds − 1
```

#### Balanced
Weighted score:

```text
score =
  0.45 * joint_probability
+ 0.35 * EV
+ 0.10 * confidence
+ 0.10 * freshness
- correlation_penalty
```

### 6.7 Combination output

Each result includes:

- combination ID
- objective
- legs
- combined decimal odds
- modeled joint probability
- expected value
- risk score
- correlation score
- data freshness
- model versions
- warnings
- explanation

### 6.8 Leg output

Each leg includes:

- sport
- event
- start time
- market
- selection
- line
- model probability
- fair odds
- book odds
- edge
- confidence
- evidence summary
- freshness

### 6.9 Save and share

- save locally
- copy as text
- export JSON
- no public sharing by default
- no affiliate links

## 7. Local backend API

```text
POST /api/combinations
GET  /api/combinations/{id}
POST /api/combinations/{id}/save
GET  /healthz
```

Request:

```json
{
  "prompt": "safest 3-leg combo across hockey and tennis",
  "constraints": {
    "sports": ["hockey", "tennis"],
    "max_legs": 3,
    "objective": "max_probability",
    "min_edge": 0.03,
    "risk": "low",
    "time_window_hours": 24
  }
}
```

Response:

```json
{
  "combination_id": "...",
  "objective": "max_probability",
  "legs": [],
  "combined_odds": 3.41,
  "model_joint_probability": 0.24,
  "expected_value": -0.18,
  "risk_score": 62,
  "warnings": ["negative EV at current price"],
  "created_at": "..."
}
```

## 8. Local data model

```text
combination_runs
combination_legs
combination_results
saved_combinations
api_cache
```

No user accounts in v1.

## 9. Algorithm

1. Parse prompt into constraints.
2. Fetch candidates from sportsprd API.
3. Filter stale, low-confidence, unsupported, or contradictory candidates.
4. Enforce correlation rules.
5. Enumerate combinations up to max legs using beam search.
6. Compute combined odds and joint probability.
7. Apply correlation penalty.
8. Score by selected objective.
9. Return top three combinations.
10. Explain each result.

Joint probability:

- independent legs: product of probabilities
- correlated legs: product plus penalty or copula adjustment
- never present correlated legs as independent

## 10. UX

### Prompt screen
- prompt box
- example chips
- constraints
- build button

### Results screen
- safest / best value / balanced tabs
- combination summary
- leg cards grouped by sport
- “why this combination”
- correlation warnings
- freshness warnings
- negative EV warning
- copy / save / export

### Footer
Every page shows:

> Predictions are statistical estimates, not guarantees. No bet is risk-free. This app does not accept bets or handle money. You must be of legal age in your jurisdiction. If you or someone you know has a gambling problem, contact your local gambling-support service.

## 11. Security

- ClodHost API key stored server-side
- no secrets in browser
- read-only API key
- rate limits
- CORS restricted to local app origin
- no write access to ClodHost
- no raw data storage beyond cache
- logs exclude secrets and PII

## 12. Safety and legal

- no auto-betting
- no money handling
- no bookmaker integration
- no affiliate links
- age gate
- jurisdiction notice
- responsible-gambling footer
- no guaranteed-win language
- local legal review before public use

## 13. Acceptance criteria

- prompt produces a valid constraint object
- invalid prompt falls back to form controls
- candidates are fetched from sportsprd API
- stale odds are rejected
- same-game legs are rejected by default
- top three combinations returned
- combined odds and joint probability displayed
- negative EV warning shown
- evidence summary shown
- no auto-bet path exists
- footer present on every page
- API key never appears in the browser
- tests cover parsing, filtering, correlation, optimization, and warnings

## 14. Test plan

- unit tests for parser and validators
- unit tests for probability and EV math
- unit tests for correlation rules
- contract tests against mocked sportsprd API
- integration test with recorded API fixtures
- property-based tests for odds and probabilities
- E2E test for prompt → results → save
- security test for secret exposure
- accessibility test for keyboard and contrast

## 15. Build phases

| Phase | Work | Estimate |
|---|---|---:|
| 1 | local app scaffold, API client, schema | 3–4h |
| 2 | prompt parser and constraints | 3–4h |
| 3 | candidate filtering and correlation | 4–5h |
| 4 | optimizer and scoring | 4–6h |
| 5 | UI and result cards | 5–7h |
| 6 | tests, security, accessibility | 4–6h |
| 7 | local deployment and runbook | 2–3h |

MVP: 12–16 hours.  
Full version: 28–36 hours.

## 16. Out of scope for v1

- user accounts
- public hosting
- bet placement
- bookmaker integration
- affiliate links
- in-play combinations
- automatic staking
- bankroll management
- social features
