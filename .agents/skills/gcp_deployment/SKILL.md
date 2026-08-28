---
name: GCP Cloud Run Deployment
description: Comprehensive steps and commands to deploy a containerized Python/Streamlit application to Google Cloud Run, configure PostgreSQL connections (Neon), map a custom domain, and manage Streamlit secrets securely via GCP Secret Manager.
---

# Deploying to Google Cloud Run

This skill encapsulates the exact workflow required to deploy applications securely to Google Cloud Run based on our experiences deploying the AI Stock Engine.

## Prerequisites
- A `Dockerfile` defining the container image.
- A `requirements.txt` containing all dependencies. Be extremely careful that Streamlit version is high enough (>=1.42.0) if using `st.login()` OIDC features.
- A `.dockerignore` file excluding local environments, cache, and sensitive files like `.env` or `secrets.toml`.

## Deployment Workflow

### 1. Initial Cloud Run Deployment
To package the app and deploy it to Google Cloud Run:
gcloud run deploy [SERVICE-NAME] \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=web,DATABASE_URL=postgresql://[DB_USER]:[DB_PASSWORD]@[DB_HOST_URL]?sslmode=require" \
  --memory 8Gi \
  --cpu 2 \
  --min-instances 0 \
  --max-instances 1 \
  --port 8080 \
  --timeout 3600 \
  --project=[GCP_PROJECT_ID]
```

#### Important Flags from Experience:
- **`--memory 8Gi` & `--max-instances 1`**: If your app does heavy data science (like matrix multiplication), 1Gi will OOM. However, GCP strictly enforces Region-level Project quotas (e.g., `us-central1` allows max 40 GiB total). During a deployment rollout, Cloud Run spins up the *new* revision simultaneously with the *old* revision. Deploying 16GiB with `--max-instances 2` requests 64 GiB during the update and will hard-fail with `Quota violated: MemAllocPerProjectRegion`. Therefore, setting 8Gi with max-instances 1 allows the rollout to safely peak at 16GiB bounds.
*Note: We deploy to `us-central1` because custom domain mapping is fully supported there, unlike `asia-south1` which requires a load balancer.*

### 2. Custom Domain Mapping
Once deployed, to map a custom domain (e.g., `jooju.in` or `www.jooju.in`) natively to Cloud Run:
1. Go to the Cloud Run console -> **Manage Custom Domains**.
2. Click **Add Mapping** and map your service to your verified domain.
3. Add the provided DNS records (usually `A` and `AAAA` for the root, and `CNAME ghs.googlehosted.com.` for `www`) at your domain registrar.
4. Wait 30-60 mins for SSL certificates to provision.

### 3. Secure Secret Management (GCP Secret Manager)
If your app utilizes `st.secrets` (via `secrets.toml`), do NOT bake them into the Docker image. Cloud Run requires explicitly mounting the secrets.

1. Enable Secret Manager API:
```bash
gcloud services enable secretmanager.googleapis.com --project=[GCP_PROJECT_ID]
```

2. Create a new secret from a local file:
```bash
gcloud secrets create streamlit-secrets --data-file=.streamlit/secrets.toml --project=[GCP_PROJECT_ID]
```

3. If you ever update the file locally, push a new version:
```bash
gcloud secrets versions add streamlit-secrets --data-file=.streamlit/secrets.toml --project=[GCP_PROJECT_ID]
```

4. **Critical**: Redeploy Cloud Run while natively mounting the secret as a volume to the path Streamlit expects:
gcloud run deploy [SERVICE-NAME] \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=web,DATABASE_URL=postgresql://[DB_USER]:[DB_PASSWORD]@[DB_HOST_URL]?sslmode=require" \
  --set-secrets="/app/.streamlit/secrets.toml=streamlit-secrets:latest" \
  --memory 8Gi \
  --cpu 2 \
  --min-instances 0 \
  --max-instances 1 \
  --port 8080 \
  --timeout 3600 \
  --project=[GCP_PROJECT_ID]
```

### 4. Source Upload Crash (UnicodeDecodeError)
The `gcloud` CLI (especially on Windows) sometimes crashes aggressively during source upload with a Python `UnicodeDecodeError: invalid start byte 0xff` when trying to parse random binary files (like `.docx`, `.xlsx`, `.pyc`).

