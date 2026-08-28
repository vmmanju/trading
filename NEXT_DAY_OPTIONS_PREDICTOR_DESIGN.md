# Next-Day Index Options Predictor — Hybrid Architectural Design

## 1. Objective

Build a decision-support model that runs **at 15:30 IST on trading day `t`** (10 minutes before options trading closes) and produces a directional plan for trading day `t+1` for:

- **Nifty 50**
- **Bank Nifty**
- **Midcap Nifty**
- **SENSEX**

The model answers a narrow question:

> Given the preceding N days of actual index movements (Close − Open), the near-close price on day `t`, and the current volatility regime, what is the probability that a sufficiently large intraday move on `t+1` will justify a long CALL, a long PUT, or no trade?

This predictor is an **overlay** to the current same-day pre-market engine. It must not replace that engine until its out-of-sample results are independently validated.

---

## 2. Decision Timeline

### 2.1 Production Flow (Cloud Run)

```mermaid
sequenceDiagram
    participant Scheduler as Cloud Scheduler
    participant Engine as Next-Day Predictor (Cloud Run)
    participant Market as NSE Session (Day t)
    participant Relay as Notification Relay (WhatsApp)
    participant Trader as Trader

    Note over Market: NSE session open 09:15 – 15:30
    Scheduler->>Engine: 15:30 IST — Trigger next-day prediction
    Engine->>Market: Fetch near-close prices (LTP at ~15:29)
    Engine->>Engine: Derive day-t direction from (LTP − Open)
    Engine->>Engine: Build features from past N days actual movements
    Engine->>Engine: Run ML model + Bayesian fusion
    Engine->>Engine: Persist plan to DB + CSV
    Engine->>Relay: 15:31 IST — Send t+1 plan via WhatsApp
    Relay->>Trader: "Tomorrow: CALL (HIGH) on Nifty 50, Bank Nifty..."
    Note over Trader: 15:31 – 15:40 IST — 9-minute window to act
    Trader->>Market: Execute overnight position before 15:40 close
```

### 2.2 Timing Constraints

| Event | Time (IST) | Description |
|:---|:---:|:---|
| **Cloud Scheduler trigger** | **15:30** | Fires the next-day prediction endpoint |
| **Near-close price fetch** | **15:29–15:30** | Fetch LTP for all 4 indices. Use `(LTP − Open)` as day-`t` movement proxy |
| **Prediction computed** | **15:30–15:31** | ML inference + Bayesian fusion + persistence |
| **WhatsApp notification sent** | **15:31** | Trader receives actionable plan with confidence |
| **Options trading closes** | **15:40** | Trader has a **9-minute execution window** to go long or short |

> [!IMPORTANT]
> **Day-`t` direction at 15:30**: Since the market hasn't officially closed yet, the current day's movement is derived from `(LTP at 15:29 − Open)` rather than `(Close − Open)`. Historically, the 15:29 LTP and the official 15:30 Close are highly correlated (>99.5%), so this proxy is reliable. However, the model must be **trained on actual Close−Open** and **infer on LTP−Open** — the training/inference mismatch is negligible but must be documented.

### 2.3 Backtesting & Experiment Flow (Local)

For offline experiments, the predictor runs after market close using finalised OHLC data:

```mermaid
sequenceDiagram
    participant DB as indices_history.db
    participant Features as Feature Builder
    participant Model as ML + Bayesian Model
    participant Report as Accuracy Report

    DB->>Features: Load OHLCV for all indices (500+ trading days)
    Features->>Features: Derive actual daily direction (Close > Open → CALL)
    Features->>Features: Build rolling N-day sequence features
    Features->>Model: Walk-forward train/predict loop
    Model->>Report: Out-of-sample accuracy, P&L, calibration metrics
```

### 2.4 Critical Constraint

Every input must be known **no later than 15:30 IST on day `t`**. The model must never use any part of day `t+1` to form the decision.

---

## 3. Target Variable Definition

For index `i`, define the next-session intraday return:

$$r_{i,t+1}^{\text{intra}} = \frac{Close_{i,t+1} - Open_{i,t+1}}{Open_{i,t+1}}$$

Use a **three-class volatility-scaled target**:

