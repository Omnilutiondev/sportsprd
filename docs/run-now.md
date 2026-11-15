# sportsprd — Run Now

Date: 2026-11-15

## Your one action

Run this in the chat:

```text
! gh auth refresh -h github.com -s workflow
```

Then open:

```text
https://github.com/login/device
```

Enter the one-time code shown by the command.

The code expires quickly. If it expires, run the command again.

## Why this is needed

The current GitHub token has:

```text
gist, read:org, repo
```

It does not have `workflow`.

GitHub blocks pushes that create or update:

```text
.github/workflows/kaggle-tennis.yml
```

without the `workflow` scope.

## What I will do immediately after you authorize

1. Verify the `workflow` scope.
2. Push the Kaggle training workflow.
3. Trigger the workflow manually.
4. Verify the private Kaggle dataset `sportsprd-tennis-core`.
5. Verify the private Kaggle kernel `sportsprd-tennis-baseline`.
6. Download the model, metrics, calibration, and sample predictions.
7. Build the FastAPI serving layer.
8. Build the `/sportsprd/` frontend.
9. Add the age gate, jurisdiction notice, and statistical-estimates disclaimer.
10. Publish prediction and report pages.
11. Verify public URLs.
12. Commit and push each change.

## Current state

| Item | Status |
|---|---|
| GitHub auth | Connected as `Omnilutiondev` |
| Repo | `Omnilutiondev/sportsprd` |
| Visibility | Private |
| Local branch | `main` |
| Workflow file | Built locally |
| Workflow push | Blocked by missing `workflow` scope |
| Kaggle secret | Present as `KAGGLE` |
| Kaggle CLI | Installed |
| Kaggle dataset | Not created yet |
| Kaggle training | Not run yet |
| FastAPI app | Not built yet |
| Frontend | Not built yet |
| Tennis baseline | Built and published |
| Bet Builder | Out of ClodHost scope |
| Public odds/edge | Removed |
| Auth | Not in launch build |
| Email/SMS | Not in launch build |

## Kaggle secret format

The workflow uses `secrets.KAGGLE`.

Accepted formats:

```json
{"username":"your-kaggle-username","key":"your-kaggle-key"}
```

or:

```text
your-kaggle-username
your-kaggle-key
```

or:

```text
your-kaggle-username:your-kaggle-key
```

If the secret is only the API key, update it to one of the formats above.

Do not paste the secret into chat.

## Workflow

File:

```text
.github/workflows/kaggle-tennis.yml
```

Triggers:

- manual `workflow_dispatch`
- weekly schedule, Monday 04:17 UTC

Behavior:

1. Install Python 3.12 and Kaggle CLI.
2. Write `~/.kaggle/kaggle.json` from `secrets.KAGGLE`.
3. Download the licensed Sackmann tennis subset.
4. Create or update private Kaggle dataset `sportsprd-tennis-core`.
5. Create private Kaggle kernel `sportsprd-tennis-baseline`.
6. Run CPU-only training.
7. Download outputs.
8. Upload outputs as a GitHub Actions artifact.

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
- 12-hour session limit; run is minutes
- 20 GB working disk; data is ~35 MB
- Private dataset limit: 200 GB; data is ~35 MB
- Internet disabled; pandas/sklearn/joblib are preinstalled
- No background execution
- One account
- No paid accelerators

## After authorization

Tell me the auth flow is complete. I will verify:

```text
gh auth status
```

and then push the workflow.

## Published files

- Current build plan: https://omnilutioncorp.clodhost.com/sportsprd/downloads/current-build-plan.md
- Bet Builder PRD: https://omnilutioncorp.clodhost.com/sportsprd/downloads/bet-builder-prd.md
- Reports: https://omnilutioncorp.clodhost.com/sportsprd/reports/
