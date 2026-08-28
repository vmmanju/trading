"""ORM models for users, stocks, prices, fundamentals, factors, scores,
portfolio_allocations, monthly_allocations, portfolio_metrics."""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# ─────────────────────────────────────────────────────────────────────────────
# User model (multi-user auth)
# ─────────────────────────────────────────────────────────────────────────────


class User(Base):
    """Application user, populated from Google OAuth profile."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(256), unique=True, index=True, nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    picture_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_login: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    # Relationships to per-user data
    portfolios: Mapped[list["UserPortfolio"]] = relationship(
        "UserPortfolio", back_populates="user", cascade="all, delete-orphan"
    )
    tracker_positions: Mapped[list["PortfolioTrackerPosition"]] = relationship(
        "PortfolioTrackerPosition", back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email!r})>"


class Stock(Base):
    """Stock master table."""

    __tablename__ = "stocks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(128), nullable=True)
    market_cap: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships (bidirectional)
    prices: Mapped[list["Price"]] = relationship(
        "Price", back_populates="stock", cascade="all, delete-orphan"
    )
    fundamentals: Mapped[list["Fundamental"]] = relationship(
        "Fundamental", back_populates="stock", cascade="all, delete-orphan"
    )
    factors: Mapped[list["Factor"]] = relationship(
        "Factor", back_populates="stock", cascade="all, delete-orphan"
    )
    scores: Mapped[list["Score"]] = relationship(
        "Score", back_populates="stock", cascade="all, delete-orphan"
    )
    portfolio_allocations: Mapped[list["PortfolioAllocation"]] = relationship(
        "PortfolioAllocation", back_populates="stock", cascade="all, delete-orphan"
    )
    monthly_allocations: Mapped[list["MonthlyAllocation"]] = relationship(
        "MonthlyAllocation", back_populates="stock", cascade="all, delete-orphan"
    )
    tracker_positions: Mapped[list["PortfolioTrackerPosition"]] = relationship(
        "PortfolioTrackerPosition", back_populates="stock", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Stock(id={self.id}, symbol={self.symbol!r})>"


class Price(Base):
    """Daily OHLCV price data per stock."""

    __tablename__ = "prices"
    __table_args__ = (UniqueConstraint("stock_id", "date", name="uq_prices_stock_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    close: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="prices")

    def __repr__(self) -> str:
        return f"<Price(id={self.id}, stock_id={self.stock_id}, date={self.date})>"


class Fundamental(Base):
    """Quarterly fundamental metrics per stock."""

    __tablename__ = "fundamentals"
    __table_args__ = (
        UniqueConstraint("stock_id", "quarter", name="uq_fundamentals_stock_quarter"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    quarter: Mapped[str | None] = mapped_column(String(16), nullable=True)  # e.g. "2024-Q1"
    revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps: Mapped[float | None] = mapped_column(Float, nullable=True)
    roe: Mapped[float | None] = mapped_column(Float, nullable=True)
    roce: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_equity: Mapped[float | None] = mapped_column(Float, nullable=True)
    free_cash_flow: Mapped[float | None] = mapped_column(Float, nullable=True)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="fundamentals")

    def __repr__(self) -> str:
        return f"<Fundamental(id={self.id}, stock_id={self.stock_id}, quarter={self.quarter!r})>"


class Factor(Base):
    """Factor scores per stock per date."""

    __tablename__ = "factors"
    __table_args__ = (UniqueConstraint("stock_id", "date", name="uq_factors_stock_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    value_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    growth_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    momentum_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    volatility_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="factors")

    def __repr__(self) -> str:
        return f"<Factor(id={self.id}, stock_id={self.stock_id}, date={self.date})>"


class Score(Base):
    """Composite score and rank per stock per date."""

    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint("stock_id", "date", name="uq_scores_stock_date"),
        Index("ix_scores_date_rank", "date", "rank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    composite_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="scores")

    def __repr__(self) -> str:
        return f"<Score(id={self.id}, stock_id={self.stock_id}, date={self.date})>"


class PortfolioAllocation(Base):
    """Portfolio weight per stock per date and strategy."""

    __tablename__ = "portfolio_allocations"
    __table_args__ = (Index("ix_portfolio_allocations_date_strategy", "date", "strategy_type"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_type: Mapped[str | None] = mapped_column(String(64), nullable=True)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="portfolio_allocations")

    def __repr__(self) -> str:
        return f"<PortfolioAllocation(id={self.id}, date={self.date}, stock_id={self.stock_id})>"


class UserPortfolio(Base):
    """User-defined portfolio definitions."""

    __tablename__ = "user_portfolios"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_user_portfolio_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    strategy_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    regime_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    top_n: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    user: Mapped[Optional["User"]] = relationship("User", back_populates="portfolios")
    stocks: Mapped[list["UserPortfolioStock"]] = relationship(
        "UserPortfolioStock", back_populates="portfolio", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<UserPortfolio(id={self.id}, name={self.name!r}, user_id={self.user_id})>"


class UserPortfolioStock(Base):
    """Mapping table: user portfolio -> stock symbol (and optional stock_id)."""

    __tablename__ = "user_portfolio_stocks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(
        ForeignKey("user_portfolios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stock_id: Mapped[int | None] = mapped_column(
        ForeignKey("stocks.id", ondelete="CASCADE"), nullable=True
    )
    symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)

    portfolio: Mapped["UserPortfolio"] = relationship("UserPortfolio", back_populates="stocks")
    stock: Mapped[Optional["Stock"]] = relationship("Stock")

    def __repr__(self) -> str:
        return f"<UserPortfolioStock(id={self.id}, portfolio_id={self.portfolio_id}, symbol={self.symbol!r})>"


# ─────────────────────────────────────────────────────────────────────────────
# NEW: Monthly allocation persistence
# ─────────────────────────────────────────────────────────────────────────────


class PortfolioTrackerPosition(Base):
    """User-maintained portfolio tracker rows for live invested vs. current value."""

    __tablename__ = "portfolio_tracker_positions"
    __table_args__ = (
        UniqueConstraint("user_id", "symbol", name="uq_portfolio_tracker_user_symbol"),
        Index("ix_portfolio_tracker_user_symbol", "user_id", "symbol"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    stock_id: Mapped[int | None] = mapped_column(
        ForeignKey("stocks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    invested_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    user: Mapped[Optional["User"]] = relationship("User", back_populates="tracker_positions")
    stock: Mapped[Optional["Stock"]] = relationship("Stock", back_populates="tracker_positions")

    def __repr__(self) -> str:
        return (
            f"<PortfolioTrackerPosition(id={self.id}, user_id={self.user_id}, "
            f"symbol={self.symbol!r}, invested_amount={self.invested_amount}, quantity={self.quantity})>"
        )


class PortfolioSale(Base):
    """User-maintained log of portfolio sales and realized profit/loss."""

    __tablename__ = "portfolio_sales"
    __table_args__ = (Index("ix_portfolio_sales_user_symbol", "user_id", "symbol"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    stock_id: Mapped[int | None] = mapped_column(
        ForeignKey("stocks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    sell_date: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    total_sale_amount: Mapped[float] = mapped_column(Float, nullable=False)
    realized_pnl: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[Optional["User"]] = relationship("User")
    stock: Mapped[Optional["Stock"]] = relationship("Stock")

    def __repr__(self) -> str:
        return (
            f"<PortfolioSale(id={self.id}, user_id={self.user_id}, symbol={self.symbol!r}, "
            f"qty={self.quantity}, total_amount={self.total_sale_amount}, pnl={self.realized_pnl})>"
        )


class MonthlyAllocation(Base):
    """Persisted weight per stock for each monthly portfolio rebalance.

    Design decisions
    ----------------
    * Historical records are NEVER overwritten.  A new rebalance on the same
      (portfolio_type, portfolio_name, rebalance_date, stock_id) tuple is blocked
      by the unique constraint — callers must supply a new rebalance_date or use
      upsert logic when they intentionally want to replace a snapshot.
    * portfolio_name is nullable to support anonymous strategy runs (e.g. the
      system auto-hybrid that has no user-defined name).
    * stock_id FK references stocks(id) with SET NULL on delete so that removing
      a delisted stock does not cascade-delete the historical weight record.
    """

    __tablename__ = "monthly_allocations"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "portfolio_type",
            "portfolio_name",
            "rebalance_date",
            "stock_id",
            name="uq_monthly_alloc_user_type_name_date_stock",
        ),
        Index("ix_monthly_alloc_type_date", "portfolio_type", "rebalance_date"),
        Index("ix_monthly_alloc_stock", "stock_id"),
        Index("ix_monthly_alloc_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # Portfolio identity
    portfolio_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        comment="e.g. 'auto_diversified_hybrid', 'equal_weight', 'user'",
    )
    portfolio_name: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="User-defined name; NULL for system portfolios",
    )

    # Rebalance context
    rebalance_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Month-end trading date on which this allocation was built",
    )

    # Allocation
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("stocks.id", ondelete="SET NULL"),
        nullable=False,
    )
    weight: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Portfolio weight in [0, 1]; weights for a given snapshot sum to ~1",
    )

    optimal_n_used: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="If auto-n was used, the selected N. Otherwise null.",
    )

    # Audit
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    # Whether this was a forced rebalance (bypassed the monthly guard)
    forced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    stock: Mapped["Stock"] = relationship("Stock", back_populates="monthly_allocations")

    def __repr__(self) -> str:
        return (
            f"<MonthlyAllocation(id={self.id}, type={self.portfolio_type!r}, "
            f"date={self.rebalance_date}, stock_id={self.stock_id}, weight={self.weight:.4f})>"
        )


class PortfolioMetrics(Base):
    """Performance and stability snapshot taken at each monthly rebalance.

    Design decisions
    ----------------
    * Records are INSERT-only — historical snapshots are immutable.
    * The unique constraint on (portfolio_type, portfolio_name, rebalance_date)
      prevents duplicate snapshots for the same period.  If a forced rebalance
      replaces the same month's run, callers should delete the old record first
      or update it explicitly (upsert).
    * All metric columns are nullable to gracefully handle cases where a metric
      could not be computed (e.g. insufficient data for Sharpe).
    """

    __tablename__ = "portfolio_metrics"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "portfolio_type",
            "portfolio_name",
            "rebalance_date",
            name="uq_portfolio_metrics_user_type_name_date",
        ),
        Index("ix_portfolio_metrics_type_date", "portfolio_type", "rebalance_date"),
        Index("ix_portfolio_metrics_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # Portfolio identity
    portfolio_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    portfolio_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Period
    rebalance_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Standard performance metrics (annualised where applicable)
    cagr: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Compound Annual Growth Rate"
    )
    volatility: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Annualised volatility"
    )
    sharpe: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Annualised Sharpe ratio (rf=0)"
    )
    max_drawdown: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Maximum drawdown (negative value)"
    )
    calmar: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="CAGR / abs(Max Drawdown)"
    )
    sortino: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Annualised Sortino ratio"
    )
    total_return: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Total return over backtest window"
    )

    # Stability layer (from stability_analyzer)
    stability_score: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Composite stability score 0-100"
    )
    stability_grade: Mapped[str | None] = mapped_column(
        String(4), nullable=True, comment="A/B/C/D/F letter grade"
    )
    sharpe_consistency_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    drawdown_stability_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    turnover_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    corr_stability_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    regime_robustness_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Composite rating (from portfolio_comparison.rate_portfolios)
    composite_rating: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Composite rating score (0-1 normalised)"
    )
    composite_grade: Mapped[str | None] = mapped_column(
        String(4), nullable=True, comment="A/B/C/D peer-relative grade"
    )

    # Portfolio construction context
    n_stocks: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Number of stocks in this allocation"
    )
    expected_volatility: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_sharpe: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_pairwise_corr: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Audit
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    forced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    def __repr__(self) -> str:
        return (
            f"<PortfolioMetrics(id={self.id}, type={self.portfolio_type!r}, "
            f"date={self.rebalance_date}, sharpe={self.sharpe})>"
        )


# ─────────────────────────────────────────────────────────────────────────────
# NEW: Error-model Bayesian calibration history
# ─────────────────────────────────────────────────────────────────────────────


class ModelCalibration(Base):
    """Persisted record of each error-model Bayesian coefficient calibration.

    Design decisions
    ----------------
    * One row per calibration run.  The Bayesian blending rule
      (posterior = w × new + (1−w) × old) is applied at write time so the
      stored coefficients are always the *posterior* values that the system
      will use when making predictions.
    * Unique constraint on calibration_end_date ensures only one calibration
      is recorded per boundary date, preventing duplicate runs on the same day.
    * All coefficient columns are nullable to gracefully handle edge cases
      (e.g. insufficient data for a reliable OLS fit).
    * raw_* columns store the raw OLS output BEFORE Bayesian blending, enabling
      forensic analysis of how much the prior was influencing results over time.
    """

    __tablename__ = "model_calibration"
    __table_args__ = (
        UniqueConstraint("calibration_end_date", name="uq_model_calibration_end_date"),
        Index("ix_model_calibration_end_date", "calibration_end_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Estimation window
    calibration_start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="First date of the 5-year rolling estimation window",
    )
    calibration_end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        comment="Last date of the estimation window (anchor for +6-month trigger)",
    )

    # Bayesian-posterior coefficients (what the system uses)
    intercept: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Posterior β0 after Bayesian blending"
    )
    beta_momentum: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Posterior β_MOM after Bayesian blending"
    )
    beta_quality: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Posterior β_QUAL after Bayesian blending"
    )
    beta_value: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Posterior β_VAL after Bayesian blending"
    )
    beta_volatility: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Posterior β_VOL after Bayesian blending"
    )

    # OLS quality metrics (for the new window, before blending)
    r_squared: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="OLS R² on the new estimation window"
    )
    adj_r_squared: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Adjusted R²"
    )
    n_observations: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Number of (stock, month) pairs in OLS"
    )
    residual_std: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Std deviation of OLS residuals"
    )
    mean_error: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Mean prediction error (bias) on the window"
    )

    # Raw OLS coefficients BEFORE Bayesian blending (for diagnostics)
    raw_intercept: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_beta_momentum: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_beta_quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_beta_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_beta_volatility: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Blending metadata
    blend_weight: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
        comment="w used in posterior = w*new + (1-w)*old (0.0 means first calibration)",
    )
    prediction_method: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="'shrinkage' or 'score'"
    )
    triggered_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="'scheduled' (6-month trigger) or 'manual'",
    )

    # Audit
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return (
            f"<ModelCalibration(id={self.id}, "
            f"window=[{self.calibration_start_date},{self.calibration_end_date}], "
            f"β_MOM={self.beta_momentum}, R²={self.r_squared})>"
        )


# ─────────────────────────────────────────────────────────────────────────────
# NEW: Options Trend Prediction Caching & Locking
# ─────────────────────────────────────────────────────────────────────────────


class OptionsPrediction(Base):
    """Saved Options trend prediction record for a specific predicted date.

    This allows locking in the pre-market (7:00-9:15 AM IST) real-time computed
    prediction for the rest of the day, preserving the exact global cues, sentiment,
    signals, scores, margins, and factor breakdowns.
    """

    __tablename__ = "options_predictions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    predicted_date: Mapped[date] = mapped_column(Date, unique=True, index=True, nullable=False)
    current_ist: Mapped[str] = mapped_column(String(64), nullable=False)
    factors_json: Mapped[str] = mapped_column(String(4096), nullable=False)
    nse50_json: Mapped[str] = mapped_column(String(4096), nullable=False)
    midcap_json: Mapped[str] = mapped_column(String(4096), nullable=False)
    banknifty_json: Mapped[str] = mapped_column(String(4096), nullable=True)
    sensex_json: Mapped[str] = mapped_column(String(4096), nullable=True)
    finnifty_json: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<OptionsPrediction(date={self.predicted_date}, created_at={self.created_at})>"


class OptionsTraderState(Base):
    """Saved Options trading state (open positions and recent predictions)."""

    __tablename__ = "options_trader_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True, default="active_state")
    state_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<OptionsTraderState(key={self.key}, updated_at={self.updated_at})>"


class OptionsTraderHistory(Base):
    """Saved Options closed positions history."""

    __tablename__ = "options_trader_history"

    key: Mapped[str] = mapped_column(String(64), primary_key=True, default="positions_history")
    history_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<OptionsTraderHistory(key={self.key}, updated_at={self.updated_at})>"


class OptionsPredictionAccuracy(Base):
    """Stores daily prediction variables and actual trading outcomes for options accuracy tracking.

    This is an incremental rolling ledger table where records are upserted,
    meaning we can accumulate historical data beyond 90 days.
    """

    __tablename__ = "options_prediction_accuracy"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    index_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    # Prediction details
    call_score: Mapped[float] = mapped_column(Float, nullable=False)
    put_score: Mapped[float] = mapped_column(Float, nullable=False)
    margin: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_signal: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "CALL (UP)", "PUT (DOWN)", "UNDECIDED"
    confidence: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "HIGH", "MEDIUM-HIGH", "MEDIUM-LOW", "LOW", "NO TRADE"
    no_trade_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warning_msg: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Actual outcome details
    open_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    close_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    prev_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    pos: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_direction: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )  # "CALL", "PUT"
    is_hit: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Global factors used (their shifts)
    nasdaq_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    us_bond_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    crude_oil_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    hang_seng_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    iran_sentiment_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    prev_close_shift: Mapped[float | None] = mapped_column(Float, nullable=True)
    fii_net_shift: Mapped[float | None] = mapped_column(Float, nullable=True)

    # India VIX details
    india_vix_val: Mapped[float | None] = mapped_column(Float, nullable=True)
    vix_is_fresh: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Metadata
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (UniqueConstraint("trade_date", "index_name", name="uix_accuracy_date_index"),)

    def __repr__(self) -> str:
        return f"<OptionsPredictionAccuracy(date={self.trade_date}, index={self.index_name}, signal={self.predicted_signal}, hit={self.is_hit})>"


class LivePaperTrade(Base):
    """Stores intraday paper trades executed via BSM valuation and live HDFC pricing."""

    __tablename__ = "live_paper_trades"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    index_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    signal: Mapped[str] = mapped_column(String(32), nullable=False)  # "CALL", "PUT"
    strike: Mapped[float] = mapped_column(Float, nullable=False)
    option_type: Mapped[str] = mapped_column(String(8), nullable=False)  # "CE", "PE"
    security_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bsm_expected_exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_time: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="OPEN"
    )  # "OPEN", "CLOSED_PROFIT", "CLOSED_EOD", "REJECTED"
    pnl_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    def __repr__(self) -> str:
        return f"<LivePaperTrade(id={self.id}, date={self.date}, index={self.index_name}, strike={self.strike}{self.option_type}, status={self.status})>"
