param(
  [Parameter(Mandatory = $true)][string]$ProjectId,
  [Parameter(Mandatory = $true)][string]$GithubOwner,
  [Parameter(Mandatory = $true)][string]$RepoName,
  [Parameter(Mandatory = $true)][string]$TriggerName,
  [string]$Region = "us-central1",
  [string]$BackendService,
  [string]$FrontendService,
  [string]$ArtifactRepo = "app-images",
  [string]$FirestoreCollection = "items"
)

$ErrorActionPreference = "Stop"

& gcloud config set project $ProjectId | Out-Null

$triggerId = & gcloud builds triggers list --filter="name=$TriggerName" --format="value(id)"
if ($triggerId) {
  Write-Host "Deleting existing trigger: $TriggerName"
  & gcloud builds triggers delete $triggerId --quiet
}

Write-Host "Creating Cloud Build GitHub trigger: $TriggerName"
& gcloud builds triggers create github `
  --name=$TriggerName `
  --repo-name=$RepoName `
  --repo-owner=$GithubOwner `
  --branch-pattern="^main$" `
  --build-config="cloudbuild.yaml" `
  --substitutions="_REGION=$Region,_AR_REPO=$ArtifactRepo,_BACKEND_SERVICE=$BackendService,_FRONTEND_SERVICE=$FrontendService,_FIRESTORE_COLLECTION=$FirestoreCollection"
