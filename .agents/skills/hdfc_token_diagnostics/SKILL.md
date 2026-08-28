---
name: HDFC Broker Token & Proxy Diagnostics
description: Operational procedure, runbooks, diagnostic scripts, and troubleshooting rules to audit, generate, and resolve HDFC Securities InvestRight API session token, GCP Static IP Proxy (136.111.49.27:8080), and Nginx upstream DNS resolution issues.
---

# HDFC Broker Token & Proxy Diagnostics

This skill encapsulates the exact procedure, automated diagnostic tools, and troubleshooting runbooks for HDFC Securities API authentication, session token generation, GCP Static IP Proxy maintenance (`136.111.49.27:8080`), Nginx DNS resolution, and Neon DB token persistence.

---

## Quick Diagnostic Command

Run the automated diagnostic tool to instantly inspect the proxy, HDFC API login endpoint, direct connectivity, and DB token status:

```powershell
python .agents/skills/hdfc_token_diagnostics/scripts/diagnose_hdfc_token.py
```

---

## 1. HDFC Session Generation Procedure

To generate a fresh HDFC session token before market open:

```powershell
python scripts/generate_hdfc_session.py
```

### Flow Checklist
1. **Pre-collect Credentials (Step 0)**: The script prompts for HDFC Username and Password *before* initiating Step 1 (`tokenId` generation) to prevent `tokenId` timeout while typing.
2. **Proxy Authorization**: All 5 authentication requests (`/login`, `/login/validate`, `/twofa/validate`, `/authorise`, `/access-token`) pass through `http://136.111.49.27:8080/oapi`.
3. **2FA Challenge Processing**: Displays 2FA type (`SMS`/`EMAIL`) and sanitizes whitespace in OTP entry.
4. **Database Persistence**: Saves `accessToken` to Neon PostgreSQL DB (`options_trader_state` table with key `hdfc_session_token`).

---

## 2. Common Errors & Troubleshooting Runbooks

### Issue A: `Read timed out` / `HTTPConnectionPool(host='136.111.49.27', port=8080): Read timed out`
* **Symptom**: Step 1 or API requests to proxy `136.111.49.27:8080` hang for 10-15 seconds and time out.
* **Why HDFC Changes IP Addresses**: HDFC Securities API runs behind an AWS Application Load Balancer (ALB) and Route53 DNS pool that frequently rotates across multiple AWS data center IPs (e.g. `65.2.95.192`, `43.205.16.73`, `3.6.201.0`).
* **Root Cause**: If Nginx uses static `proxy_pass` or if duplicate legacy files exist in `/etc/nginx/sites-enabled/` that conflict with `/etc/nginx/conf.d/`, Nginx will retain dead IPs across rotation events.
* **Runbook Fix**:
  1. Purge duplicate configurations and restart Nginx on the VM:
     ```powershell
     gcloud compute ssh hdfc-static-proxy --zone=us-central1-a --project=project-b7ab4ad8-6cf4-491a-b4e --command="sudo rm -f /etc/nginx/sites-enabled/* /etc/nginx/sites-available/* && sudo systemctl restart nginx"
     ```
  2. Verify Nginx uses dynamic resolver and variable capture in `/etc/nginx/conf.d/hdfc_proxy.conf`:
     ```nginx
     resolver 8.8.8.8 1.1.1.1 valid=30s ipv6=off;
     set $backend "developer.hdfcsec.com";

     location ~ ^/oapi/(.*)$ {
         proxy_pass https://$backend/oapi/$1$is_args$args;
         proxy_set_header Host $backend;
         proxy_ssl_name $backend;
         proxy_ssl_server_name on;
         proxy_ssl_protocols TLSv1.2 TLSv1.3;
     }
     ```


---

### Issue B: `HTTP 404 Not Found` (Nginx Double-Pathing or User-Agent Block)
* **Symptom**: Proxy returns `<html><head><title>404 Not Found</title></head>...` or API returns `HTTP 404`.
* **Root Cause 1 (Double Pathing)**: Nginx `proxy_pass https://$backend/oapi/;` without regex capture appends `/oapi/` twice (`/oapi//oapi/v1/login`).
* **Root Cause 2 (User-Agent Block)**: HDFC API gateway rejects default Python `python-requests` User-Agent with HTTP 404.
* **Runbook Fix**:
  1. Force browser User-Agent in client headers or Nginx config:
     `proxy_set_header User-Agent "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ...";`
  2. Use regex path capture `location ~ ^/oapi/(.*)$` to ensure `/oapi/` is cleanly mapped to `$backend/oapi/$1$is_args$args`.

---

### Issue C: `HTTP 400` / OTP Rejection during Step 3 (`/twofa/validate`)
* **Symptom**: OTP entry fails with `Invalid OTP` or `HTTP 400` even when entering the correct SMS code.
* **Root Cause 1 (Non-Whitelisted IP)**: The request was sent directly to `developer.hdfcsec.com` instead of passing through the registered Static IP Proxy `136.111.49.27`.
* **Root Cause 2 (Whitespace / Stray Characters)**: OTP string contains newline `\n` or trailing whitespace.
* **Runbook Fix**:
  1. Ensure `PROXY_BASE_URL = "http://136.111.49.27:8080/oapi"` is active in `scripts/generate_hdfc_session.py`.
  2. Sanitize OTP input using `.strip()`.

---

### Issue D: `HTTP 401` / `{"error":"invalid credentials"}` during Step 2 (`/v1/login/validate`)
* **Symptom**: Step 1 succeeds in fetching `tokenId`, but Step 2 fails with `Credential validation failed: HTTP 401 {"error":"invalid credentials"}`.
* **Root Cause**:
  1. **Typo in Password**: The hidden password input in `getpass` had a mistyped character or accidental copy-paste whitespace.
  2. **Username Casing**: HDFC InvestRight expects your exact Login ID (typically in UPPERCASE, e.g. `MANJUMV`).
  3. **Recent Password Reset**: Password was changed on HDFC web portal or mobile app.
* **Runbook Fix**:
  1. Re-run `python scripts/generate_hdfc_session.py`.
  2. Type your Username carefully (e.g. `MANJUMV`).
  3. Enter your HDFC InvestRight web/app login password slowly or paste it cleanly without trailing spaces.


---

## 3. Pre-Market Check List for HDFC Broker Readiness

- [ ] **1. GCP VM Running**: Verify `hdfc-static-proxy` VM is active (`STATUS: RUNNING`).
- [ ] **2. Proxy Health**: Verify `http://136.111.49.27:8080/health` returns `HTTP 200 OK`.
- [ ] **3. Session Token Freshness**: Run `python .agents/skills/hdfc_token_diagnostics/scripts/diagnose_hdfc_token.py` to confirm session token timestamp in Neon DB matches today's date.
- [ ] **4. Regenerate Token**: If session token is expired or missing, execute `python scripts/generate_hdfc_session.py`.

---

## Related Resources — Lessons RAG

Query the project's RAG knowledge base for documented HDFC broker integration experiences:

```bash
python .agents/skills/lessons_rag/scripts/rag_engine.py "HDFC broker static IP proxy"
python .agents/skills/lessons_rag/scripts/rag_engine.py "HDFC User-Agent 404 error"
```
