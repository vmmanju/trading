from typing import Any

from pydantic import BaseModel


class PortfolioResponse(BaseModel):
    portfolio_type: str
    weights: dict[str, float]
    metrics: dict[str, float]
    composite_rating: float


class HybridPortfolioResponse(BaseModel):
    selected_stocks: list[str]
    weights: dict[str, float]
    optimal_n_used: Any
    expected_metrics: dict[str, float]
    stop_loss_summary: dict[str, Any]


class MetaPortfolioResponse(BaseModel):
    portfolio_weights: dict[str, float]
    component_portfolios: list[str]
    composite_rating: float
    stability_score: float


class UserPortfolioDef(BaseModel):
    name: str
    symbols: list[str]
    strategy: str = "equal_weight"
    regime_mode: str = "static"
    top_n: int = 5


class PortfolioCompareRequest(BaseModel):
    portfolios: list[UserPortfolioDef]
    start_date: str
    end_date: str
    use_multiprocessing: bool = False


class PortfolioHistoryResponse(BaseModel):
    monthly_allocations: list[dict[str, Any]]
    metrics_history: dict[str, float]
    stability_trend: list[dict[str, Any]]


class PortfolioCompareResponse(BaseModel):
    comparison_table: list[dict[str, Any]]
    ratings: dict[str, Any]
    correlation_matrix: dict[str, dict[str, float]]
    meta_portfolio_suggestion: MetaPortfolioResponse | None


class TrackerPositionItem(BaseModel):
    symbol: str
    invested_amount: float
    quantity: float


class TrackerSaveRequest(BaseModel):
    positions: list[TrackerPositionItem]


class TrackerSnapshotResponse(BaseModel):
    positions: list[dict[str, Any]]
    summary: dict[str, Any]
    missing_prices: list[str] = []


class RecordSaleRequest(BaseModel):
    symbol: str
    quantity_sold: float
    total_sale_amount: float
    sell_date: str | None = None


class SalesHistoryResponse(BaseModel):
    sales: list[dict[str, Any]]
    total_realized_pnl: float