$$y_{i,t+1} = \begin{cases} \text{CALL} & r_{i,t+1}^{\text{intra}} > \tau_{i,t} \\ \text{PUT} & r_{i,t+1}^{\text{intra}} < -\tau_{i,t} \\ \text{NO\_TRADE} & |r_{i,t+1}^{\text{intra}}| \le \tau_{i,t} \end{cases}$$

where $\tau_{i,t}$ is a small fraction (e.g., 0.15×) of trailing 20-day realised volatility. This prevents low-amplitude chop sessions from being labelled as actionable and automatically adapts to market regime. The exact fraction is selected **only inside training windows** during walk-forward validation.

Additionally, maintain a **binary comparison target** (`CALL` if $Close > Open$, else `PUT`) as a baseline benchmark to measure whether the volatility-scaled target delivers better trading outcomes.

> [!NOTE]
> Version 1 forecasts **underlying index direction and move sufficiency**, not option profit. A future option-P&L target (Phase D) requires historical option bid/ask, implied volatility, expiry, strike, and liquidity data.

---

## 4. Data Sources and Signal Derivation

### 4.1 Primary Data Source

| Source | Use |
|:---|:---|
| `data/history/indices_history.db` | Daily OHLCV for the 4 target indices (`^NSEI`, `^NSEBANK`, `^NSEMDCP50`, `^BSESN`) and macro series (NASDAQ `^IXIC`, Crude `BZ=F`, Hang Seng `^HSI`, US 10Y `^TNX`, India VIX `^INDIAVIX`). **This is the single source of truth for all historical signals and features.** |

### 4.2 Signal Derivation: Actual Close−Open Movement

Instead of relying on stored algorithmic predictions (which have insufficient verified history), the historical signal for each day is derived directly from actual price data:

$$\text{Signal}_t = \begin{cases} \text{CALL} & \text{if } Close_t > Open_t \\ \text{PUT} & \text{if } Close_t < Open_t \\ \text{NEUTRAL} & \text{if } Close_t = Open_t \end{cases}$$

**Advantages over prediction-based signals:**

| Dimension | Prediction-Based | Actual Close−Open |
|:---|:---|:---|
| **Available history** | ~210 dates (6 verified, 204 placeholder) | **500+ trading days** (all verified) |
| **Data quality risk** | 359/365 rows have placeholder scores | **Zero placeholders** — ground truth |
| **Signal accuracy** | Depends on algo accuracy | **Perfect by definition** |
| **Training data size** | ~800 rows (4 indices × 210 days) | **~2,000+ rows** (4 indices × 500+ days) |

### 4.3 Supplementary Sources

| Source | Use | Status |
|:---|:---|:---|
| `data/options_trade_plan_history.csv` | Historical base-engine predictions. | **Optional secondary feature** — usable only for the ~6 verified rows. Will become a full feature once live predictions accumulate over coming weeks. |
| `data/daily_predictions.csv` | Daily factor-level prediction cue records. | Reference only in Version 1. |

### 4.4 Real-Time Data (Cloud Production)

In the 15:30 IST Cloud Run flow, the current day's signal is derived from a **live price fetch**:

```python
# At 15:30 IST on day t:
ltp = fetch_last_traded_price(index)       # Near-close LTP at ~15:29
today_open = fetch_today_open(index)        # From morning session
today_direction = "CALL" if ltp > today_open else "PUT"
today_return = (ltp - today_open) / today_open
```

This near-close proxy replaces the official Close for real-time inference. Historical training always uses the actual Close.

---

## 5. Feature Engineering

### 5.1 Core Movement Features (per index)

For each target index at decision time (15:30 IST on day `t`):

| Feature Group | Variables | Count |
|:---|:---|:---:|
| **Intraday returns** | $(Close - Open) / Open$ for days $t, t-1, \ldots, t-5$ | 6 |
| **Close-to-close returns** | $(Close_t - Close_{t-1}) / Close_{t-1}$ for same window | 6 |
| **Direction sequence** | `CALL` (+1) or `PUT` (−1) based on Close vs Open | 6 |
| **Volatility-scaled sign** | $-1, 0, +1$ based on whether return exceeds $\tau$ band | 6 |
| **Cumulative returns** | Sum of intraday returns over 3, 4, and 5-day windows | 3 |
| **Positive session fraction** | Fraction of CALL days in each window | 3 |
| **Intraday range** | $(High - Low) / Open$ and trailing average range | 6 |
| **Realised volatility** | 5-day and 20-day trailing RV | 2 |
| **Trend / regime** | Price-to-20-day MA ratio, volatility regime label | 2 |

