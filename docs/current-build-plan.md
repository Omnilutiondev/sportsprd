# sportsprd — Current Build Plan

Date: 2026-11-15  
Repo: https://github.com/Omnilutiondev/sportsprd  
Visibility: private  
Public app path: `/sportsprd/`

## Status snapshot

Updated 2026-11-15 17:25 UTC.

| Item | Status |
|---|---|
| GitHub auth | Connected as `Omnilutiondev`, scopes include `workflow` |
| Private repo | `Omnilutiondev/sportsprd` |
| Local branch | `main`, rebased on remote, pushed |
| Existing Copilot branch | `copilot/integrate-github-actions-kaggle` preserved |
| GitHub Actions workflow | `ci.yml` committed and pushed |
| Kaggle secret | Present as `KAGGLE` |
| Kaggle CLI | Installed in `.venv` |
| Kaggle dataset | Not created yet (deferred; not a launch dependency) |
| Kaggle notebook | Not created yet (deferred) |
| Kaggle training | Not run yet (deferred) |
| FastAPI app | Built, live at `/sportsprd/` |
| Frontend | Built, deployed, verified in headless Chromium |
| Hockey moneyline model | Active, published behind the 0.005 gate |
| Hockey totals model | Shadow (validation edge 0.0017) |
| Temporary data | Hockey backfilled from 2017-09; tennis archive ingested |
| Tennis baseline | Built; registered as shadow (no future fixtures) |
| Evidence layer | ESPN NHL news API, sanitized, citations rendered |
| Settlement engine | Built and unit tested; first live settlements after tonight's finals |
| Ops | systemd service + timers, Apache proxy, backups, rollback tested |
| Bet Builder | Out of ClodHost scope |
| Public odds/edge | Removed |
| Auth | Not in launch build |
| Email/SMS | Not in launch build |

## What I am doing now

1. Add the Kaggle training workflow.
2. Create a private Kaggle dataset from the licensed tennis data.
3. Create a private Kaggle script notebook.
4. Run the CPU baseline.
5. Download the model, metrics, calibration, and sample predictions.
6. Build the FastAPI serving layer.
7. Build the `/sportsprd/` frontend.
8. Add age gate, jurisdiction notice, and statistical-estimates disclaimer.
9. Publish prediction and report pages.
10. Verify public URLs.
11. Commit and push each meaningful change.

## What you need to do

### 1. Add the GitHub workflow scope

Current token scopes: `gist`, `read:org`, `repo`.

The workflow file cannot be pushed without `workflow`.

Run:

```text
! gh auth refresh -s workflow
```

Complete the device flow.

### 2. Confirm the `KAGGLE` secret format

The repository has one secret named `KAGGLE`.

The workflow accepts any of these formats:

**Full `kaggle.json` JSON — recommended**

```json
{"username":"your-kaggle-username","key":"your-kaggle-key"}
```

**Username and key on two lines**

```text
your-kaggle-username
your-kaggle-key
```

**Username:key**

```text
your-kaggle-username:your-kaggle-key
```

If the secret is only the key, the workflow will fail because it cannot know the username. Update the `KAGGLE` secret to one of the formats above.

Do not paste the secret into chat.

### 3. Optional keys

Not currently set:

- `ODDS_API_KEY` — only if current tennis fixtures are needed
- `TAVILY_API_KEY` — only if evidence/citations are needed at launch

Hockey current fixtures use the free NHL API.

## Workflow behavior

File:

```text
.github/workflows/kaggle-tennis.yml
```

Triggers:

- manual `workflow_dispatch`
- weekly schedule, Monday 04:17 UTC

Steps:

1. Check out the repo.
2. Install Python 3.12 and Kaggle CLI.
3. Read the `KAGGLE` secret and write `~/.kaggle/kaggle.json` with `chmod 600`.
4. Download the licensed Sackmann tennis subset.
5. Create or update private Kaggle dataset `sportsprd-tennis-core`.
6. Copy `analysis/run_analysis.py` into the Kaggle kernel.
7. Create private Kaggle kernel `sportsprd-tennis-baseline`.
8. Push the kernel.
9. Poll until complete.
10. Download outputs.
11. Upload outputs as a GitHub Actions artifact.

Kaggle settings:

- CPU only
- GPU disabled
- internet disabled
- private kernel
- private dataset

## Free-tier guardrails

### GitHub

- Private repo: 2,000 Actions minutes/month
- Workflow estimate: 10–20 minutes per run
- Weekly run: roughly 40–80 minutes/month
- No paid runners
- No SSH deployment
- No Codespaces needed for sportsprd

### Kaggle

- CPU only; no GPU
- Session limit: 12 hours; run is minutes
- Working disk: 20 GB; data is ~35 MB
- Private dataset limit: 200 GB; data is ~35 MB
- Internet disabled; pandas/sklearn/joblib are preinstalled
- No background execution
- One account
- No paid accelerators

## What is already published

Reports:

- https://omnilutioncorp.clodhost.com/sportsprd/reports/

Bet Builder PRD:

- https://omnilutioncorp.clodhost.com/sportsprd/downloads/

## Current blockers

| Blocker | Effect |
|---|---|
| Missing `workflow` scope | Cannot push the GitHub Actions workflow |
| Unknown `KAGGLE` secret format | Workflow may fail at credential setup |
| No `ODDS_API_KEY` | No current tennis fixtures |
| No `TAVILY_API_KEY` | No evidence/citations at launch |

## Acceptance criteria

- Workflow runs successfully from GitHub Actions.
- Private Kaggle dataset exists.
- Private Kaggle kernel completes.
- Artifacts include:
  - `tennis_baseline.joblib`
  - `tennis_baseline_metrics.json`
  - `tennis_calibration.csv`
  - `tennis_test_predictions_sample.csv`
- FastAPI serves:
  - `/healthz`
  - `/api/v1/models`
  - `/api/v1/predictions`
  - `/api/v1/calibration`
- Frontend loads at `/sportsprd/`.
- Age gate appears on first visit.
- Jurisdiction notice is present.
- Statistical-estimates disclaimer is present.
- No public odds, edge, fair odds, EV, or value language.
- No auth, email/SMS, or Bet Builder in ClodHost.
- No secrets in logs, repo, or frontend.