To bypass this safely:
1. Do not use complex wildcard overrides like `!**/*.py` in `.gcloudignore`.
2. Disable gcloudignore entirely so it falls back to standard Docker behavior:
```bash
gcloud config set gcloudignore/enabled false
```
3. Instead, rely natively on `.dockerignore` to filter out builds and unnecessary cached states (`__pycache__`, `.pytest_cache`, `.git/`, `.agents/`).

### 5. Multiprocessing & PostgreSQL Disconnections on Cloud Run
When using Python `concurrent.futures.ProcessPoolExecutor` on Google Cloud Run (Linux):
- Linux uses `fork` to spool child processes.
- Inherited SQLAlchemy objects (specifically `engine` connection pools mapping to db sockets like Neon PostgreSQL) are physically duplicated. 
- If multiple child processes send data through the same duplicated network socket simultaneously, the database router gets overwhelmed and forcibly aborts: `server closed the connection unexpectedly / psycopg2.OperationalError`.

**Fix:**
Always purge inherited pools in the spawned worker process before making DB calls:
```python
def parallel_worker_task(args...):
    from app.database import engine
    engine.dispose(close=False) # Safely drop inherited socket, forcing new connection
    # ... handle DB query ...
```

### 6. Updating OAuth Credentials for Google Login
If the deployment uses Google OIDC (`st.login`), ensure your OAuth 2.0 Client ID has the exact domains allowed.
If moving to a custom domain:
- The backend `secrets.toml` `redirect_uri` MUST be exactly `https://[YOUR-DOMAIN]/oauth2callback` (e.g., `https://www.jooju.in/oauth2callback`).
- The **Authorized Redirect URIs** in Google Cloud Console MUST include that exact URI.
- The **Authorized JavaScript origins** in Google Cloud MUST include the root domain schemas (`https://jooju.in` and `https://www.jooju.in`).

### 8. Managing Container Image Storage & Costs
As you deploy new versions of your applications, old and untagged container images accumulate in the Container Registry (`gcr.io`) and Artifact Registry. Over time, these can grow to dozens of gigabytes and incur significant storage fees.

To prevent this:
1. **Manual Cleanup of Untagged Images (`gcr.io`)**:
   Run the following commands to list and delete all untagged images:
   ```bash
   # List and delete untagged images
   for digest in $(gcloud container images list-tags gcr.io/[PROJECT_ID]/[IMAGE_NAME] --filter="-tags:*" --format="get(digest)"); do
       gcloud container images delete "gcr.io/[PROJECT_ID]/[IMAGE_NAME]@$digest" --force-delete-tags --quiet
   done
   ```

2. **Automated Artifact Registry Cleanup Policies**:
   For standard Artifact Registry repositories, you can define a native cleanup policy (e.g., `cleanup-policy.json`) to automatically delete images older than a certain duration or keep only a specific number of versions:
   ```json
   [
     {
       "name": "delete-old-images",
       "action": {
         "type": "Delete"
       },
       "condition": {
         "olderThan": "2592000s"  // 30 days
       }
     }
   ]
   ```
   Apply the policy to your repository:
   ```bash
   gcloud artifacts repositories set-cleanup-policies [REPOSITORY_NAME] \
       --location=[LOCATION] \
       --policy=cleanup-policy.json \
       --project=[PROJECT_ID]
   ```

### 9. Deployment Synchronization & Pre-Flight Checklist

To prevent local code changes from getting out of sync with Google Cloud Run (and to prevent container startup crashes from causing silent traffic rollbacks), strictly follow this checklist whenever modifying backend logic:

#### **Pre-Deployment Checklist**
- [ ] **1. Pre-Flight Python Syntax Verification**: Run `python -m py_compile` on all modified Python files (`app/api/main.py`, `app/assistant/function_registry.py`, `services/next_day_predictor/features.py`, etc.) to ensure zero unclosed syntax errors that would crash `uvicorn` during container startup.
- [ ] **2. File Exclusion Exemption Verification**: Verify `.dockerignore` and `.gcloudignore` do not use broad wildcards (`data/*`) that accidentally drop essential SQLite databases (like `data/history/indices_history.db`).
- [ ] **3. Mandatory Redeployment Trigger**: Any local code edit that modifies API routers, database queries, feature calculations, or model inference MUST be immediately deployed to Cloud Run using `scripts/deploy_master.ps1`. Never assume local changes are active in the cloud.

#### **Post-Deployment Checklist**
- [ ] **4. Active Revision Traffic Verification**: Run:
      ```bash
      gcloud run services describe ai-stock-api --region us-central1 --format="json(status.traffic,status.latestReadyRevisionName)"
      ```
      Verify that `traffic[0].revisionName` matches `latestReadyRevisionName`. If Cloud Run traffic remains 100% on an older revision, a container startup probe failed!
- [ ] **5. Endpoint Smoke Test**: Send an automated HTTP POST test request to `/api/v1/trading/next-day-predict?send_notify=false` to verify `HTTP 200 OK` is returned on the active revision.

### 10. Chat Responsiveness, Google Drive I/O & Deployment Batching

To avoid UI lockups, file-lock contention on Google Drive for Desktop, and prolonged agent wait times:
1. **Selective File Syncing**:
   - The workspace resides on Google Drive (`My Drive\ai_guild\...`). Google Drive actively locks files during sync.
   - Do NOT run full-tree directory mirrors (`robocopy /MIR`) across replica workspaces on every minor file change.
   - Restrict multi-workspace mirroring strictly to final task milestone completions.
2. **Pre-Deployment Local Batching**:
   - Always run pre-flight local compilation (`python -m py_compile` and `npm run build`) in a single batch before initiating remote Cloud Build / Cloud Run deploys.
   - Avoid executing redundant deployment commands for intermediate work-in-progress edits.
3. **Non-Blocking Background Tasks & Zombie Task Prevention**:
   - Long-running cloud deployment commands (`gcloud builds submit`, `gcloud run deploy`) should be executed with appropriate `WaitMsBeforeAsync` settings so they leverage reactive background notifications instead of hanging the synchronous turn.
   - Always audit and terminate completed/stale background tasks using `manage_task(Action='list')` and `manage_task(Action='kill')`.

### 11. Immutable Container Digest Pinning & Tag Race Prevention

To prevent Cloud Run from pinning and serving stale cached container revisions:
1. **Sequential Build-to-Deploy Gate**:
   - Never trigger `gcloud run deploy` concurrently with or before `gcloud builds submit` finishes.
   - Cloud Run permanently pins the exact SHA-256 digest resolved at the millisecond the deploy command is issued. If issued before GCR tag propagation completes, Cloud Run will lock onto the previous revision's image digest.
2. **Revision Digest Verification**:
   - Always verify that the active revision's image digest (`gcloud run services describe <service> --format="yaml(status.traffic)"`) corresponds to the latest build timestamp in GCR (`gcloud container images list-tags ...`).
3. **Post-Deployment Cleanup Order**:
   - Execute untagged image cleanup (`scratch/clean_images.py`) strictly AFTER the new Cloud Run revision is deployed and serving 100% traffic, ensuring active build digests are not deleted during revision initialization.

---


## Related Resources — Lessons RAG

Before deploying or troubleshooting GCP issues, query the project's RAG knowledge base:

```bash
# From portfolio_analyzer root:
.venv\Scripts\python .agents/skills/lessons_rag/scripts/rag_engine.py "your question here"

# Useful examples for this skill:
.venv\Scripts\python .agents/skills/lessons_rag/scripts/rag_engine.py "memory quota cloud run deployment"
.venv\Scripts\python .agents/skills/lessons_rag/scripts/rag_engine.py "multiprocessing postgres connection child process"
.venv\Scripts\python .agents/skills/lessons_rag/scripts/rag_engine.py "gcloud windows unicode error upload"
.venv\Scripts\python .agents/skills/lessons_rag/scripts/rag_engine.py "oauth redirect uri custom domain"
```

See `.agents/skills/lessons_rag/SKILL.md` for full usage instructions.


