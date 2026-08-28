---
name: Options Trend Prediction Algorithm
description: Comprehensive reference for the Options Trend algorithm, empirical 100-day tail-analysis parameters, global macro factor computations, and operational pre-market pipelines.
---

# Options Trend Prediction Algorithm

This skill encapsulates the mathematical formulas, hardcoded coefficients, data pipelines, and operational guardrails for the **Options Trend Prediction Engine** in the AI Stock Engine. It serves as the single source of truth for agents to understand, maintain, debug, and recalibrate pre-market directional predictions for Indian derivative indices.

---

## 1. Engine Objective

The Options Trend model generates **directional signals (CALL or PUT)** for the current trading day's NSE session before the market opens. It supports three major derivative contracts:
- **NSE 50 (Nifty 50)**
- **NSE Midcap 50**
- **Bank Nifty (NSE Bank)**

**Execution Window:** Weekdays, **7:00 AM – 9:15 AM IST** (pre-market). Outside this window, cached results from local CSV or the database are returned to lock in predictions for the trading day.

---

## 2. Architecture & Data Flow

```mermaid
flowchart TD
    A["Pre-Market Wakeup<br/>(7:00 - 9:15 AM IST)"] --> B["Fetch Macro Cue Closes<br/>(Yahoo Finance API)"]
    A --> C["Fetch Geopolitical Sentiment<br/>(Google News RSS)"]
    
    B --> D["NASDAQ Overnight (^IXIC)"]
    B --> E["US 10-Yr Yields (^TNX)"]
    B --> F["Brent Crude Oil (BZ=F)"]
    B --> G["Hang Seng Gap (^HSI)"]
    
    C --> H["Iran War Sentiment Count"]
    
    D & E & F & G & H --> I["Compute Shift/Change (x)"]
    I --> J["Linear Tail Scoring Function<br/>(Call/Put mut-exclusive)"]
    
    J --> K["Weight Scoring with Coeffs<br/>(Sum of Coeffs = 1.0)"]
    
    K --> L["Decision Logic:<br/>Total Call vs Total Put"]
    
    L --> M["Signal Output:<br/>CALL, PUT, or UNDECIDED"]
    M --> N["Save to data/daily_predictions.csv<br/>(Local CSV Cache)"]
    M --> O["Upsert to Neon SQL DB<br/>(OptionsPrediction Model)"]
```

---

## 3. Global Macro Factors

The model monitors global cues available *prior* to the 9:15 AM IST NSE opening bell:

| Factor | Ticker / Source | Capture Focus | Shift / Change Formula |
| :--- | :--- | :--- | :--- |
| **NASDAQ Overnight** | `^IXIC` | US growth/tech equity sentiment from previous night | `(close[t-1] - close[t-2]) / close[t-2]` |
| **US Bond Yields** | `^TNX` | Risk-free rate; rising yields are bearish | **Inverted:** `(yield[t-2] - yield[t-1]) / yield[t-1]` |
| **Brent Crude Oil** | `BZ=F` | Energy cost pressures on the Indian trade balance | **Inverted:** `(oil[t-2] - oil[t-1]) / oil[t-1]` |
| **Hang Seng Overnight** | `^HSI` | Asian market sentiment (opens at 6:45 AM IST) | `(HSI_open[today] - HSI_close[yesterday]) / HSI_close[yesterday]` |
| **Iran War Sentiment** | Google News RSS | Geopolitical war risks (Iran/Israel/US) | `sentiment_score[today] - sentiment_score[yesterday]` |
| **Regime Change** | Consumer Discretionary | Consumer Discretionary sector lead ($T-1$) | `(CD_close[t-1] - CD_close[t-2]) / CD_close[t-2]` |

> [!NOTE]
> **Inversion Principle:** For **Yields** and **Oil**, rising values are fundamentally bearish for Indian equities. We **invert** the change formula so that a *positive shift* always reflects a *bullish signal* (yields dropping or oil softening).

### 3.1 Geopolitical Sentiment NLP Pipeline
1. **Query URL:** `https://news.google.com/rss/search?q=Iran+war+OR+Iran+Israel+OR+Iran+conflict`
2. **Date Extraction:** Headlines `<title>` are parsed, and publication dates `<pubDate>` are mapped to calendar days.
3. **Sentiment Classification:** Headlines are scanned for peace-related and violence-related keywords:
   - **Peace Keywords:** `peace`, `ceasefire`, `truce`, `diplomatic`, `de-escalat`, `negotiation`, `dialog`, `calm`, `agreements`, `deal`
   - **Violence Keywords:** `strike`, `attack`, `missile`, `drone`, `war`, `violence`, `conflict`, `clash`, `retaliat`, `death`, `casualties`, `dead`, `bomb`, `blast`, `fire`, `threat`, `escalat`, `military`, `tension`, `fight`
