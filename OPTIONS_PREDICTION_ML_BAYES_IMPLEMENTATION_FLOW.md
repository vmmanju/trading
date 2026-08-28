# Same-Day (T) Options Prediction: Independent ML + Bayesian Flow

## Scope

This document applies **only** to the same-day (T) prediction calculated at **09:16 AM IST**. It predicts the remaining intraday direction for Nifty 50, Nifty Midcap, Bank Nifty, and SENSEX using the current macro-based feature flow.

It is intentionally independent from the T+1 engine calculated at 03:30 PM. The T+1 engine continues to own its `close - open` feature flow, model code, Bayesian state, trained artifacts, schedules, database records, and evaluation results. This T engine must not import, tune against, or overwrite them.

## Current T-engine audit

The T engine currently computes a CALL/PUT score with index-specific tail ranges and fixed call/put weights. Its live inputs are:

| Input | Availability at 09:16 AM IST |
|---|---|
| NASDAQ overnight return | prior completed US session |
| US 10Y yield change | prior completed US session; inverted sign |
| Brent return | prior completed session; inverted sign |
| Hang Seng opening gap | current HK open versus prior close |
| Geopolitical score | news available before the cutoff |
| FII net flow | latest published flow, normally T-1 |
| Regime change | T-1 domestic regime proxy |
| Domestic context | previous closes/returns and market-closure flags |

Feature selection and the deterministic weights differ by index. The ML replacement must preserve that distinction by training one model per index, rather than treating all indices as interchangeable observations.

The current code is duplicated between `options_trend_daily_prediction.py` and `app/assistant/function_registry.py`; the new T engine should extract the shared snapshot/inference logic into its own package while keeping the existing mathematical calculation as the baseline and failure fallback.

## Prediction definition

At 09:16, the opening price is known. Use it solely as the entry reference for the T engine:

```text
target return_T = (close_T - open_T) / open_T
CALL when target return_T > 0
PUT  when target return_T <= 0
```

The model has exactly two outcome classes: CALL and PUT. Keep the raw close-to-open return as a regression diagnostic. `NO_TRADE` is not a label and is never an ML class; it is a separate execution-policy decision made after CALL/PUT probabilities are produced. Do not use the T+1 engine's close/open data construction, model target, or labels.

## Independence boundary

| Concern | Same-day T engine (new) | Tomorrow T+1 engine (existing) |
|---|---|---|
| Schedule | 09:16 AM IST on T | 03:30 PM IST on T |
| Prediction horizon | 09:16 AM–market close on T | T+1 session |
| Features | timestamped overnight macro, current HSI gap, news/FII/regime and T-1 domestic data; T open only as permitted at 09:16 | existing close–open flow |
| Package | `services/same_day_options_predictor/` | `services/next_day_predictor/` |
| Artifacts/state | `data/model_cache/same_day_*` with its own version namespace | existing next-day cache namespace |
| Tables/rows | `engine_name = same_day_t` | `engine_name = next_day_t1` |
| Training/evaluation | same-day T point-in-time snapshots and labels | existing T+1 dataset and backtest |

Only generic utilities such as database-session helpers, date/calendar utilities, and shared serialization may be common. There must be no shared fitted estimator, Bayesian posterior, feature-builder, target builder, model-run ID, or promotion decision.

## Point-in-time snapshot contract

Create a snapshot before scoring, keyed by `(trade_date, index_name, feature_cutoff_ist, engine_name)`. Each field stores value, source timestamp, availability status, and missingness flag.

```mermaid
flowchart TD
    A["09:16 IST T scheduler"] --> B["Collect macro / news / FII / regime / T-1 domestic data"]
    B --> C["Validate source timestamp, calendar, freshness and schema"]
    C --> D["Persist immutable T feature snapshot"]
    D --> E["Index-specific ML probability model"]
    D --> F["Index-specific Beta reliability posterior"]
    D --> G["Existing mathematical baseline"]
    E & F & G --> H["Fuse probabilities + uncertainty policy"]
    H --> I{"Eligible trade?"}
    I -- Yes --> J["CALL or PUT"]
    I -- No --> K["NO_TRADE with reason"]
    J & K --> L["Lock T prediction in cache / DB"]
    L --> M["Post-close label T outcome"]
    M --> N["Update T-only Bayesian state and monitoring"]
```

Rules:

1. No post-09:16 value can be a feature: no T high/low/close, realised intraday VIX, later news, revised FII records, or later HSI movement.
2. T open may be included only with a recorded timestamp no later than 09:16; it must be excluded from a strict pre-open comparison model.
3. Convert a missing news feed to `news_score = null`, `news_available = 0`, and article/source counts of zero—never to a bullish default.
4. Historical rows must be reconstructed from archived snapshots or timestamped history; fetching current data cannot recreate a past 09:16 snapshot.
5. Market holidays/stale feeds are explicit features and gates, never silently substituted values.

## T-only model design

### 1. Deterministic baseline

Extract the current per-index tail scoring into `services/same_day_options_predictor/baseline.py`. It returns call/put score, margin, factor contributions, parameter version, and fallback action. The fixed-weight result is retained for challenger comparison and availability protection.

### 2. Calibrated binary ML classifier

Train a separate regularised binary logistic-regression model for each index:

```text
P_ml = [P(CALL), P(PUT)]
```

Use median imputation plus explicit missingness flags, robust/standard scaling, and time-series probability calibration. Candidate feature set is exactly the T snapshot contract, including each index's applicable macro inputs, baseline factor contributions, regime flags, and recorded source-quality flags. Logistic regression is the initial production candidate due to limited sample sizes and clear coefficients. A shallow gradient booster can be a challenger only after walk-forward comparison.

