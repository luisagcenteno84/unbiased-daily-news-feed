param(
  [Parameter(Mandatory = $true)][string]$ProjectId,
  [string]$Region = "us-central1",
  [string]$ArtifactRepo = "app-images",
  [Parameter(Mandatory = $true)][string]$BackendService,
  [Parameter(Mandatory = $true)][string]$FrontendService,
  [string]$FirestoreCollection = "items"
)

$ErrorActionPreference = "Stop"

& gcloud config set project $ProjectId | Out-Null

& gcloud builds submit --config cloudbuild.yaml --substitutions="_REGION=$Region,_AR_REPO=$ArtifactRepo,_BACKEND_SERVICE=$BackendService,_FRONTEND_SERVICE=$FrontendService,_FIRESTORE_COLLECTION=$FirestoreCollection"
