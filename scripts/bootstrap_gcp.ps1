param(
  [Parameter(Mandatory = $true)][string]$ProjectId,
  [string]$Region = "us-central1",
  [string]$ArtifactRepo = "app-images",
  [string]$FirestoreLocation = "nam5"
)

$ErrorActionPreference = "Stop"

Write-Host "Setting active project to $ProjectId"
& gcloud config set project $ProjectId | Out-Null

Write-Host "Enabling required APIs"
& gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com iam.googleapis.com secretmanager.googleapis.com cloudresourcemanager.googleapis.com

Write-Host "Ensuring Artifact Registry exists: $ArtifactRepo"
$repo = & gcloud artifacts repositories list --location=$Region --format="value(name)" | Select-String -Pattern "/$ArtifactRepo$" -SimpleMatch
if (-not $repo) {
  & gcloud artifacts repositories create $ArtifactRepo --repository-format=docker --location=$Region --description="Docker images"
}

Write-Host "Ensuring Firestore database exists"
$firestoreDb = & gcloud firestore databases list --format="value(name)"
if (-not $firestoreDb) {
  & gcloud firestore databases create --location=$FirestoreLocation --type=firestore-native
}

$projectNumber = & gcloud projects describe $ProjectId --format="value(projectNumber)"
$cloudBuildSa = "$projectNumber@cloudbuild.gserviceaccount.com"

Write-Host "Granting Cloud Build roles"
& gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$cloudBuildSa" --role="roles/run.admin" | Out-Null
& gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$cloudBuildSa" --role="roles/iam.serviceAccountUser" | Out-Null
& gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$cloudBuildSa" --role="roles/artifactregistry.writer" | Out-Null
& gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$cloudBuildSa" --role="roles/datastore.user" | Out-Null

Write-Host "Bootstrap complete."
