# Unbiased Daily News Feed

A two-service FastAPI app that aggregates free RSS news sources, creates a concise daily recap, computes transparent source-based bias scores, and serves a newspaper-style responsive UI.

## Architecture

- `backend`:
  - Fetches RSS feeds (BBC, Reuters, AP, NPR, WSJ)
  - Normalizes and deduplicates stories
  - Builds daily recap and category sections
  - Computes bias score (`-1` to `+1`) from source baselines
  - Caches results in-memory and persists latest payload to Firestore (best effort)
- `frontend`:
  - Server-rendered FastAPI + Jinja UI
  - Calls backend `/api/v1/news`
  - Exposes pass-through health/test endpoints

## Endpoints

- Backend:
  - `/health`
  - `/api/v1/test`
  - `/api/v1/news`
- Frontend:
  - `/`
  - `/health`
  - `/api/v1/test`

## Local Run

### Docker Compose

```powershell
docker compose up --build
```

- Frontend: `http://localhost:8080`
- Backend: `http://localhost:8000`

## GCP Deployment (Cloud Run + Cloud Build)

### Files

- `cloudbuild.yaml` deploys backend first, then frontend with backend URL injected.
- `scripts/bootstrap_gcp.ps1` enables APIs, IAM bindings, Artifact Registry, Firestore.
- `scripts/create_trigger.ps1` creates GitHub push trigger for `main`.
- `scripts/deploy_once.ps1` runs immediate deployment.

### Bootstrap

```powershell
.\scripts\bootstrap_gcp.ps1 -ProjectId "<project-id>" -Region "us-central1" -ArtifactRepo "app-images"
```

### Trigger

```powershell
.\scripts\create_trigger.ps1 -ProjectId "<project-id>" -GithubOwner "<owner>" -RepoName "<repo>" -TriggerName "<slug>-main-deploy" -BackendService "<slug>-backend" -FrontendService "<slug>-frontend"
```

### Deploy now

```powershell
.\scripts\deploy_once.ps1 -ProjectId "<project-id>" -Region "us-central1" -ArtifactRepo "app-images" -BackendService "<slug>-backend" -FrontendService "<slug>-frontend" -FirestoreCollection "items"
```

## Bias Methodology (MVP)

- Each source has a static baseline bias score.
- Story score is the average of contributing sources.
- UI displays score and explanation string.
- This is transparency-oriented, not a claim of objective truth.

## AI Runbook

1. Verify tooling/auth: `git`, `gh`, `gcloud`, `docker`.
2. Ensure `cloudbuild.yaml` substitutions match service names.
3. Push to `main` for CI/CD trigger deployments.
4. Validate:
   - Backend `/health`
   - Backend `/api/v1/test`
   - Frontend `/health`
   - Frontend `/api/v1/test`
5. If frontend cannot fetch news, check backend Cloud Run URL env var.

## Notes

- Uses free RSS feeds only.
- No login/auth required.
- Firestore usage is optional fallback persistence for latest payload.
