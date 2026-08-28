# Customization Rules

## GCP Cloud Run Deployment

Whenever you redeploy any application or API service to Google Cloud Run, you MUST strictly follow the instructions in the `GCP Cloud Run Deployment` skill (`.agents/skills/gcp_deployment/SKILL.md`). In particular, always verify:
1. That `gcloudignore/enabled` is handled correctly relative to your workspace files to prevent uploading massive directories (like `.venv` or `.git`).
2. That a cleanup of untagged images is performed across all container repositories to avoid accumulating unused images and incurring extra storage charges.
3. **Chat Responsiveness & Google Drive I/O**: Never run heavy full-directory mirrors (`robocopy /MIR`) across replica Google Drive folders after minor edits. Batch edits and sync only upon final milestone completion.
4. **Pre-Deployment Local Batching**: Always run pre-flight local compilation (`python -m py_compile` and `npm run build`) before initiating remote container packaging. Avoid redundant micro-deployments.
5. **Digest Pinning & Tag Race Prevention**: Never trigger Cloud Run service deployment concurrently with Cloud Build. Always wait for build completion, verify the latest image digest in GCR, and execute untagged image cleanup strictly AFTER the new revision is serving 100% traffic.



## Performance Optimization & Zombie Process Prevention

Whenever modifying database pipelines or running update commands, strictly enforce:
1. **Mandatory Vectorization**: Never iterate 10,000+ pandas rows with `.iloc` or dict loops. Use vectorized NumPy column arrays.
2. **SQLite Batching**: Use native `sqlite3.executemany` with 50,000-row chunked commits.
3. **Zombie Task Audit**: Always run `manage_task(Action='list')` and terminate stale background tasks before executing SQLite writes to prevent database lock contention (`sqlite3.OperationalError: database is locked`).
4. **Data Provider**: Default `DATA_PROVIDER="YFINANCE"` with direct Yahoo v8 Chart API.

## Stock Database & Pipeline Updates

Whenever executing stock database updates, price refreshes, or portfolio re-scoring, you MUST strictly follow the instructions in the `Stock Database & Pipeline Update Engine` skill (`.agents/skills/stock_data_update/SKILL.md`). In particular, always ensure:
1. That updates are executed across **both** local SQLite (`core_stocks.db`) and production Cloud Neon PostgreSQL (`NEON_URL` powering `jooju.in`).
2. That all 4 pipeline layers (`prices`, `factors`, `scores`, `portfolio_allocations`) are updated and verified to match the latest trading date.


## Python Environment & Import Resolution Standards (Windows / Miniconda)

To permanently prevent `Python Executable Not Found` and `ModuleNotFoundError` errors across all scripts, tools, and background tasks on this Windows environment:

1. **Interpreter Path Pinning**: Never invoke bare `python` in commands or PowerShell scripts. Always use the explicit Miniconda Python executable:
   `C:\Users\mmanj\AppData\Local\miniconda3\python.exe`
2. **Project Root Module Execution (`-m`)**: Always run scripts from the project root using the module flag `-m`:
   `C:\Users\mmanj\AppData\Local\miniconda3\python.exe -m path.to.module`
   For tests:
   `C:\Users\mmanj\AppData\Local\miniconda3\python.exe -m pytest tests/test_name.py`
3. **Mandatory `sys.path` Bootstrap Header**: Every standalone script, entry point, test, and scratch file MUST include the root bootstrapping header before importing internal packages (`app`, `services`, `scripts`):
   ```python
   import os
   import sys
   _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   if _project_root not in sys.path:
       sys.path.insert(0, _project_root)
   ```
4. **Deploy Script Interpreter Pinning**: Ensure all deployment automation scripts (`deploy_master.ps1`, etc.) invoke the absolute Miniconda path for pre-flight compilation checks and local tests.

