$venv = "python"
$project_dir = "g:\My Drive\CursorPractice\portfolio_analyzer"
$nse_script = "$project_dir\scripts\update_db_all_nse.py"
$nasdaq_script = "$project_dir\scripts\update_db_nasdaq.py"
$history_script = "$project_dir\scripts\build_history_databases.py"

Write-Host "=== Scheduled Task: Portfolio Analyzer Update ==="
Set-Location $project_dir

Write-Host "[1/4] Updating Local History Databases (data/history/)..."
& $venv $history_script

Write-Host "`n[2/4] Updating Local NSE & NASDAQ Stocks..."
& $venv $nse_script
& $venv $nasdaq_script

Write-Host "`n[3/4] Updating Production Stocks (Neon PostgreSQL)..."
$env:DATABASE_URL="postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
& $venv $nse_script
& $venv $nasdaq_script --web

Write-Host "`n[4/4] Verifying Deployment..."
& $venv -m pytest tests/test_deployment_verification.py

Write-Host "`n✅ Scheduled Update and Verification Complete."

