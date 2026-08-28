# Trading Platform — Architectural Redesign Plan

> **Origin**: Rewrite of `portfolio_analyzer` (audit score **68/100**)  
> **Target**: Clean-slate project `trading` at `G:\My Drive\ai_guild\trading`  
> **Goal**: Address every audit finding while preserving 100% of existing functionality  
> **Date**: 2026-08-06

---

## Executive Summary

The existing `portfolio_analyzer` codebase delivers a powerful quantitative platform — multi-factor stock scoring, portfolio construction, pre-market options prediction, algorithmic trade execution, and an NLP assistant — but suffers from **monolithic files** (12 files >1,000 lines), **hardcoded secrets**, **parameter duplication**, **script sprawl**, and **missing CI/CD & linting**. The architecture audit scored **0/100**.

This plan redesigns the system as a properly layered, modular Python application with:
- No file exceeding ~400 lines
- Zero hardcoded secrets
- Centralized configuration & model parameters
- Full CI/CD, linting, and test harness
- Clear domain boundaries and dependency injection

---

## Table of Contents

1. [Audit Findings & How Each Is Addressed](#1-audit-findings--how-each-is-addressed)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Project Directory Structure](#3-project-directory-structure)
4. [Module Breakdown & Responsibilities](#4-module-breakdown--responsibilities)
5. [Data Layer Redesign](#5-data-layer-redesign)
6. [Configuration & Secrets Management](#6-configuration--secrets-management)
7. [Options Trading Engine Refactor](#7-options-trading-engine-refactor)
8. [AI Assistant Refactor](#8-ai-assistant-refactor)
9. [Dashboard Refactor](#9-dashboard-refactor)
10. [Scripts & CLI Organization](#10-scripts--cli-organization)
11. [Testing Strategy](#11-testing-strategy)
12. [CI/CD & DevOps](#12-cicd--devops)
13. [Migration Mapping](#13-migration-mapping)
14. [Implementation Phases](#14-implementation-phases)

---

## 1. Audit Findings & How Each Is Addressed

| Audit Finding | Severity | Score | Root Cause | Solution in `trading` |
|:---|:---:|:---:|:---|:---|
| **Monolithic Files** (12 files >1K lines) | MEDIUM | Arch 0/100 | No module boundaries; all logic in single files | Domain-driven modules, max ~400 lines/file |
| **Hardcoded Secrets** (5 instances) | HIGH | Sec 60/100 | Test files contain real tokens/passwords | `.env` + `pydantic-settings` + Secret Manager; `.pre-commit` secret scanner |
| **Missing CI/CD** | MEDIUM | Harness 60/100 | No pipeline config | GitHub Actions workflow + Cloud Build |
| **Missing Test Config** | MEDIUM | Harness 60/100 | No `pytest.ini` or equivalent | `pyproject.toml` with `[tool.pytest]` section |
| **Missing Code Formatters** | LOW | Read 60/100 | No linting/formatting config | `ruff` (lint+format), `mypy`, `pre-commit` hooks |
| Duplicated Model Parameters | — | — | Tail params copy-pasted across 3+ files | Single `config/model_params.py` source of truth |
| Script Sprawl (100+ flat scripts) | — | — | No organization in `scripts/` | CLI via `typer` with grouped subcommands |
| Data Asset Fragmentation | — | — | State scattered across DB, CSV, JSON files | Unified data layer with repository pattern |

---

## 2. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        PRESENTATION LAYER                          │
│  ┌─────────────────┐  ┌──────────────────┐  ┌───────────────────┐  │
│  │ Streamlit UI    │  │ FastAPI REST API  │  │ CLI (typer)       │  │
│  │ (dashboard/)    │  │ (api/)           │  │ (cli/)            │  │
│  └────────┬────────┘  └────────┬─────────┘  └────────┬──────────┘  │
└───────────┼────────────────────┼──────────────────────┼────────────┘
            │                    │                      │
            ▼                    ▼                      ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        APPLICATION LAYER                           │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐    │
│  │ Assistant     │  │ Portfolio    │  │ Options Trading        │    │
│  │ Orchestrator  │  │ Orchestrator │  │ Orchestrator           │    │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬─────────────┘    │
└─────────┼─────────────────┼─────────────────────┼──────────────────┘
          │                 │                     │
          ▼                 ▼                     ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         DOMAIN / SERVICES LAYER                    │
│                                                                     │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────────┐   │
│  │ Factors    │ │ Portfolio  │ │ Risk       │ │ Options        │   │
│  │ Engine     │ │ Engine     │ │ Engine     │ │ Engine         │   │
│  └────────────┘ └────────────┘ └────────────┘ └────────────────┘   │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────────┐   │
│  │ Backtest   │ │ Governance │ │ Error      │ │ Prediction     │   │
│  │ Engine     │ │ Engine     │ │ Model      │ │ Engine         │   │
│  └────────────┘ └────────────┘ └────────────┘ └────────────────┘   │
│  ┌────────────┐ ┌────────────┐                                     │
│  │ Stop-Loss  │ │ Auto-N     │                                     │
│  │ Engine     │ │ Selector   │                                     │
│  └────────────┘ └────────────┘                                     │
└────────────────────────────┬────────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      INFRASTRUCTURE LAYER                          │
│  ┌────────────────┐  ┌──────────────┐  ┌────────────────────────┐  │
│  │ Database       │  │ External     │  │ Notifications          │  │
│  │ (Repositories) │  │ APIs         │  │ (WhatsApp / Alerts)    │  │
│  └────────────────┘  └──────────────┘  └────────────────────────┘  │
│  ┌────────────────┐  ┌──────────────┐  ┌────────────────────────┐  │
│  │ Config &       │  │ Logging &    │  │ Caching                │  │
│  │ Secrets        │  │ Monitoring   │  │                        │  │
│  └────────────────┘  └──────────────┘  └────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

### Design Principles

1. **Dependency Rule**: Outer layers depend on inner layers, never the reverse. Services never import from `dashboard/` or `api/`.
2. **Single Responsibility**: Each module has one reason to change. Each file stays under ~400 lines.
3. **Dependency Injection**: Services receive their dependencies (DB sessions, API clients, config) as constructor/function arguments — never global singletons.
4. **Repository Pattern**: All database access goes through typed repository classes, making the data layer swappable (Postgres ↔ SQLite ↔ Mock).
5. **Configuration as Code**: All model parameters, thresholds, and constants live in versioned config files — zero magic numbers in business logic.

---

## 3. Project Directory Structure

```
trading/
├── pyproject.toml                  # Project metadata, dependencies, tool configs
├── Dockerfile                      # Dashboard container
├── Dockerfile.api                  # API container
├── .env.example                    # Template (NO real secrets)
├── .gcloudignore
├── .dockerignore
├── .pre-commit-config.yaml         # Pre-commit hooks (ruff, secret scanner)
├── .github/
│   └── workflows/
│       ├── ci.yml                  # Lint + Test + Type-check
│       └── deploy.yml              # Cloud Run deploy
│
├── src/
│   └── trading/                    # Main Python package
│       ├── __init__.py
│       ├── py.typed                # PEP 561 marker
│       │
│       ├── config/                 # ── CONFIGURATION ──
│       │   ├── __init__.py
│       │   ├── settings.py         # Pydantic Settings (env vars, secrets)
│       │   ├── model_params.py     # Empirical tail params, thresholds (SINGLE SOURCE OF TRUTH)
│       │   ├── constants.py        # Market hours, exchange suffixes, index symbols
│       │   └── logging.py          # Structured logging setup
│       │
│       ├── models/                 # ── ORM & DATA MODELS ──
│       │   ├── __init__.py
│       │   ├── base.py             # Declarative Base, mixins
│       │   ├── stock.py            # Stock, Price, Factor, Score
│       │   ├── portfolio.py        # MonthlyAllocation, PortfolioMetrics
│       │   ├── options.py          # OptionsPrediction, OptionsPredictionAccuracy
│       │   ├── trading.py          # OptionsTraderState, OptionsTraderHistory
│       │   └── fundamental.py      # Fundamental (quarterly ratios)
│       │
│       ├── db/                     # ── DATABASE INFRASTRUCTURE ──
│       │   ├── __init__.py
│       │   ├── engine.py           # Engine factory (Postgres → SQLite fallback)
│       │   ├── session.py          # Session factory, context manager
│       │   └── repositories/       # Repository pattern
│       │       ├── __init__.py
│       │       ├── base.py         # Generic CRUD base repository
│       │       ├── stock_repo.py   # StockRepository
│       │       ├── price_repo.py   # PriceRepository
│       │       ├── score_repo.py   # ScoreRepository
│       │       ├── portfolio_repo.py
│       │       ├── options_repo.py
│       │       └── trade_repo.py
│       │
│       ├── services/               # ── DOMAIN SERVICES (PURE LOGIC) ──
│       │   ├── __init__.py
│       │   │
│       │   ├── factors/            # Multi-Factor Scoring
│       │   │   ├── __init__.py
│       │   │   ├── engine.py       # FactorEngine orchestrator
│       │   │   ├── value.py        # Value factor computation
│       │   │   ├── momentum.py     # Momentum factor computation
│       │   │   ├── quality.py      # Quality factor computation
│       │   │   └── volatility.py   # Low-volatility factor computation
│       │   │
│       │   ├── portfolio/          # Portfolio Construction
│       │   │   ├── __init__.py
│       │   │   ├── engine.py       # PortfolioEngine (strategy dispatch)
│       │   │   ├── strategies.py   # EqualWeight, InverseVol, AutoHybrid
│       │   │   ├── optimizer.py    # SLSQP mean-variance optimizer
│       │   │   ├── rebalance.py    # Rebalance guard & state management
│       │   │   └── auto_n.py       # Automatic N-selection (N*)
│       │   │
│       │   ├── risk/               # Risk & Estimation
│       │   │   ├── __init__.py
│       │   │   ├── return_estimator.py   # James-Stein shrinkage
│       │   │   ├── covariance.py         # Ledoit-Wolf shrinkage
│       │   │   ├── stop_loss.py          # Stop-loss scoring engine
│       │   │   └── governance.py         # Model governance framework
│       │   │
│       │   ├── backtest/           # Backtesting
│       │   │   ├── __init__.py
│       │   │   ├── engine.py       # BacktestEngine
│       │   │   ├── metrics.py      # CAGR, Sharpe, drawdown, stability
│       │   │   └── error_model.py  # OLS error-coefficient correction
│       │   │
│       │   ├── options/            # Options Prediction & Trading
│       │   │   ├── __init__.py
│       │   │   ├── trend_engine.py       # Pre-market direction engine
│       │   │   ├── signal_factors.py     # 6 overnight cue evaluators
│       │   │   ├── black_scholes.py      # BS pricing & Greeks
│       │   │   ├── strike_selector.py    # ATM/OTM strike selection
│       │   │   ├── next_day_predictor.py # T+1 ML + Bayesian hybrid
│       │   │   └── accuracy_tracker.py   # Rolling accuracy computation
│       │   │
│       │   ├── scoring/            # Composite Scoring
│       │   │   ├── __init__.py
│       │   │   └── composite.py    # Weighted composite rank aggregation
│       │   │
│       │   └── data/               # Data Fetching & Enrichment
│       │       ├── __init__.py
│       │       ├── fetcher.py      # yfinance OHLCV fetcher
│       │       ├── fundamentals.py # Quarterly metric scraper (Finology/Screener fallback)
│       │       ├── news.py         # Google News RSS sentiment parser
│       │       └── fii_flows.py    # FII net flow data
│       │
│       ├── integrations/           # ── EXTERNAL API CLIENTS ──
│       │   ├── __init__.py
│       │   ├── hdfc/               # HDFC Securities OpenAPI
│       │   │   ├── __init__.py
│       │   │   ├── client.py       # HTTP client, auth, session management
│       │   │   ├── orders.py       # Order placement, modification, cancellation
│       │   │   └── market_data.py  # Option chain, LTP fetching
│       │   ├── gemini/             # Google Gemini LLM
│       │   │   ├── __init__.py
│       │   │   └── client.py       # Gemini API wrapper
│       │   └── notifications/      # Notification Channels
│       │       ├── __init__.py
│       │       └── whatsapp.py     # chADi WhatsApp gateway
│       │
│       ├── assistant/              # ── AI ASSISTANT ──
│       │   ├── __init__.py
│       │   ├── orchestrator.py     # Main assistant pipeline coordinator
│       │   ├── intent/             # Intent Parsing (split from 1,167-line file)
│       │   │   ├── __init__.py
│       │   │   ├── parser.py       # Stage 1: intent extraction
│       │   │   ├── classifier.py   # Stage 2: engine selection
│       │   │   └── entities.py     # Named entity / symbol extraction
│       │   ├── functions/          # Function Registry (split from 2,395-line file)
│       │   │   ├── __init__.py
│       │   │   ├── registry.py     # Central dispatch table
│       │   │   ├── stock_funcs.py  # Stock-related query handlers
│       │   │   ├── portfolio_funcs.py  # Portfolio query handlers
│       │   │   ├── options_funcs.py    # Options query handlers
│       │   │   └── risk_funcs.py       # Risk/governance query handlers
│       │   ├── symbols.py          # Symbol resolver (DB lookup + fuzzy match)
│       │   └── response.py         # Stage 3: Markdown response formatter
│       │
│       ├── api/                    # ── FASTAPI WEB API ──
│       │   ├── __init__.py
│       │   ├── app.py              # FastAPI app factory
│       │   ├── deps.py             # Dependency injection (DB session, config)
│       │   ├── middleware.py       # CORS, auth, error handling
│       │   └── routers/
│       │       ├── __init__.py
│       │       ├── health.py       # Health check endpoints
│       │       ├── stocks.py       # Stock data endpoints
│       │       ├── portfolio.py    # Portfolio endpoints
│       │       ├── options.py      # Options prediction endpoints
│       │       ├── assistant.py    # Assistant chat endpoints
│       │       └── trading.py      # Trade execution endpoints
│       │
│       └── dashboard/              # ── STREAMLIT UI ──
│           ├── __init__.py
│           ├── app.py              # Main Streamlit entry point & nav
│           ├── state.py            # Session state management
│           ├── components/         # Reusable UI components
│           │   ├── __init__.py
│           │   ├── sidebar.py      # Sidebar filters & controls
│           │   ├── charts.py       # Plotly chart builders
│           │   ├── tables.py       # Styled dataframe renderers
│           │   └── cards.py        # Metric cards, KPI tiles
│           └── pages/              # Page modules (split from 2,818-line run.py)
│               ├── __init__.py
│               ├── overview.py     # Portfolio overview & summary
│               ├── analysis.py     # Factor analysis & scoring
│               ├── backtest.py     # Backtest results & charts
│               ├── options.py      # Options prediction dashboard
│               ├── risk.py         # Risk metrics & stop-loss
│               ├── assistant.py    # AI assistant chat UI
│               └── settings.py     # Configuration & preferences
│
├── cli/                            # ── CLI ENTRY POINT ──
│   ├── __init__.py
│   └── main.py                     # Typer CLI app with subcommand groups
│
├── tests/                          # ── TEST SUITE ──
│   ├── conftest.py                 # Shared fixtures, test DB, mock factories
│   ├── unit/
│   │   ├── services/
│   │   │   ├── test_factor_engine.py
│   │   │   ├── test_portfolio_engine.py
│   │   │   ├── test_risk_estimators.py
│   │   │   ├── test_stop_loss.py
│   │   │   ├── test_governance.py
│   │   │   ├── test_error_model.py
│   │   │   ├── test_backtest.py
│   │   │   ├── test_options_trend.py
│   │   │   ├── test_black_scholes.py
│   │   │   └── test_auto_n.py
│   │   ├── assistant/
│   │   │   ├── test_intent_parser.py
│   │   │   ├── test_function_registry.py
│   │   │   └── test_symbol_resolver.py
│   │   └── integrations/
│   │       ├── test_hdfc_client.py
│   │       └── test_whatsapp.py
│   ├── integration/
│   │   ├── test_db_repositories.py
│   │   ├── test_api_endpoints.py
│   │   └── test_order_execution.py
│   └── e2e/
│       ├── test_full_pipeline.py
│       └── test_trading_flow.py
│
├── migrations/                     # ── DB MIGRATIONS ──
│   └── (alembic or manual scripts)
│
├── deploy/                         # ── DEPLOYMENT CONFIGS ──
│   ├── service.yaml                # Cloud Run Knative spec
│   ├── cloudbuild.yaml             # Cloud Build pipeline
│   ├── cloudbuild-api.yaml         # API-specific build
│   └── scheduler/
│       └── deploy_scheduler.ps1    # Cloud Scheduler jobs
│
├── data/                           # ── LOCAL DATA (gitignored) ──
│   └── .gitkeep
│
├── docs/                           # ── DOCUMENTATION ──
│   ├── FUNCTIONAL_DOCUMENTATION.md
│   ├── OPTIONS_PREDICTOR_DESIGN.md
│   ├── LESSONS_LEARNED.md
│   └── API_REFERENCE.md
│
└── .agents/                        # ── AI AGENT CONFIG ──
    ├── AGENTS.md
    └── skills/
        └── (migrated skills)
```

---

## 4. Module Breakdown & Responsibilities

### How Monolithic Files Get Split

#### `dashboard/run.py` (2,818 lines) → 10 files

| New File | Lines (est.) | Responsibility |
|:---|:---:|:---|
| `dashboard/app.py` | ~80 | Entry point, page routing, global layout |
| `dashboard/state.py` | ~100 | Session state init, cache, refresh logic |
| `dashboard/components/sidebar.py` | ~150 | Date pickers, stock filters, strategy selector |
| `dashboard/components/charts.py` | ~200 | All Plotly figure builders |
| `dashboard/components/tables.py` | ~100 | Styled dataframe formatting |
| `dashboard/components/cards.py` | ~80 | KPI metric tiles |
| `dashboard/pages/overview.py` | ~300 | Main dashboard page |
| `dashboard/pages/analysis.py` | ~250 | Factor scoring page |
| `dashboard/pages/backtest.py` | ~300 | Backtest visualization |
| `dashboard/pages/options.py` | ~300 | Options prediction UI |

---

#### `app/assistant/function_registry.py` (2,395 lines) → 5 files

| New File | Lines (est.) | Responsibility |
|:---|:---:|:---|
| `assistant/functions/registry.py` | ~100 | Central dispatch dict mapping intent→handler |
| `assistant/functions/stock_funcs.py` | ~300 | `get_stock_summary`, `get_stock_comparison`, etc. |
| `assistant/functions/portfolio_funcs.py` | ~300 | `get_portfolio_metrics`, `get_allocation`, etc. |
| `assistant/functions/options_funcs.py` | ~250 | `get_prediction`, `get_accuracy`, etc. |
| `assistant/functions/risk_funcs.py` | ~250 | `get_stop_loss`, `get_governance_report`, etc. |

---

#### `app/assistant/intent_parser.py` (1,167 lines) → 3 files

| New File | Lines (est.) | Responsibility |
|:---|:---:|:---|
| `assistant/intent/parser.py` | ~250 | Stage 1: regex + rule-based intent extraction |
| `assistant/intent/classifier.py` | ~200 | Stage 2: engine selection & parameter binding |
| `assistant/intent/entities.py` | ~150 | Named entity recognition & slot filling |

---

#### `scripts/algo_trader.py` (2,078 lines) → 7 files

| New File | Lines (est.) | Responsibility |
|:---|:---:|:---|
| `services/options/trend_engine.py` | ~250 | Pre-market direction scoring orchestrator |
| `services/options/signal_factors.py` | ~300 | 6 overnight cue evaluators (NASDAQ, Crude, HSI, TNX, FII, Geo) |
| `services/options/black_scholes.py` | ~150 | BS pricing, Greeks, IV computation |
| `services/options/strike_selector.py` | ~150 | ATM/OTM strike selection logic |
| `integrations/hdfc/orders.py` | ~200 | Order placement, position tracking |
| `integrations/hdfc/market_data.py` | ~150 | Option chain, LTP polling |
| `config/model_params.py` | ~200 | All empirical tail parameters (SINGLE SOURCE) |

---

#### `services/error_model.py` (1,234 lines) → 3 files

| New File | Lines (est.) | Responsibility |
|:---|:---:|:---|
| `services/backtest/error_model.py` | ~350 | OLS regression, coefficient estimation |
| `services/backtest/metrics.py` | ~250 | CAGR, Sharpe, max drawdown, stability |
| `services/backtest/engine.py` | ~300 | Walk-forward backtesting orchestrator |

---

#### `options_trend_daily_prediction.py` (1,223 lines) → absorbed into `services/options/` + `config/model_params.py`

All logic migrates into the options service modules above. The standalone script becomes a CLI command (`cli/main.py predict`).

---

## 5. Data Layer Redesign

### Repository Pattern

```python
# src/trading/db/repositories/base.py
class BaseRepository(Generic[T]):
    """Generic CRUD operations for any ORM model."""
    
    def __init__(self, session: Session, model: type[T]):
        self.session = session
        self.model = model
    
    def get_by_id(self, id: int) -> T | None: ...
    def get_all(self, **filters) -> list[T]: ...
    def create(self, **kwargs) -> T: ...
    def bulk_upsert(self, records: list[dict]) -> int: ...
```

```python
# src/trading/db/repositories/price_repo.py
class PriceRepository(BaseRepository[Price]):
    """Point-in-time price queries with look-ahead bias protection."""
    
    def get_prices_as_of(self, stock_id: int, as_of: date, lookback_days: int) -> list[Price]:
        """Strictly filters price_date <= as_of."""
        ...
    
    def get_returns_matrix(self, stock_ids: list[int], start: date, end: date) -> pd.DataFrame:
        """Pivoted returns matrix for covariance estimation."""
        ...
```

### Database Fallback (preserved)

```python
# src/trading/db/engine.py
def create_engine(settings: Settings) -> Engine:
    """Try Postgres (Neon), fall back to SQLite."""
    try:
        engine = sa.create_engine(settings.database_url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
        logger.info("Connected to PostgreSQL")
        return engine
    except Exception:
        logger.warning("PostgreSQL unavailable, falling back to SQLite")
        return sa.create_engine(f"sqlite:///{settings.sqlite_path}")
```

---

## 6. Configuration & Secrets Management

### Pydantic Settings (replaces `.env` + `os.getenv()` sprawl)

```python
# src/trading/config/settings.py
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")
    
    # Database
    database_url: str = "sqlite:///data/trading.db"
    sqlite_path: str = "data/history/core_stocks.db"
    
    # API Keys (NEVER hardcoded)
    gemini_api_key: str = ""
    hdfc_api_key: str = ""
    hdfc_api_secret: str = ""
    chadi_api_url: str = ""
    
    # Auth
    auth_cookie_secret: str = ""
    auth_google_client_secret: str = ""
    
    # Feature Flags
    enable_whatsapp_alerts: bool = True
    enable_auto_trading: bool = False
```

### Centralized Model Parameters (eliminates duplication)

```python
# src/trading/config/model_params.py
from dataclasses import dataclass

@dataclass(frozen=True)
class IndexTailParams:
    """Empirical 100-day tail-analysis parameters for an index."""
    name: str
    symbol: str
    call_threshold: float
    put_threshold: float
    neutral_band: float
    decay_factor: float
    volatility_scalar: float

# SINGLE SOURCE OF TRUTH — referenced by trend_engine, algo_trader, and assistant
NIFTY50_PARAMS = IndexTailParams(name="Nifty 50", symbol="^NSEI", ...)
BANKNIFTY_PARAMS = IndexTailParams(name="Bank Nifty", symbol="^NSEBANK", ...)
MIDCAP_PARAMS = IndexTailParams(name="Midcap Nifty", symbol="^NSEMDCP50", ...)
SENSEX_PARAMS = IndexTailParams(name="SENSEX", symbol="^BSESN", ...)

ALL_INDEX_PARAMS = [NIFTY50_PARAMS, BANKNIFTY_PARAMS, MIDCAP_PARAMS, SENSEX_PARAMS]
```

### Pre-Commit Secret Scanner

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.18.0
    hooks:
      - id: gitleaks
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.5.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
```

---

## 7. Options Trading Engine Refactor

### Before (scattered across 3 files, duplicated params)

```
portfolio_analyzer/
├── options_trend_daily_prediction.py   (1,223 lines — standalone script)
├── scripts/algo_trader.py              (2,078 lines — monolith)
└── app/assistant/function_registry.py  (params duplicated here too)
```

### After (focused modules, shared config)

```
trading/src/trading/services/options/
├── trend_engine.py       # Orchestrator: load cues → score → decide → emit signal
├── signal_factors.py     # Individual cue evaluators (pure functions)
├── black_scholes.py      # BS formula, Greeks (pure math)
├── strike_selector.py    # ATM/OTM selection given chain data
├── next_day_predictor.py # T+1 ML + Bayesian hybrid
└── accuracy_tracker.py   # Rolling accuracy against actual outcomes

trading/src/trading/integrations/hdfc/
├── client.py             # Session management, token refresh
├── orders.py             # Place/modify/cancel orders
└── market_data.py        # Option chain, LTP fetch

trading/src/trading/config/
└── model_params.py       # ALL tail params, thresholds — SINGLE FILE
```

### Key Improvement: Signal Factors as Pure Functions

```python
# src/trading/services/options/signal_factors.py
def evaluate_nasdaq_signal(nasdaq_close: float, nasdaq_prev: float) -> SignalScore:
    """Pure function: no side effects, no DB, no API calls."""
    pct_change = (nasdaq_close - nasdaq_prev) / nasdaq_prev
    ...
    return SignalScore(direction="CALL", weight=0.7, confidence=0.85)
```

This makes every signal factor independently testable without mocks.

---

## 8. AI Assistant Refactor

### Before

```
app/assistant/
├── intent_parser.py        (1,167 lines — 3 stages crammed together)
├── function_registry.py    (2,395 lines — giant dict + inline formatting)
├── symbol_resolver.py
├── llm_engine.py
└── response_generator.py
```

### After

```
trading/src/trading/assistant/
├── orchestrator.py          # Pipeline coordinator (parse → resolve → execute → format)
├── intent/
│   ├── parser.py            # Stage 1: regex/rule-based extraction
│   ├── classifier.py        # Stage 2: engine selection + Gemini fallback
│   └── entities.py          # Named entity & slot extraction
├── functions/
│   ├── registry.py          # Thin dispatch: intent_name → handler function
│   ├── stock_funcs.py       # Stock query handlers
│   ├── portfolio_funcs.py   # Portfolio query handlers
│   ├── options_funcs.py     # Options query handlers
│   └── risk_funcs.py        # Risk/governance handlers
├── symbols.py               # Symbol resolver (DB + fuzzy match)
└── response.py              # Markdown response formatter
```

### Key Improvement: Registry as Declarative Mapping

```python
# src/trading/assistant/functions/registry.py
from trading.assistant.functions import stock_funcs, portfolio_funcs, options_funcs, risk_funcs

FUNCTION_REGISTRY: dict[str, Callable] = {
    "stock_summary": stock_funcs.get_stock_summary,
    "stock_comparison": stock_funcs.get_stock_comparison,
    "top_stocks": stock_funcs.get_top_stocks,
    "portfolio_metrics": portfolio_funcs.get_portfolio_metrics,
    "allocation": portfolio_funcs.get_allocation,
    "prediction": options_funcs.get_prediction,
    "stop_loss": risk_funcs.get_stop_loss,
    "governance": risk_funcs.get_governance_report,
    # ... clean, scannable, one line per intent
}
```

---

## 9. Dashboard Refactor

### Before: `dashboard/run.py` — 2,818 lines doing everything

### After: Page-per-file Streamlit multi-page app

```python
# src/trading/dashboard/app.py (~80 lines)
import streamlit as st

st.set_page_config(page_title="AI Stock Engine", layout="wide")

from trading.dashboard.state import init_session_state
from trading.dashboard.pages import overview, analysis, backtest, options, risk, assistant

init_session_state()

PAGES = {
    "📊 Overview": overview.render,
    "🔬 Analysis": analysis.render,
    "📈 Backtest": backtest.render,
    "🎯 Options": options.render,
    "⚠️ Risk": risk.render,
    "🤖 Assistant": assistant.render,
}

page = st.sidebar.radio("Navigation", list(PAGES.keys()))
PAGES[page]()
```

Each page file is a self-contained `render()` function composing reusable components from `components/`.

---

## 10. Scripts & CLI Organization

### Before: 100+ flat scripts in `scripts/`

### After: Structured `typer` CLI with subcommand groups

```python
# cli/main.py
import typer

app = typer.Typer(name="trading", help="AI Stock Engine CLI")

# Subcommand groups
data_app = typer.Typer(help="Data ingestion & management")
predict_app = typer.Typer(help="Options prediction commands")
trade_app = typer.Typer(help="Algorithmic trading commands")
migrate_app = typer.Typer(help="Database migration utilities")
audit_app = typer.Typer(help="System integrity & diagnostics")

app.add_typer(data_app, name="data")
app.add_typer(predict_app, name="predict")
app.add_typer(trade_app, name="trade")
app.add_typer(migrate_app, name="migrate")
app.add_typer(audit_app, name="audit")

@predict_app.command("premarket")
def predict_premarket(index: str = "all"):
    """Run pre-market options direction prediction."""
    ...

@trade_app.command("execute")
def execute_trades(dry_run: bool = False):
    """Execute algorithmic trade orders."""
    ...

@audit_app.command("integrity")
def audit_integrity():
    """Run system integrity checks."""
    ...
```

### Script Classification

| Category | Old Scripts | New CLI Command |
|:---|:---|:---|
| Daily Prediction | `options_trend_daily_prediction.py` | `trading predict premarket` |
| Algo Trading | `scripts/algo_trader.py` | `trading trade execute` |
| Data Fetch | `scripts/fetch_*.py` | `trading data fetch` |
| DB Migration | `scripts/migrate_*.py` | `trading migrate run` |
| Diagnostics | `scripts/audit_*.py` | `trading audit integrity` |
| One-off/Debug | `scripts/debug_*.py` | Removed or moved to `tests/` |

---

## 11. Testing Strategy

### Test Configuration (`pyproject.toml`)

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
addopts = "-v --tb=short --strict-markers -x"
markers = [
    "slow: marks tests as slow (deselect with '-m \"not slow\"')",
    "integration: marks integration tests requiring DB",
    "e2e: marks end-to-end tests",
]
filterwarnings = ["ignore::DeprecationWarning"]

[tool.coverage.run]
source = ["src/trading"]
omit = ["tests/*", "*/migrations/*"]

[tool.coverage.report]
fail_under = 80
show_missing = true
```

### Test Fixtures (`conftest.py`)

```python
@pytest.fixture
def test_db():
    """In-memory SQLite for unit tests — zero external dependencies."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session

@pytest.fixture
def mock_settings():
    """Settings with dummy secrets for testing."""
    return Settings(
        database_url="sqlite:///:memory:",
        gemini_api_key="test-key",
        hdfc_api_key="test-key",
    )
```

### Test Organization

```
tests/
├── conftest.py                    # Shared fixtures
├── unit/
│   ├── services/                  # Pure logic tests (no DB, no network)
│   │   ├── test_factor_engine.py
│   │   ├── test_return_estimator.py  # James-Stein shrinkage correctness
│   │   ├── test_black_scholes.py     # BS formula against known values
│   │   └── ...
│   ├── assistant/                 # Intent parsing, registry dispatch
│   └── integrations/              # Client tests with mocked HTTP
├── integration/                   # Real DB, real queries
│   ├── test_db_repositories.py
│   └── test_api_endpoints.py      # TestClient against FastAPI
└── e2e/                           # Full pipeline smoke tests
```

---

## 12. CI/CD & DevOps

### GitHub Actions CI Pipeline

```yaml
# .github/workflows/ci.yml
name: CI
on: [push, pull_request]

jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -e ".[dev]"
      
      - name: Lint
        run: ruff check src/ tests/
      
      - name: Format Check
        run: ruff format --check src/ tests/
      
      - name: Type Check
        run: mypy src/trading/
      
      - name: Secret Scan
        run: gitleaks detect --source . --verbose
      
      - name: Unit Tests
        run: pytest tests/unit/ -v --cov=src/trading --cov-report=xml
      
      - name: Integration Tests
        run: pytest tests/integration/ -v -m integration
```

### Cloud Build Deploy Pipeline

```yaml
# deploy/cloudbuild.yaml
steps:
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/trading-dashboard', '-f', 'Dockerfile', '.']
  - name: 'gcr.io/cloud-builders/docker'
    args: ['push', 'gcr.io/$PROJECT_ID/trading-dashboard']
  - name: 'gcr.io/google.com/cloudsdktool/cloud-sdk'
    entrypoint: gcloud
    args: ['run', 'deploy', 'trading-dashboard', '--image', 'gcr.io/$PROJECT_ID/trading-dashboard', '--region', 'asia-south1']
```

### Tool Configuration in `pyproject.toml`

```toml
[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "W", "I", "N", "UP", "S", "B", "A", "C4", "DTZ", "ISC", "PIE", "PT", "RSE", "RET", "SIM", "TID", "TCH", "ARG", "ERA", "PGH", "PL", "TRY", "FLY", "PERF", "RUF"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_return_any = true
warn_unused_configs = true
```

---

## 13. Migration Mapping

> Complete mapping from old `portfolio_analyzer` files to new `trading` modules.

| Old File | Lines | New Location(s) |
|:---|:---:|:---|
| `dashboard/run.py` | 2,818 | `dashboard/app.py` + `pages/*.py` + `components/*.py` |
| `app/assistant/function_registry.py` | 2,395 | `assistant/functions/registry.py` + `*_funcs.py` |
| `scripts/algo_trader.py` | 2,078 | `services/options/*` + `integrations/hdfc/*` + `cli/main.py` |
| `services/error_model.py` | 1,234 | `services/backtest/error_model.py` + `metrics.py` + `engine.py` |
| `options_trend_daily_prediction.py` | 1,223 | `services/options/trend_engine.py` + `signal_factors.py` |
| `app/assistant/intent_parser.py` | 1,167 | `assistant/intent/parser.py` + `classifier.py` + `entities.py` |
| `app/database.py` | — | `db/engine.py` + `db/session.py` |
| `app/models.py` | — | `models/stock.py` + `portfolio.py` + `options.py` + `trading.py` |
| `app/main.py` | — | `api/app.py` + `api/deps.py` + `api/middleware.py` |
| `services/factor_engine.py` | — | `services/factors/engine.py` + `value.py` + `momentum.py` + ... |
| `services/portfolio.py` | — | `services/portfolio/engine.py` + `strategies.py` + `optimizer.py` |
| `services/stop_loss_engine.py` | — | `services/risk/stop_loss.py` |
| `services/governance.py` | — | `services/risk/governance.py` |
| `services/return_estimator.py` | — | `services/risk/return_estimator.py` |
| `services/backtest.py` | — | `services/backtest/engine.py` |
| `100+ scripts/*.py` | — | `cli/main.py` subcommands or removed |

---

## 14. Implementation Phases

### Phase 1: Foundation (Week 1)
- [ ] Initialize `trading/` with `pyproject.toml`, directory scaffold, and tooling configs
- [ ] Set up `ruff`, `mypy`, `pre-commit`, `pytest` configuration
- [ ] Implement `config/settings.py`, `config/model_params.py`, `config/constants.py`
- [ ] Implement `models/` (all ORM models, properly split)
- [ ] Implement `db/` (engine factory, session manager, base repository)
- [ ] Create `.env.example` with all required variables documented

### Phase 2: Core Services (Week 2)
- [ ] Migrate `services/factors/` (factor engine + individual factor modules)
- [ ] Migrate `services/risk/` (return estimator, covariance, stop-loss, governance)
- [ ] Migrate `services/backtest/` (engine, metrics, error model)
- [ ] Migrate `services/portfolio/` (engine, strategies, optimizer, auto-N, rebalance)
- [ ] Migrate `services/scoring/` (composite rank aggregation)
- [ ] Migrate `services/data/` (fetcher, fundamentals, news, FII flows)
- [ ] Write unit tests for all service modules

### Phase 3: Options Engine (Week 3)
- [ ] Migrate `services/options/` (trend engine, signal factors, Black-Scholes, strike selector)
- [ ] Migrate `services/options/next_day_predictor.py`
- [ ] Migrate `integrations/hdfc/` (client, orders, market data)
- [ ] Migrate `integrations/notifications/whatsapp.py`
- [ ] Migrate `integrations/gemini/client.py`
- [ ] Write unit + integration tests for options pipeline

### Phase 4: AI Assistant (Week 3–4)
- [ ] Migrate `assistant/intent/` (parser, classifier, entities)
- [ ] Migrate `assistant/functions/` (registry + domain function handlers)
- [ ] Migrate `assistant/symbols.py` and `assistant/response.py`
- [ ] Implement `assistant/orchestrator.py`
- [ ] Write assistant-specific tests

### Phase 5: Presentation Layer (Week 4)
- [ ] Implement `api/` (FastAPI app factory, routers, middleware, deps)
- [ ] Implement `dashboard/` (Streamlit app, pages, components)
- [ ] Implement `cli/main.py` (typer CLI with subcommand groups)
- [ ] Write API integration tests

### Phase 6: DevOps & Polish (Week 5)
- [ ] Create `Dockerfile` and `Dockerfile.api`
- [ ] Create Cloud Run `service.yaml`
- [ ] Create GitHub Actions CI/CD workflows
- [ ] Set up Cloud Scheduler jobs
- [ ] Migrate `.agents/` skills and rules
- [ ] Migrate documentation to `docs/`
- [ ] Run full test suite, fix edge cases
- [ ] Final audit: verify all scores improve

---

## Expected Audit Score After Rewrite

| Module | Before | After | Key Change |
|:---|:---:|:---:|:---|
| **Architecture** | 0/100 | **95/100** | No file >400 lines, clean layers, DI |
| **Performance** | 100/100 | **100/100** | Preserved (vectorized, caching) |
| **Security** | 60/100 | **95/100** | Zero hardcoded secrets, pre-commit scanner |
| **Testing** | 97/100 | **100/100** | pytest.ini, conftest, structured test dirs |
| **Maintainability** | 100/100 | **100/100** | Preserved + improved with type hints |
| **Readability** | 60/100 | **95/100** | ruff + mypy + consistent style |
| **Harness System** | 60/100 | **95/100** | CI/CD, Docker, Cloud Build, scheduler |
| **Overall** | **68/100** | **~97/100** | |

---

*This plan preserves 100% of existing functionality while fundamentally restructuring the codebase for maintainability, security, and operational excellence.*