The 3, 4, and 5-day variants are **model candidates**. The optimal lookback is determined by walk-forward validation — not pre-selected globally.

### 5.2 Macro & Volatility Features

Known at or before 15:30 IST on day `t`:

- NASDAQ previous-close overnight shift.
- Brent crude oil shift.
- US 10-year yield change.
- Hang Seng overnight gap.
- India VIX level and day-over-day VIX change.

> [!WARNING]
> **FII flow and geopolitical sentiment** are not stored historically in `indices_history.db`. In Version 1, **exclude them** from historical features. They remain live inputs to the pre-market engine but must not be substituted with hindsight values in a historical backtest. Add them only after a point-in-time historical source has been acquired.

### 5.3 Cross-Index Agreement Features

For every decision date, compute:

- Whether all 4 indices moved in the same direction on day `t`.
- Count of CALL vs PUT actual movements across the 4 indices.
- Whether day-`t` move was a reversal or continuation of the preceding 3/4/5-day window.
- Streak length: consecutive same-direction days (momentum indicator).

### 5.4 Base Engine Prediction (Optional, Future Feature)

Once sufficient verified live predictions accumulate (target: 60+ trading sessions):

- Add the pre-market engine's `Signal`, `Confidence`, and `Plan_Action` as categorical features.
- Track whether the algo prediction agreed with the actual day-`t` movement (signal confirmation feature).
- Measure marginal accuracy lift from adding algo predictions vs actual-movement-only features.

---

## 6. Model Architecture

### 6.1 Two-Stage Pipeline

```mermaid
flowchart TD
    A["Index OHLCV + Macro History"] --> B["Point-in-Time Feature Builder"]
    B --> C["ML Probability Model"]
    B --> D["Bayesian Movement Reliability Model"]
    C --> E["Calibrated CALL / PUT / NO_TRADE Probabilities"]
    D --> F["Regime-Conditioned Movement Pattern Posterior"]
    E --> G["Logit-Space Decision Fusion"]
    F --> G
    G --> H["Final Plan: CALL, PUT, or NO_TRADE + Confidence"]
    H --> I["Persisted Plan + Audit Record"]
    H --> J["WhatsApp Notification at 15:31 IST"]
```

### 6.2 Stage 1 — ML Probability Model (The Prior)

Train a model that outputs **calibrated class probabilities**, not just hard predictions.

**Progressive model ladder:**

1. **Baseline: Multinomial Logistic Regression** with L2 regularisation. One shared model across all 4 indices with an index categorical feature. This establishes a performance floor.
2. **Candidate: Gradient Boosted Trees** (scikit-learn `GradientBoostingClassifier` or `HistGradientBoostingClassifier`). Compare against baseline only after logistic regression is stable.
3. **Do not use** deep learning, LSTMs, or transformers. With ~500 training dates, high-capacity models will still overfit on financial data with low signal-to-noise.

**Mandatory calibration step:** After training, apply **isotonic regression** or **Platt scaling** fitted only on each training fold's validation set. Raw tree-model probabilities are unreliable for downstream Bayesian fusion.

**Output:** $p_{\text{ml}}(\text{CALL}), p_{\text{ml}}(\text{PUT}), p_{\text{ml}}(\text{NO\_TRADE})$ — calibrated probabilities summing to 1.0.

### 6.3 Stage 2 — Bayesian Movement Reliability Model

The Bayesian component estimates the **reliability of a specific movement pattern** leading to a particular next-day outcome. For each `(index, N-day_pattern, volatility_regime)` group, maintain a trailing posterior:

$$q \sim \text{Beta}(\alpha + \text{correct}, \; \beta + \text{incorrect})$$

where "correct" means the pattern historically led to the predicted direction on day `t+1`.

**Prior selection:** Start with $\text{Beta}(8, 8)$ (uninformative, centered at 50%). Run a sensitivity analysis across $\text{Beta}(2,2)$ through $\text{Beta}(20,20)$ during training to verify robustness.

