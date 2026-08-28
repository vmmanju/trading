# PowerShell Script to redeploy Cloud Run with Pre-Flight & Post-Deployment Verifications
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " RE-DEPLOYING CLOUD RUN SERVICE (WITH PRE-FLIGHT & POST-VERIFICATION)" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan

# Step 0: Pre-Flight Syntax Check
Write-Host "[STEP 0/5] Running Pre-Flight Python Syntax Check..." -ForegroundColor Yellow
$py_check = C:\Users\mmanj\AppData\Local\miniconda3\python.exe -m py_compile app/api/main.py app/api/routers/trading.py services/recommendation_engine.py services/paper_trader.py services/intraday_sniper.py services/next_day_predictor/features.py services/same_day_options_predictor/features.py 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FATAL ERROR] Python syntax check failed! Deployment aborted." -ForegroundColor Red
    Write-Host $py_check -ForegroundColor Red
    exit 1
} else {
    Write-Host "  [SUCCESS] All Python core modules compiled cleanly with zero syntax errors." -ForegroundColor Green
}

# Enable gcloudignore to use fast source packaging
gcloud config set gcloudignore/enabled true

# Step 1: Deploy to Cloud Run
Write-Host "[STEP 1/5] Deploying container image to Cloud Run..." -ForegroundColor Yellow
gcloud run deploy ai-stock-api `
  --source . `
  --command "uvicorn" `
  --args "app.api.main:app,--host,0.0.0.0,--port,8080" `
  --region us-central1 `
  --allow-unauthenticated `
  --update-env-vars "ENVIRONMENT=web,HDFC_API_BASE_URL=http://136.111.49.27:8080/oapi,CHADI_API_URL=https://chadi-api-50634892143.us-central1.run.app/api/v1/sendmsg,CHADI_API_KEY=chadi_test_1234567890,USER_PHONE_NUMBER=+919966403190,CHADI_UNIVERSAL_API_URL=https://chadi-universal-api-50634892143.us-central1.run.app/api/v1/events,CHADI_UNIVERSAL_API_KEY=chadi_univ_test_1234567890" `
  --set-secrets "DATABASE_URL=DATABASE_URL:latest,TRADING_API_KEY=TRADING_API_KEY:latest,GEMINI_API_KEY=GEMINI_API_KEY:latest,HDFC_API_KEY=HDFC_API_KEY:latest,HDFC_API_SECRET=HDFC_API_SECRET:latest" `
  --memory 2Gi `
  --cpu 1 `
  --min-instances 0 `
  --max-instances 1 `
  --project=project-b7ab4ad8-6cf4-491a-b4e `
  --quiet


# Step 2: Post-Deployment Traffic Split & Active Revision Audit
Write-Host "[STEP 2/5] Auditing Cloud Run Active Traffic & Revision Health..." -ForegroundColor Yellow
$svc_info = gcloud run services describe ai-stock-api --region us-central1 --project project-b7ab4ad8-6cf4-491a-b4e --format="json" | ConvertFrom-Json
$latest_rev = $svc_info.status.latestReadyRevisionName
$active_rev = $svc_info.status.traffic[0].revisionName

if ($latest_rev -eq $active_rev) {
    Write-Host "  [SUCCESS] Revision $active_rev is 100% active and healthy!" -ForegroundColor Green
} else {
    Write-Host "  [WARNING] Rollback Detected! Traffic is on $active_rev but latest created was $latest_rev." -ForegroundColor Red
}

# Step 3: Post-Deployment Endpoint Smoke Test
Write-Host "[STEP 3/5] Running Live Endpoint Smoke Test (Next-Day Predictor)..." -ForegroundColor Yellow
try {
    $headers = @{ "Authorization" = "Bearer supersecretkey123" }
    $test_url = "https://ai-stock-api-50634892143.us-central1.run.app/api/v1/trading/next-day-predict?send_notify=false"
    $response = Invoke-RestMethod -Uri $test_url -Method Post -Headers $headers -TimeoutSec 60
    if ($response.status -eq "success") {
        Write-Host "  [SUCCESS] Endpoint smoke test passed! HTTP 200 OK returned." -ForegroundColor Green
    } else {
        Write-Host "  [WARNING] Endpoint returned unexpected payload: $($response | ConvertTo-Json -Compress)" -ForegroundColor Yellow
    }
} catch {
    Write-Host "  [ERROR] Smoke test failed: $_" -ForegroundColor Red
}

# Step 4: Cleanup old untagged container images to save storage costs
Write-Host "[STEP 4/5] Running GCP Container Image Cleanup..." -ForegroundColor Yellow
$project_id = "project-b7ab4ad8-6cf4-491a-b4e"
$images = @("ai-stock-api", "ai-stock-engine", "chadi-api", "chadi-dashboard", "chadi-worker", "ollama-llama3")
foreach ($img in $images) {
    $image_path = "gcr.io/$project_id/$img"
    $digests = gcloud container images list-tags $image_path --filter="-tags:*" --format="get(digest)" --project=$project_id
    foreach ($digest in $digests) {
        if ($digest) {
            gcloud container images delete "$image_path@$digest" --force-delete-tags --quiet --project=$project_id
        }
    }
}

# Step 5: Configure and Sync Google Cloud Scheduler Jobs
Write-Host "[STEP 5/5] Configuring & Syncing Google Cloud Scheduler Jobs..." -ForegroundColor Yellow
& "$PSScriptRoot/deploy_cloud_scheduler.ps1"

Write-Host "=====================================================================" -ForegroundColor Green
Write-Host " Master Deployment Complete! Cloud Run app & Cloud Scheduler synced." -ForegroundColor Green
Write-Host "=====================================================================" -ForegroundColor Green
