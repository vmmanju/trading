# Script to configure the >90% Win Rate options trading schedule on Google Cloud Scheduler
$ErrorActionPreference = "SilentlyContinue"
$ProjectID = "project-b7ab4ad8-6cf4-491a-b4e"
$Region = "us-central1"
$BaseURL = "https://ai-stock-api-50634892143.us-central1.run.app"
$ApiKey = "supersecretkey123"
$Timezone = "Asia/Kolkata"

Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " CONFIGURING GCP CLOUD SCHEDULER FOR >90% WIN RATE ALGO TRADING" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host "Project ID: $ProjectID"
Write-Host "Base URL:   $BaseURL"
Write-Host ""

# Helper to register an HTTP Cloud Scheduler Job
function Register-CloudJob {
    param(
        [string]$JobName,
        [string]$Schedule,
        [string]$Path,
        [string]$Method = "POST"
    )
    
    $FullURL = "$BaseURL$Path"
    Write-Host "Setting up job '$JobName' ($Schedule IST) -> $Method $Path..." -ForegroundColor Yellow
    
    # Delete the job if it exists to allow clean overwrite
    gcloud scheduler jobs delete $JobName --location=$Region --project=$ProjectID --quiet 2>$null
    
    # Create the HTTP job
    gcloud scheduler jobs create http $JobName `
        --schedule="$Schedule" `
        --uri="$FullURL" `
        --time-zone="$Timezone" `
        --headers="Authorization=Bearer $ApiKey,User-Agent=Google-Cloud-Scheduler" `
        --http-method="$Method" `
        --location="$Region" `
        --project="$ProjectID"
        
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  [SUCCESS] Job '$JobName' created successfully." -ForegroundColor Green
    } else {
        Write-Error "  [FAILED] Failed to create job '$JobName'."
    }
    Write-Host ""
}

# Dynamically purge all obsolete trade execution tasks and legacy jobs from GCP
Write-Host "Purging all automated trade execution tasks and legacy jobs from GCP..." -ForegroundColor DarkYellow
$CanonicalJobs = @(
    "chadi_scale_up_trigger", "chadi_scale_down_trigger",
    "AlgoTrader_Scrape_GIFT",
    "AlgoTrader_Recalculate_916",
    "Recommendation_0915",
    "Recommendation_0930",
    "Recommendation_1245",
    "AlgoTrader_NextDayPredict",
    "PaperTrade_Entry_916",
    "PaperTrade_Reassess_930",
    "PaperTrade_Reassess_1000",
    "PaperTrade_Reassess_1030",
    "PaperTrade_Reassess_1100",
    "PaperTrade_Reassess_1130",
    "PaperTrade_Reassess_1200",
    "PaperTrade_Reassess_1230",
    "PaperTrade_Reassess_1330",
    "PaperTrade_EOD_1430",
    "AlgoTrader_3PM_Sniper"
)
$CurrentJobsJson = gcloud scheduler jobs list --location=$Region --project=$ProjectID --format="json" 2>$null | ConvertFrom-Json
foreach ($Job in $CurrentJobsJson) {
    $JobShortName = $Job.name.Split("/")[-1]
    if ($JobShortName -notin $CanonicalJobs) {
        Write-Host "  Purging obsolete/trade execution job '$JobShortName'..." -ForegroundColor DarkYellow
        gcloud scheduler jobs delete $JobShortName --location=$Region --project=$ProjectID --quiet 2>$null
    }
}
Write-Host "Obsolete job purge complete." -ForegroundColor Green
Write-Host ""

# 0. GIFT Nifty Scrape (09:10 AM IST)
Register-CloudJob -JobName "AlgoTrader_Scrape_GIFT" -Schedule "10 9 * * 1-5" -Path "/api/v1/trading/scrape_gift_nifty"

# 1. Daily Recalculation (09:16 AM IST)
Register-CloudJob -JobName "AlgoTrader_Recalculate_916" -Schedule "16 9 * * 1-5" -Path "/api/v1/trading/recalculate"

# 2. Recommendation Engine Checkpoint 1 - Opening Context & Regime Setup (09:16 AM IST)
Register-CloudJob -JobName "Recommendation_0915" -Schedule "16 9 * * 1-5" -Path "/api/v1/trading/recommendation?time_window=0915"

# 3. Recommendation Engine Checkpoint 2 - Morning Reversal & Chop Fade (09:30 AM IST)
Register-CloudJob -JobName "Recommendation_0930" -Schedule "30 9 * * 1-5" -Path "/api/v1/trading/recommendation?time_window=0930"

# 4. Recommendation Engine Checkpoint 3 - Midcap Afternoon Squeeze (12:45 PM IST)
Register-CloudJob -JobName "Recommendation_1245" -Schedule "45 12 * * 1-5" -Path "/api/v1/trading/recommendation?time_window=1245"

# 5. 3 PM Momentum Sniper Advisory (14:59 PM IST)
Register-CloudJob -JobName "AlgoTrader_3PM_Sniper" -Schedule "59 14 * * 1-5" -Path "/api/v1/trading/intraday/sniper_3pm?send_notify=true"

# 6. Next-Day Option Predictor (03:31 PM IST)
Register-CloudJob -JobName "AlgoTrader_NextDayPredict" -Schedule "31 15 * * 1-5" -Path "/api/v1/trading/next-day-predict"

# 7. Real-Time BSM Paper Trading - Morning Entry (09:16 AM IST)
Register-CloudJob -JobName "PaperTrade_Entry_916" -Schedule "16 9 * * 1-5" -Path "/api/v1/trading/paper_trade/entry"

# 8. Real-Time BSM Paper Trading - Intraday Reassessments (09:30 to 13:30 IST)
Register-CloudJob -JobName "PaperTrade_Reassess_930"  -Schedule "30 9 * * 1-5"  -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1000" -Schedule "0 10 * * 1-5"  -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1030" -Schedule "30 10 * * 1-5" -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1100" -Schedule "0 11 * * 1-5"  -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1130" -Schedule "30 11 * * 1-5" -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1200" -Schedule "0 12 * * 1-5"  -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1230" -Schedule "30 12 * * 1-5" -Path "/api/v1/trading/paper_trade/reassess"
Register-CloudJob -JobName "PaperTrade_Reassess_1330" -Schedule "30 13 * * 1-5" -Path "/api/v1/trading/paper_trade/reassess"

# 9. Real-Time BSM Paper Trading - 14:30 PM EOD Closure
Register-CloudJob -JobName "PaperTrade_EOD_1430" -Schedule "30 14 * * 1-5" -Path "/api/v1/trading/paper_trade/close_eod"

Write-Host "=====================================================================" -ForegroundColor Green
Write-Host " Cloud Scheduler configuration complete! Recommendation & Utility jobs registered." -ForegroundColor Green
Write-Host "=====================================================================" -ForegroundColor Green