**Exponential decay:** Apply a decay factor $\lambda \in [0.95, 0.99]$ to historical counts so that older regimes carry less weight:

$$\text{correct}_{\text{decayed}} = \sum_{k} \lambda^{t-k} \cdot \mathbb{1}[\text{pattern}_k \text{ predicted correctly}]$$

**Posterior mean and interval:**

$$E[q] = \frac{\alpha + \text{correct}}{\alpha + \beta + \text{correct} + \text{incorrect}}$$

$$\text{95\% credible interval from Beta quantiles}$$

> [!IMPORTANT]
> The posterior **interval** is as important as the mean. Sparse or unstable pattern groups (few observations) produce wide intervals and should **reduce** confidence, not amplify it.

### 6.4 Decision Fusion — Logit-Space Combination

Combine the ML probability and Bayesian reliability **without assuming independence**:

$$\text{logit}(p_{\text{final}}) = w \cdot \text{logit}(p_{\text{ml}}) + (1 - w) \cdot \text{logit}(E[q])$$

where $w$ is selected inside the inner walk-forward training loop via grid search over $w \in \{0.3, 0.4, 0.5, 0.6, 0.7\}$.

**Why logit-space?** Naive probability multiplication ($p_{\text{final}} = p_{\text{ml}} \times E[q]$) assumes conditional independence — a flawed assumption since both models consume related market data. Logit-space linear combination avoids this bias and is standard in ensemble calibration.

---

## 7. Decision Policy

Emit a tradable direction **only when all conditions hold**:

1. The top predicted class is `CALL` or `PUT` (not `NO_TRADE`).
2. $p_{\text{final}}$ exceeds a confidence threshold selected during training (e.g., 0.60–0.70).
3. The **lower bound** of the Bayesian posterior credible interval exceeds a minimum reliability threshold (e.g., 0.45).
4. The expected underlying move exceeds the volatility-scaled no-trade band $\tau$.
5. All required price inputs are complete and the trading calendar confirms a next session.

Otherwise emit **`NO_TRADE`**.

**Position sizing:** Not included in Version 1. The first live release must be fixed-size or paper-trading only. Sizing may be added in Phase D after stability is demonstrated.

---

## 8. Validation Protocol

### 8.1 Walk-Forward (Non-Negotiable)

Use **expanding or rolling windows** with a **one-session embargo**:

1. Train using all observations available before date `d`.
2. Select hyperparameters, lookback length ($N$), probability calibration, fusion weight ($w$), and thresholds **within that training period only**.
3. Predict the next unseen date(s).
4. Advance the window and repeat.

> [!CAUTION]
> **Never use random K-fold cross-validation.** Temporal ordering is fundamental to financial data. Random splits create look-ahead leakage that inflates accuracy. Fit scalers, thresholds, calibration models, and Bayesian counts using training data only.

### 8.2 Candidate Comparisons

Run the walk-forward protocol for at least these configurations:

| Candidate | Description |
|:---|:---|
| Baseline 0 | Naive frequency: predict majority class from trailing window |
| Candidate 1 | Actual movement sequence (3-day) + ML |
| Candidate 2 | Actual movement sequence (4-day) + ML |
| Candidate 3 | Actual movement sequence (5-day) + ML |
| Candidate 4 | Best lookback ML only (no Bayesian fusion) |
| Candidate 5 | Best lookback ML + Bayesian movement pattern fusion |

Choose the **smallest model that consistently wins out of sample**. The answer to "3, 4, or 5 days?" is a **result** of these comparisons, not a pre-selected parameter.

### 8.3 Acceptance Metrics

Report results broken down by index, signal direction, confidence bucket, and market regime:

| Metric Category | Specific Metrics |
|:---|:---|
| **Classification** | Balanced accuracy, per-class precision/recall, F1 |
| **Calibration** | Brier score, reliability diagram (predicted vs actual frequency) |
| **Trading** | Accuracy on trades actually taken + coverage rate |
| **Returns** | Mean/median next-day return conditional on a trade signal |
| **P&L** | Simulated net P&L with conservative slippage (0.5% premium drag) |
| **Risk** | Maximum drawdown, max consecutive losses, Sharpe/Sortino ratio |
| **Stability** | Performance variance across rolling windows |

