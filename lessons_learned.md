# Portfolio Analyzer: Lessons Learned

## 1. Architectural Lessons

### The "Silent Killer": Startup Auto-Operations
*   **The Problem**: A `Dockerfile` or `main.py` that runs "invisible" maintenance tasks (like `update_error_model_if_due()`) can triple the "Cold Start" time on Cloud Run.
*   **The Lesson**: Maintenance logic should be periodic (CRON) or user-triggered via a dedicated admin expander, never part of the critical rendering path.

### Environment-Specific Identity
*   **The Problem**: Portfolios were "missing" locally because the app used `user_id=1` while the database had entries for `m.manjunatha@gmail.com`.
*   **The Lesson**: Always expose the current `user_id` and `user_email` in a "Debug" section or Sidebar caption during development to make identity-mapping explicit.

## 2. Performance & Database Optimization

### SQLite High-Performance Tuning (WAL Mode)
*   **The Problem**: Chunked `executemany` inserts (e.g., 2 million rows) with `ON CONFLICT DO UPDATE SET` took up to 20 minutes because SQLite's default `journal_mode=DELETE` forces heavy file-level disk flushes and blocks concurrent background reads.
*   **The Lesson**: For massive data pipelines on local SQLite databases, enable Write-Ahead Logging (`WAL`) mode via a SQLAlchemy engine connect event (`PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;`). This accelerates bulk UPSERT operations by over 10x (from 2,000 to 50,000+ rows/second) and significantly reduces `database is locked` contention during background tasks.

### Massive Pipeline Vectorization
*   **The Problem**: Data pipelines running complex quantitative scoring models on 2 million records stalled completely due to looping over `dict` generators and scalar Python object creation.
*   **The Lesson**: Generate Pandas DataFrames directly from aggregation groupings, and extract native NumPy column arrays (`df['column'].values`) to zip into tuples for `executemany`. This drops Python-side iteration time for 2 million rows from minutes to milliseconds.
### Indices: Single vs. Composite
*   **The Problem**: Querying `scores` by `date` was fast, but sorting/slicing the top 10 stocks for that date was still slow under load.
*   **The Lesson**: A single index on `date` is insufficient for "Top N" queries. A composite index on `(date, rank)` allows the database to perform index-only scans for the most frequent quantitative operations.