4. **Sentiment Scoring Formula:**
   $$\text{sentiment\_score} = \frac{\text{peace\_count} - \text{violence\_count}}{\text{peace\_count} + \text{violence\_count}}$$
   - Ranges from **-1.0** (pure violence headlines) to **+1.0** (pure peace headlines, or default if no news found).
5. **Sentiment Shift:** $\text{Iran\_shift} = \text{sentiment\_score[today]} - \text{sentiment\_score[yesterday]}$. Negative shift is bearish; positive is bullish.

---

## 4. The Tail-Scoring Function

Each factor's calculated shift $x$ is mapped to a **Call Score** and a **Put Score** using linear interpolation within the historical negative tail boundaries $[a, b]$ derived from 100-day analysis.

Let $m = \frac{a + b}{2}$ be the midpoint of the range.

### 4.1 Call Score (Bullish signal strength)
$$\text{Call Score}(x, a, b) = \text{clamp}\left(0.0, 1.0, \frac{x - m}{b - m}\right)$$
- If $x \ge b$, Call Score = $1.0$
- If $x \le m$, Call Score = $0.0$

### 4.2 Put Score (Bearish signal strength)
$$\text{Put Score}(x, a, b) = \text{clamp}\left(0.0, 1.0, \frac{m - x}{m - a}\right)$$
- If $x \le a$, Put Score = $1.0$
- If $x \ge m$, Put Score = $0.0$

```
Bearish (Put Zone)            Neutral            Bullish (Call Zone)
◄────────────────────────────────┼────────────────────────────────►
a (Lower Tail)               m (Midpoint)             b (Upper Tail)
│          Put Score             │          Call Score            │
│         1.0 ──► 0.0            │         0.0 ──► 1.0            │
```

> [!IMPORTANT]
> The Call Score and Put Score are **mutually exclusive** for a single factor. If $x > m$, Call Score is active and Put Score is $0.0$. If $x < m$, Put Score is active and Call Score is $0.0$.

---

## 5. Model Parameters (Calibrated Coefficients)

These parameters are hardcoded based on 100-day sign-agreement and tail statistical analysis.

### 5.1 NSE 50 (Nifty) Parameters
*Uses all 5 global macro factors.*

| Factor | Neg Range $[a, b]$ | Call Coefficient | Put Coefficient | Primary Impact |
| :--- | :--- | :--- | :--- | :--- |
| **NASDAQ Overnight** | `[-0.0201, +0.0171]` | 0.2941 | 0.2143 | General tech sentiment correlation |
| **US Bond Yields** | `[-0.0251, +0.0226]` | 0.0000 | 0.1429 | Risk-free rate headwinds (Put only) |
| **Crude Oil Price** | `[-0.1024, +0.1156]` | 0.1765 | 0.0714 | Inverted cost shock pressure |
| **Hang Seng Overnight** | `[-0.0197, +0.0132]` | 0.5294 | 0.2143 | Strongest bullish predictor (Call side) |
| **Iran War Sentiment**| `[-1.0000, +2.0000]` | 0.0000 | 0.3571 | Strongest bearish predictor (Put only) |
| **SUM** | | **1.0000** | **1.0000** | Weighted probabilities |

### 5.2 NSE Midcap Parameters
*Drops Iran Sentiment; adds domestic Prev Close Change.*

| Factor | Neg Range $[a, b]$ | Call Coefficient | Put Coefficient | Primary Impact |
| :--- | :--- | :--- | :--- | :--- |
| **NASDAQ Overnight** | `[-0.0201, +0.0218]` | 0.2000 | 0.1579 | US sentiment pass-through |
| **US Bond Yields** | `[-0.0251, +0.0226]` | 0.0000 | 0.1053 | Bond pressure |
| **Crude Oil Price** | `[-0.0784, +0.1156]` | 0.2000 | 0.2105 | Elevated oil sensitivity for midcaps |
| **Hang Seng Overnight** | `[-0.0100, +0.0146]` | 0.4000 | 0.5263 | Dominant Asian overnight direction |
| **Prev Close Change** | `[-0.0326, +0.0172]` | 0.2000 | 0.0000 | Domestic momentum (Call only) |
| **SUM** | | **1.0000** | **1.0000** | Weighted probabilities |

### 5.3 Bank Nifty Parameters
*Optimized for interest-rate & financial system indicators. Drops Iran Sentiment and Prev Close Change due to lack of sign-agreement in tail analysis.*

| Factor | Neg Range $[a, b]$ | Call Coefficient | Put Coefficient | Primary Impact |
| :--- | :--- | :--- | :--- | :--- |
| **NASDAQ Overnight** | `[-0.0151, +0.0171]` | 0.2381 | 0.5333 | Dominant bearish trigger (Put side) |
| **US Bond Yields** | `[-0.0215, +0.0226]` | 0.0000 | 0.2000 | Inverted rate correlation (Put only) |
| **Crude Oil Price** | `[-0.1024, +0.1156]` | 0.1429 | 0.0667 | Currency/inflation pressure |
| **Hang Seng Overnight** | `[-0.0197, +0.0087]` | 0.6190 | 0.2000 | Dominant bullish trigger (Call side) |
| **SUM** | | **1.0000** | **1.0000** | Weighted probabilities |