> [!IMPORTANT]
> The model may be promoted to paper trading **only if** it beats the naive-frequency benchmark out of sample, remains calibrated, and delivers an economically meaningful result after costs.

---

## 9. Prediction Output Schema

Each prediction stored as:

```json
{
  "decision_date": "2026-08-05",
  "decision_time": "15:31:04 IST",
  "trade_date": "2026-08-06",
  "index": "Nifty 50",
  "action": "CALL",
  "p_call": 0.68,
  "p_put": 0.12,
  "p_no_trade": 0.20,
  "p_final": 0.72,
  "posterior_mean": 0.61,
  "posterior_interval": [0.48, 0.73],
  "day_t_direction": "CALL",
  "day_t_return_pct": 0.45,
  "day_t_source": "near_close_ltp",
  "pattern_sequence": ["CALL", "PUT", "CALL", "CALL"],
  "reason_codes": ["TREND_CONTINUATION", "PATTERN_RELIABLE", "VIX_LOW_REGIME"],
  "model_version": "v1.0-logreg-4day",
  "feature_snapshot_hash": "sha256:abc123..."
}
```

---

## 10. Persistence and Audit Design

### 10.1 Database Table: `next_day_options_predictions`

Append-only table in `data/history/core_stocks.db` (local) and Cloud PostgreSQL (production):

```text
id, decision_date, decision_time, trade_date, index_name,
day_t_direction, day_t_return_pct, day_t_source,
pattern_sequence_json, feature_snapshot_json,
p_call, p_put, p_no_trade, p_final,
posterior_mean, posterior_lower, posterior_upper,
action, reason_codes_json, model_version,
actual_open, actual_close, actual_return, actual_class,
created_at, evaluated_at
```

### 10.2 Rules

- **Unique key:** `(decision_date, index_name, model_version)`.
- Save the full input feature snapshot hash and model version with every prediction.
- Update realised outcomes (`actual_*` columns) **only after `t+1` has closed**.
- Do **not** overwrite a previous plan. Corrections create a new version or audit record.
- Mirror to `data/next_day_predictions.csv` for offline analysis.
- Cloud predictions sync to local DB via `services/cloud_sync.py` when laptop is powered on.

---

## 11. Cloud Production Architecture

### 11.1 Cloud Run Endpoint

```text
POST /api/v1/trading/next-day-predict
  Authorization: Bearer <API_KEY>
  Query Params: date (optional, defaults to today)
```

**Responsibilities:**
1. Fetch near-close LTP for all 4 indices at 15:29–15:30 IST.
2. Derive day-`t` direction from `(LTP − Open)`.
3. Load past N days of actual movements from Cloud PostgreSQL or live API.
4. Run ML inference + Bayesian fusion.
5. Persist prediction to Cloud PostgreSQL.
6. Dispatch WhatsApp notification via chADi relay at 15:31 IST.

### 11.2 Cloud Scheduler Configuration

```text
Job Name:    next-day-options-predict
Schedule:    31 10 * * 1-5        # 15:31 IST = 10:01 UTC (adjust for DST)
Target:      POST /api/v1/trading/next-day-predict
Retry:       1 attempt (no retries — stale predictions are worse than none)
```

> [!NOTE]
> The scheduler fires at **10:01 UTC** (15:31 IST). The endpoint fetches prices timestamped at 15:29–15:30 and completes inference within 30 seconds. The WhatsApp notification arrives by **15:31:30 IST**, giving the trader **~8.5 minutes** before options close at 15:40.

### 11.3 WhatsApp Notification Format

```text
📊 Next-Day Options Prediction (T+1)
Decision Date: 2026-08-05 (15:31 IST)
Trade Date: 2026-08-06

Nifty 50:
  Today: CALL (+0.45%) | Pattern: [C,P,C,C]
  Tomorrow: CALL (72% confidence)
  Action: ✅ GO LONG CALL

Bank Nifty:
  Today: PUT (−0.22%) | Pattern: [P,P,C,P]
  Tomorrow: PUT (65% confidence)
  Action: ✅ GO LONG PUT

NSE Midcap:
  Tomorrow: NO_TRADE (51% — below threshold)
  Action: ❌ NO TRADE

SENSEX:
  Today: CALL (+0.38%) | Pattern: [C,C,C,C]
  Tomorrow: PUT (68% confidence)
  Action: ✅ GO LONG PUT — Mean reversion signal
```