### The N+1 Query Trap in ORMs
*   **The Problem**: Loading portfolios with their symbols took `1 + N` queries (1 for portfolios, N for each portfolio's stocks).
*   **The Lesson**: Even in simple scripts, the performance difference between 1 bulk query with `joinedload` and N small queries is the difference between an "instant" load and a 1-2 second lag.

## 3. UI/UX Design for Data Science

### "Perceived Speed" vs. "Real Speed"
*   **The Problem**: Users felt the site was "slow" because the whole page stayed blank while the heavy Stop-Loss analysis ran.
*   **The Lesson**: Decompose components. Rendering the Top 10 Symbols immediately gives the user something to read while they decide if they want to wait for the deeper "Risk Analysis."

### Session State as a "Short-Term Cache"
*   **The Problem**: Navigating back and forth re-triggered expensive backtests even when parameters hadn't changed.
*   **The Lesson**: Supplement `@st.cache_data` with manual `st.session_state` persistence for UI-heavy results. This avoids the overhead of hashing large function arguments on every script rerun.

### Stale Frontends and Cache Invalidation
*   **The Problem**: Users saw "old dates" (e.g. March 19) despite the database being updated to March 24. This was due to `st.cache_data` having a 1-hour TTL and `st.session_state` persisting the old date preference across page refreshes in the same session.
*   **The Lesson**: 
    1.  Use short TTLs (< 5 mins) for "metadata" functions that return the available date range.
    2.  Proactively check `st.session_state.date < db_latest_date` on every run and force an update to the latest date.
    3.  Trigger re-calibration of heavy stats (like Auto-N) whenever a newer `as_of_date` is selected.

## 4. Deployment & Infrastructure (GCP Cloud Run)

### Memory Quotas in Rollouts
*   **The Problem**: Deployments fail with `Quota violated` even if the project has enough memory.
*   **The Lesson**: Cloud Run rollouts double the usage (Old + New versions run at once). Ensure the region project quota permits sufficient headroom (e.g., peak use = 2x instance RAM).

### Multi-processing Disconnections
*   **The Problem**: Enabling Multiprocessing caused Neon PostgreSQL to close connections unexpectedly.
*   **The Lesson**: Child processes "inherit" DB socket handles but can't share them. `engine.dispose(close=False)` in the worker's first line is mandatory.

### Service Configuration Drift (Cloud Run)
*   **The Problem**: Deploying code pushes (e.g., using `gcloud run deploy --source .`) to one service can bypass critical, service-level configurations and environmental secrets (like `DATABASE_URL` secret references) defined in `service.yaml`, causing downstream database connection failures (`localhost:5432 failed: Connection refused`) when the container spawns.
*   **The Lesson**: Always use Knative service definitions (`gcloud run services replace service.yaml`) to roll out new container configuration settings. Never bypass declared parameters with raw command-line arguments without maintaining the parameters. Verify frontend-to-backend database connectivity right after deployment.

## 5. Broker Integration & Alerting (HDFC & chADi)

### Missing Files in Docker Bundles (.dockerignore)
*   **The Problem**: Derivatives trading failed on June 16 because `.dockerignore` excluded the entire `data/` directory, omitting the critical `ir-security-master.csv` required for contract lookups in Cloud Run.
*   **The Lesson**: Do not use broad wildcards (`data/*`) without explicit exemptions for required static assets (`!data/ir-security-master.csv`). Always run a quick file check on the container image post-build.

### Strict Broker Payload Schemas
*   **The Problem**: Live option entries failed on June 22 because the order payload was missing the `"instrument_segment"` key, and the premium fetcher (`/fetch-ltp`) was missing the parent `"data"` wrapping. Both threw HTTP 400 errors.
*   **The Lesson**: Sandbox dry runs do not guarantee API compliance. Always validate payload schemas directly against the broker's OpenAPI specification or run a single-unit integration test.

### Polling Workers on Serverless Containers
*   **The Problem**: chADi WhatsApp notifications failed because the `chadi-worker` background daemon scaled to 0 instances due to lack of inbound HTTP requests.
*   **The Lesson**: Serverless platforms (like Cloud Run) default to 0-scaling for idle instances. Background polling daemons must be explicitly configured with a minimum instance count of 1 (`--min-instances=1`) to stay online.

### 24-Hour Messaging Policy Restrictions
*   **The Problem**: Free-text WhatsApp alerts were silently discarded by Meta despite the API returning `200 OK`.
*   **The Lesson**: Sandbox/Test numbers cannot send free-text messages to a user unless a 24-hour session window is active. Recipient must initiate a conversation first (e.g. by texting "Hi").

### Deployment Synchronization & Automated Pre-Flight Verification
*   **The Problem**: Local Python code changes were written locally, but Cloud Run was running an older container revision. When a scheduled job executed at 3:31 PM IST, the endpoint threw `FileNotFoundError` because the fix was only present in local code. Furthermore, a syntax error in a secondary file caused Cloud Run container startup probes to fail, triggering a silent rollback to the older revision.
*   **The Lesson**: 
    1. Any code edit impacting backend routers, model inference, or data pipelines MUST be immediately deployed to Cloud Run using `scripts/deploy_master.ps1`. Never assume local changes are active in the cloud.
    2. Before deployment, run an automated `python -m py_compile` check on modified modules to ensure zero syntax errors trigger container startup probe rollbacks.
    3. Immediately after `gcloud run deploy`, audit active traffic to verify `traffic[0].revisionName == latestReadyRevisionName` and execute an automated HTTP smoke test against the live endpoint.

### AWS Elastic Load Balancer IP Rotation & Nginx Conf.d vs Sites-Enabled Drift
*   **The Problem**: HDFC Securities API runs behind an AWS Application Load Balancer / Route53 pool that rotates across IP pools (`65.2.95.192`, `43.205.16.73`, `3.6.201.0`). Requests through the GCP Static IP Proxy timed out because a legacy `/etc/nginx/sites-enabled/hdfc-proxy` file was conflicting with `/etc/nginx/conf.d/hdfc_proxy.conf` and pinning Nginx to an old cached IP.
*   **The Lesson**:
    1. In Debian/Ubuntu Nginx setups, purge all duplicate files from `/etc/nginx/sites-enabled/` and `/etc/nginx/sites-available/` when using `/etc/nginx/conf.d/`.
    2. Use dynamic resolver with variables (`resolver 8.8.8.8 1.1.1.1 valid=30s;` and `proxy_pass https://$backend/oapi/$1$is_args$args;`) to guarantee automatic DNS refresh every 30 seconds.

## 6. Frontend Presentation & Cross-Model Schema Discipline

### Universal Principle: Discriminated UI Layouts vs. "One-Size-Fits-All" Component Coupling
*   **The General Problem (Cross-App Anti-Pattern)**:
    When distinct backend engines, computational algorithms, or polymorphic domain entities produce similar high-level outcomes (e.g., both yield a "prediction", "status", or "score"), developers frequently force them into a single "one-size-fits-all" UI component and a shared API schema.
    This creates three recurring failure modes across any software development:
    1. **Metric Leakage & False Semantic Equivalency**: Fields specific to one algorithm (e.g., classification probabilities, Bayesian intervals) inadvertently render on deterministic or rule-based models where they are mathematically meaningless or misleading, and vice versa.
    2. **Silent Schema Drift via Fallback Defaults**: Assigning default values to discriminator fields in API models (e.g., `model_type: str = "analytical"`) causes polymorphic endpoints (like a next-day ML prediction) to silently inherit the wrong discriminator tag if omitted, corrupting frontend rendering.
    3. **Unconditional Property Rendering**: UI code that blindly renders every non-null property on a shared object (e.g., `call && put && <span>C: {c} | P: {p}</span>`) causes irrelevant fields to clutter interfaces that should have distinct visual structures.

*   **The Universal Engineering & Design Rules**:
    1. **Strict Discriminated Unions at the API Boundary**: When an API returns polymorphic domain objects, enforce a mandatory discriminator field (e.g., `model_type`, `engine_type`) with **NO fallback default values**. Every endpoint must explicitly declare its variant so schema mismatches fail loudly at compile/validation time.
    2. **Explicit Layout Specialization in UI Components**: UI components consuming polymorphic data must strictly branch their visual representation using explicit discriminated switches or dedicated sub-components (e.g., `<DeterministicCard />` vs `<ProbabilisticCard />`). A component must NEVER render metrics belonging to Model B when displaying Model A.
    3. **Semantic Display Matrix**: For multi-model interfaces, define an explicit visual matrix specifying which metrics are mandatory, optional, and strictly forbidden for each entity type:
       - *Deterministic / Mathematical Models*: Render rule triggers, raw margins, and mapped thresholds (e.g. Signal + Margin + Confidence Band; strictly exclude probabilistic classification percentages).
       - *Probabilistic / Machine Learning Models*: Render directional outputs, class probability distributions, and confidence grades (e.g. Signal + Confidence Band + Class Probabilities; strictly exclude deterministic margin metrics).

### Timezone Conversion & Canonical Storage Discipline
*   **The General Problem**: When serverless cloud containers (Google Cloud Run, AWS Lambda) execute in UTC, developers frequently perform string formatting like `datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S <TZ>")`, manually appending a localized timezone label (e.g., `" IST"`) without applying the actual numeric time offset (`+5:30`). This causes UIs to display UTC timestamps deceptively labeled as local time.
*   **The Universal Engineering Rules**:
    1. **Canonical UTC Persistence**: Store all database timestamps as timezone-aware UTC datetime objects (`TIMESTAMP WITH TIME ZONE`). Never store pre-baked localized timezone strings in persistent database columns.
    2. **Serialization-Time Localization**: Convert UTC timestamps to the target local timezone (`pytz.timezone("Asia/Kolkata")`) dynamically at the API serialization boundary.
    3. **Explicit Formatter Helpers**: Ban manual string concatenation of timezone names; always format through localized datetime objects (`dt.astimezone(target_tz).strftime("%Y-%m-%d %I:%M:%S %p %Z")`).