### 3. Bayesian directional posterior

The Bayesian component independently estimates CALL probability in the current same-day context; it is not shared with T+1. Maintain decayed CALL/PUT outcome counts by a compact T-specific key:

```text
key = (index, volatility_regime, baseline_direction, macro_agreement_bucket)
p_bayes_call,key ~ Beta(alpha0 + discounted_CALL_outcomes,
                         beta0 + discounted_PUT_outcomes)
```

Return `p_bayes_call`, its 95% credible interval, and effective sample size. Sparse keys shrink to the prior. Tune prior strength and decay only inside earlier walk-forward folds.

### 4. Probability fusion and execution policy

Fuse the ML and Bayesian directional probabilities:

```text
p_ml_dir_call = p_ml_call / (p_ml_call + p_ml_put)
p_final_call = sigmoid(w × logit(p_ml_dir_call)
                       + (1-w) × logit(p_bayes_call))
p_final_put  = 1 - p_final_call
```

`w` is selected separately for each index from historical T validation folds. Do not hard-code the T+1 engine's fusion weight.

First set the model direction to CALL if `p_final_call > 0.5`; otherwise set it to PUT. `NO_TRADE` is then triggered only by the existing risk/execution gates, not by a third classifier probability:

1. model confidence (`max(p_final_call, p_final_put)`) is below the applicable confidence threshold;
2. India VIX at the 09:16 decision point breaches the existing VIX risk rule or is unavailable/stale when the rule requires it;
3. the 09:16 open / current price is too close to, beyond, or invalidates the same-day support/resistance configuration for the model direction;
4. posterior interval width or effective sample size fails the confidence-quality limit;
5. forecast edge does not exceed estimated same-day option transaction costs/slippage; or
6. a critical source is stale or invalid.

Otherwise return `NO_TRADE` and a code such as `LOW_CONFIDENCE`, `VIX_RISK`, `SUPPORT_RESISTANCE_BLOCK`, `WIDE_POSTERIOR`, `STALE_SOURCE`, or `NEGATIVE_NET_EDGE`. Persist the underlying CALL/PUT direction and probability even when a no-trade gate blocks execution.

## Persistence and serving

Add T-specific ledger records rather than writing ML data into the T+1 stores:

| Store | Essential fields |
|---|---|
| `options_feature_snapshots` | engine name, trade date, index, 09:16 cutoff, raw/derived features, timestamps, validity flags, snapshot hash |
| `options_model_runs` | engine name, model version, train/validation dates, data/code hashes, parameters, calibration results, approval status |
| `options_prediction_runs` | engine name, snapshot/model IDs, baseline/ML/Bayesian/final probabilities, interval, action, decision reasons |
| `options_prediction_accuracy` | engine name/run ID, T open/high/low/close, target return, actual class, net-of-cost outcome |

Keep `OptionsPrediction` as the user-facing same-day cache, with a versioned JSON envelope that includes `engine_name: same_day_t`. It must retain the existing fast after-hours cache behavior and must not alter T+1 cached responses.

## Time-series validation and rollout

```mermaid
flowchart LR
    A["Freeze 09:16 T snapshots"] --> B["Expanding walk-forward folds by index"]
    B --> C["Fit transforms / ML / calibration on prior folds only"]
    C --> D["Score chronological validation fold"]
    D --> E["Update T-only posterior after T close"]
    E --> F["Compare baseline, ML, Bayes, fused"]
    F --> G{"Cost-aware champion gates pass?"}
    G -- Yes --> H["T-only shadow mode, then approval"]
    G -- No --> I["Keep T mathematical baseline"]
```

Measure coverage, directional and balanced accuracy, CALL/PUT precision, Brier score, log loss, expected calibration error, net return after conservative costs, drawdown, turnover, and bootstrap confidence intervals. Compare each candidate with the mathematical T baseline on identical dates and trade rules. A final untouched holdout and several weeks of T-only shadow operation are mandatory before serving the challenger.

## Implementation sequence

1. Extract the existing 09:16 T feature collection and mathematical scorer into `services/same_day_options_predictor/`; add baseline parity tests for all four indices.
2. Build the T-only immutable snapshot and outcome ledger, including migrations and source/freshness metadata.
3. Build the historical 09:16 reconstruction and same-day `close_T - open_T` labels, with leakage tests.
4. Implement per-index calibrated binary CALL/PUT logistic regression and expanding-window backtests.
5. Add the independent decayed-Beta reliability state, fusion policy, and `NO_TRADE` gates driven by confidence, India VIX, and same-day support/resistance.
6. Persist both baseline and challenger T predictions in shadow mode; serve baseline until explicit T-model promotion.
7. Monitor T-specific source freshness, drift, calibration, and net performance; roll back only the T engine on failure.

## Acceptance criteria

- T and T+1 execute independently on their stated schedules and do not share model code, data rows, artifacts, posterior state, caches, or promotion gates.
- Each same-day result can reproduce its exact 09:16 feature snapshot, model version, posterior, baseline comparison, and decision.
- Tests demonstrate no value from after 09:16 reaches T training or inference.
- Nifty 50, Nifty Midcap, Bank Nifty, and SENSEX each have distinct feature/model configuration and evaluation reports.
- Missing/stale critical data returns safe baseline or `NO_TRADE`, never fabricated evidence.
- The existing T+1 ML/Bayesian engine remains behaviourally unchanged.
