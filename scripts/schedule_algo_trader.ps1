# Local Windows Task Scheduler Purger & Cloud Execution Enforcer
# Algo trading recalculation and order execution run strictly in Google Cloud Run & GCP Cloud Scheduler.

Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " PURGING LOCAL WINDOWS TASK SCHEDULER ALGO TRADER TASKS" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan

$Tasks = Get-ScheduledTask -TaskName "*AlgoTrader*" -ErrorAction SilentlyContinue
if ($Tasks) {
    foreach ($t in $Tasks) {
        Unregister-ScheduledTask -TaskName $t.TaskName -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
        Write-Host "  [PURGED] Local task: $($t.TaskName)" -ForegroundColor Yellow
    }
} else {
    Write-Host "  [CLEAN] No local AlgoTrader tasks found in Windows Task Scheduler." -ForegroundColor Green
}

Write-Host ""
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " CLOUD-ONLY EXECUTION ACTIVE (GCP Cloud Run & Cloud Scheduler)" -ForegroundColor Cyan
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host " Recalculation (09:16 AM) and Entry/Exit tasks run exclusively on Cloud Run."
Write-Host " To update GCP Cloud Scheduler tasks, use deploy_cloud_scheduler.ps1"