---

## 6. Decision & Confidence Logic

1. **Sum Contributions:**
   $$\text{Total Call} = \sum (\text{Call Coeff}_f \times \text{Call Score}_f)$$
   $$\text{Total Put} = \sum (\text{Put Coeff}_f \times \text{Put Score}_f)$$

2. **Signal Assignment:**
   - **CALL (UP):** $\text{Total Call} > \text{Total Put}$
   - **PUT (DOWN):** $\text{Total Put} > \text{Total Call}$
   - **UNDECIDED:** $\text{Total Call} == \text{Total Put}$

3. **Confidence Level Assignment (Based on Prediction Margin):**
   $$\text{Margin} = |\text{Total Call} - \text{Total Put}|$$
   - **HIGH Confidence:** $\text{Margin} \ge 0.15$
   - **MEDIUM Confidence:** $0.05 \le \text{Margin} < 0.15$
   - **LOW Confidence:** $\text{Margin} < 0.05$

---

## 7. Worked Example (Step-by-Step)

Assume the following shifts ($x$) are calculated for Nifty factors:
- NASDAQ: $+0.0009$
- US Bond Yields (Inverted): $-0.0031$
- Brent Crude (Inverted): $+0.0238$
- Hang Seng: $+0.0101$
- Iran Sentiment: $-0.1000$

### 7.1 Linear Score Calculation for Hang Seng Overnight ($x = +0.0101$)
- **Range:** $a = -0.0197$, $b = +0.0132$.
- **Midpoint:** $m = \frac{-0.0197 + 0.0132}{2} = -0.00325$.
- Since $x = 0.0101 > m$, **Call Score** is active:
  $$\text{Call Score} = \frac{0.0101 - (-0.00325)}{0.0132 - (-0.00325)} = \frac{0.01335}{0.01645} \approx 0.8115$$
  $$\text{Put Score} = 0.0000$$
- **Weighted Contribution:**
  $$\text{Call Contrib} = 0.5294 \times 0.8115 \approx 0.4296$$

### 7.2 Total Aggregation
Performing this calculation across all 5 factors yields:
- **Total Call Score:** $0.4934$
- **Total Put Score:** $0.1536$
- **Decision:** **CALL (UP)**
- **Margin:** $0.4934 - 0.1536 = 0.3398$
- **Confidence:** **HIGH** ($\ge 0.15$)

---

## 8. Integration Points

1. **Local Daily CLI:** `options_trend_daily_prediction.py` runs as a cron job or manual command to calculate and append predictions to the local CSV.
2. **Web App Intent Parser:** `app/assistant/intent_parser.py` maps queries like *"options prediction"* or *"predict nifty direction"* to the prediction pipeline.
3. **Web App Function Registry:** `app/assistant/function_registry.py` runs `get_options_prediction()` which executes live fetches when inside the pre-market window.
4. **Database Storage:** `app/models.py` defines the `OptionsPrediction` table.
5. **Web App Response Generator:** `app/assistant/response_generator.py` formats predictions into beautiful markdown cards and tables.

---

## 9. Developer Operations & Troubleshooting

### 9.1 Time Guard Override
By default, live data calculation is locked outside the pre-market window to prevent volatile or stale data errors.
- **Local CLI:** Bypass using `--force`.
  ```bash
  python options_trend_daily_prediction.py --force
  ```
- **Web App (Local/Prod):** Bypass by setting the environment variable:
  ```bash
  # In PowerShell/Terminal:
  $env:MOCK_IN_WINDOW="True"
  ```

### 9.2 Inspecting Caches
- **Local CSV Cache:** Inspect `data/daily_predictions.csv` which contains chronological historical daily records.
- **Neon Database Cache:** Check database records:
  ```sql
  SELECT predicted_date, current_ist, nse50_json, midcap_json, banknifty_json FROM options_predictions ORDER BY predicted_date DESC LIMIT 5;
  ```

### 9.3 Rekeying/Recalibrating Coefficients
If market regimes shift significantly, parameters must be recalibrated by:
1. Running the sign-agreement correlations on a fresh 100-day window (historical tail analysis).
2. Updating the hardcoded dictionaries (`NSE50_HARDCODED`, `NSEMIDCAP_HARDCODED`, `BANKNIFTY_HARDCODED`) in:
   - `options_trend_daily_prediction.py`
   - `app/assistant/function_registry.py`
3. Running verification tests to ensure the scoring clamps and boundaries behave properly.