---

## 12. Code Layout (Lean Implementation)

```text
services/
  next_day_predictor/
    features.py          # Read SQLite/PostgreSQL history, derive actual Close-Open
                         #   directions, construct point-in-time features,
                         #   build canonical training dataset
    model.py             # Train, calibrate, predict (ML + Bayesian + fusion),
                         #   serialize trained model
    backtest.py          # Walk-forward evaluation engine, metric computation,
                         #   comparative report generation

scripts/
  experiment_next_day_predictor.py    # Local: runs full pipeline
                                     #   (dataset → train → backtest → report)
  generate_next_day_plan.py          # Production: generate t+1 plan at 15:30 IST
                                     #   and dispatch notification

app/api/routers/
  next_day.py            # Cloud Run endpoint: /api/v1/trading/next-day-predict

data/
  next_day_predictions.csv           # Output: backtested and live predictions
```

> [!NOTE]
> This is intentionally lean — 3 service modules, 2 scripts, 1 router, 1 output file. Additional modules (separate Bayes module, test files, model registry) should be introduced only when complexity demands it, not pre-emptively.

---

## 13. Implementation Phases

### Phase A — Dataset Construction & Baselines (Sprint 1: Local Testing)

1. Build the canonical daily dataset from `indices_history.db` using actual Close−Open movements.
2. Derive direction labels for all 500+ trading days across 4 indices.
3. Create the volatility-scaled 3-class target and binary comparison target.
4. Validate dates, duplicate keys, symbol mapping, and continuity.
5. Implement the naive-frequency benchmark (Baseline 0).
6. Produce a data-quality and feature-distribution report.

### Phase B — First Validated Model (Sprint 2: Local Testing)

1. Implement 3/4/5-day feature variants in `features.py`.
2. Run walk-forward logistic regression experiments for all candidates.
3. Add probability calibration (isotonic/Platt).
4. Implement the Bayesian movement pattern posterior with decay.
5. Implement logit-space fusion.
6. Publish out-of-sample comparison report across all candidates.
7. Select the winning configuration.

### Phase C — Cloud Integration & Paper Trading

1. Build the Cloud Run endpoint (`/api/v1/trading/next-day-predict`).
2. Configure Cloud Scheduler for 15:31 IST daily trigger.
3. Implement near-close LTP fetch at 15:29–15:30 IST.
4. Integrate WhatsApp notification dispatch via chADi relay.
5. Run in paper mode for a minimum of 30 trading sessions.
6. Monitor calibration drift, data freshness, realised returns, and operational errors.
7. Sync cloud predictions to local DB via `services/cloud_sync.py`.

### Phase D — Option P&L Extension (Future)

1. Acquire daily historical option-chain data (bid/ask, IV, OI, volume, strike, expiry).
2. Redefine the target as net option P&L.
3. Repeat the complete walk-forward validation process with the new target.
4. Add position sizing based on $p_{\text{final}}$, posterior uncertainty, VIX regime, and contract liquidity.

### Phase E — Algo Prediction Feature Integration (Future)

1. Once 60+ verified live predictions have accumulated, add the pre-market engine's `Signal` and `Confidence` as secondary features.
2. Measure marginal accuracy lift vs actual-movement-only model.
3. If lift is statistically significant, promote the combined model.

---

## 14. Non-Negotiable Guardrails

1. **No look-ahead** in features, labels, scaling, calibration, or threshold selection.
2. **No forced trade:** `NO_TRADE` is a first-class output, not a failure state.
3. **No production position sizing** before paper-trading validation and post-cost analysis.
4. **No claim of option profitability** from index direction alone.
5. **Every live decision** must be reproducible from its saved feature snapshot and model version.
6. **Walk-forward temporal validation only** — random cross-validation is banned.
7. **Train on Close−Open, infer on LTP−Open** — document and monitor the proxy gap.
8. **15:31 IST hard deadline** — if prediction cannot complete by 15:31, emit `NO_TRADE` rather than a late, stale signal.
