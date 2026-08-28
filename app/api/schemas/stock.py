from typing import Any

from pydantic import BaseModel


class StockResponse(BaseModel):
    symbol: str
    composite_score: float
    rank: int
    momentum: float
    volatility: float
    stop_loss_score: float
    rrc: float
    recommendation: str
    suggested_allocation: tuple[float, float]
    current_regime: str


class StockResearchResponse(BaseModel):
    symbol: str
    factor_breakdown: dict[str, float]
    score_trend: list[dict[str, Any]]
    error_coefficients: dict[str, float]
    governance_diagnostics: dict[str, Any]
    calibration_date: str | None


class StockListResponse(BaseModel):
    stocks: list[StockResponse]
    total_count: int
