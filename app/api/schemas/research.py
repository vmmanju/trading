from typing import Any

from pydantic import BaseModel


class GovernanceResponse(BaseModel):
    governance_score: float
    overfitting_diagnostics: dict[str, float]
    conservative_bias: float


class AutoNResponse(BaseModel):
    optimal_n: Any
    benefit_curve: list[dict[str, float]]
    diagnostics: dict[str, Any]


class StabilityResponse(BaseModel):
    rolling_sharpe: list[dict[str, Any]]
    rolling_drawdown: list[dict[str, Any]]
    turnover: float
    correlation_drift: float


class CalibrationLatestResponse(BaseModel):
    current_coefficients: dict[str, float]
    calibration_window_start: str | None
    calibration_window_end: str | None
    next_update_date: str | None
    r_squared: float


class CalibrationHistoryResponse(BaseModel):
    history: list[dict[str, Any]]


class GovernanceHealthResponse(BaseModel):
    governance_score: float
    warnings: list[str]
    active_flags: list[str]


class StopLossGovernanceResponse(BaseModel):
    stop_loss_score: float
    components: dict[str, float]
    trigger_recommendation: float
    risk_level: str
    raw_drawdown: float
