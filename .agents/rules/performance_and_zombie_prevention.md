# High-Performance Data Processing & Zombie Process Prevention Rules

Whenever generating, modifying, or executing data pipeline scripts in this project, you MUST strictly follow these rules to guarantee execution speed and prevent database lockups.

---

## Rule 1: Mandatory Vectorization (No 2.07M Dict Loops)
1. **Never use `.iloc`, `.iterrows()`, or `for r in records` dict builders** across large pandas DataFrames (>10,000 rows).
2. **Use Vectorized NumPy Column Conversions**:
   ```python
   # DO THIS (Sub-second execution):
   s_ids = df["stock_id"].astype(int).values
   d_strs = df["date"].astype(str).values
   scores = df["composite_score"].astype(float).values
   tuples_data = list(zip(s_ids, d_strs, scores))
   
   # NEVER DO THIS (Takes 4-5 minutes):
   records = []
   for _, row in df.iterrows():
       records.append({"stock_id": int(row["stock_id"]), "date": pd.Timestamp(row["date"]).date()})
   ```

---

## Rule 2: SQLite Raw Batching & Chunked Commits
1. **Never execute SQLAlchemy ORM bulk statements with small `batch_size = 500` without chunked commits**. Uncommitted SQLite transactions holding >100,000 rows cause extreme file lock stalls and journal memory inflation.
2. **Use Native SQLite `executemany` with 50,000-Row Chunked Commits**:
   ```python
   raw_conn = db.bind.raw_connection()
   try:
       cursor = raw_conn.cursor()
       sql = "INSERT INTO scores (stock_id, date, composite_score) VALUES (?, ?, ?) ON CONFLICT DO UPDATE ..."
       batch_size = 50000
       for i in range(0, len(tuples_data), batch_size):
           batch = tuples_data[i:i + batch_size]
           cursor.executemany(sql, batch)
           raw_conn.commit()
   finally:
       raw_conn.close()
   ```

---

## Rule 3: Zombie Process & Database File Lock Prevention
1. **Always audit running background tasks** via `manage_task(Action='list')` before launching any command that writes to `core_stocks.db` or `indices_history.db`.
2. **Kill Stale Background Tasks Immediately**: If a previously spawned task is still running or locked on SQLite, terminate it using `manage_task(Action='kill', TaskId=...)` before starting a new process to avoid `sqlite3.OperationalError: database is locked`.

---

## Rule 4: Data Provider Speed Standard
1. **Default `DATA_PROVIDER` MUST always be `"YFINANCE"`** with direct Yahoo v8 Chart API fetching.
2. **Bypass HDFC 404 Endpoint Retries**: Never set default `DATA_PROVIDER="HYBRID"` for NIFTY 500 stock update runs, as non-registered tickers produce 400+ sequential HTTP 404 network timeouts.
