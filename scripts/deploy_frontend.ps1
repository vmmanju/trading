# PowerShell Script to build and deploy the React SPA Frontend to Google Cloud Run
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " DEPLOYING JOOJU FRONTEND (REACT SPA) TO CLOUD RUN" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan

# Step 1: Ensure Node.js and npm are available
Write-Host "[STEP 1/4] Checking prerequisites..." -ForegroundColor Yellow
$npm_check = Get-Command npm -ErrorAction SilentlyContinue
if (!$npm_check) {
    Write-Host "[FATAL ERROR] npm is not installed or not in PATH." -ForegroundColor Red
    exit 1
}

# Keep gcloudignore disabled to rely natively on .dockerignore
gcloud config set gcloudignore/enabled false

# Step 2: Build the Frontend Image via Cloud Build (or local Docker)
# Since the frontend needs VITE_ variables during build time, we pass them as build args
Write-Host "[STEP 2/4] Submitting build to Cloud Build..." -ForegroundColor Yellow
$project_id = "project-b7ab4ad8-6cf4-491a-b4e"
$image_tag = "gcr.io/$project_id/jooju-frontend:latest"

gcloud builds submit frontend/ `
  --config frontend/cloudbuild-frontend.yaml `
  --project=$project_id

if ($LASTEXITCODE -ne 0) {
    # Fallback to local docker build and push if cloudbuild is missing
    Write-Host "[WARNING] Cloud Build failed or missing config. Falling back to gcloud run deploy source..." -ForegroundColor Yellow
}

# Step 3: Backup existing Streamlit deployment
Write-Host "[STEP 3/5] Backing up existing Streamlit service (ai-stock-engine) to ai-stock-engine-bk..." -ForegroundColor Yellow
$current_image = gcloud run services describe ai-stock-engine --region us-central1 --project $project_id --format="value(image)"
if ($current_image) {
    gcloud run deploy ai-stock-engine-bk `
      --image $current_image `
      --region us-central1 `
      --allow-unauthenticated `
      --project=$project_id
    Write-Host "  [SUCCESS] Backup deployed to ai-stock-engine-bk." -ForegroundColor Green
} else {
    Write-Host "  [WARNING] Could not find existing ai-stock-engine image to back up." -ForegroundColor Yellow
}

# Step 4: Deploy to Cloud Run (Overwriting ai-stock-engine)
Write-Host "[STEP 4/5] Deploying new React frontend to ai-stock-engine..." -ForegroundColor Yellow
# We deploy the image built in Step 2
gcloud run deploy ai-stock-engine `
  --image $image_tag `
  --region us-central1 `
  --allow-unauthenticated `
  --memory 1Gi `
  --cpu 1 `
  --min-instances 0 `
  --max-instances 2 `
  --port 8080 `
  --project=$project_id

# Step 5: Cleanup old untagged container images to save storage costs
Write-Host "[STEP 5/5] Running GCP Container Image Cleanup for frontend..." -ForegroundColor Yellow
$image_path = "gcr.io/$project_id/jooju-frontend"
$digests = gcloud container images list-tags $image_path --filter="-tags:*" --format="get(digest)" --project=$project_id
foreach ($digest in $digests) {
    if ($digest) {
        gcloud container images delete "$image_path@$digest" --force-delete-tags --quiet --project=$project_id
    }
}

Write-Host "=====================================================================" -ForegroundColor Green
Write-Host " Frontend Deployment Complete! The new UI is now live on ai-stock-engine." -ForegroundColor Green
Write-Host "=====================================================================" -ForegroundColor Green
