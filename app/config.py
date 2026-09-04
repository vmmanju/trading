"""Application configuration with environment variable loading."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Configuration loaded from environment variables."""

    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/aistocks"
    NEON_URL: str = ""
    ENVIRONMENT: str = "local"
    LOCAL_PRICE_HISTORY_YEARS: int = 2
    WEB_PRICE_HISTORY_YEARS: int = 1
    GEMINI_API_KEY: str = ""

    # Data Provider Integration
    DATA_PROVIDER: str = "YFINANCE"

    HDFC_API_BASE_URL: str = "http://136.111.49.27:8080/oapi"
    HDFC_API_KEY: str = ""
    HDFC_API_SECRET: str = ""
    HDFC_SESSION_TOKEN: str = ""

    # chADi Notification Gateway Integration (WhatsApp)
    CHADI_API_URL: str = ""
    CHADI_API_KEY: str = ""
    USER_PHONE_NUMBER: str = ""

    # Chadi Universal Mobile App API Integration
    CHADI_UNIVERSAL_API_URL: str = ""
    CHADI_UNIVERSAL_API_KEY: str = ""

    # Algorithmic Trading API Key Security
    TRADING_API_KEY: str = ""
    TRADING_API_URL: str = ""

    # ── Error-model correction ────────────────────────────────────────────────
    # When True, apply the calibrated Bayesian error coefficients to correct
    # predicted returns before portfolio optimisation and ranking.
    # Set to False in .env (USE_ERROR_CORRECTION=false) to disable globally.
    USE_ERROR_CORRECTION: bool = True

    # Default blend weight passed to update_error_model_if_due() when
    # triggering a scheduled recalibration from within the correction path.
    ERROR_CORRECTION_BLEND_WEIGHT: float = 0.6

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def __init__(self, **values):
        super().__init__(**values)
        if self.DATABASE_URL:
            self.DATABASE_URL = self.DATABASE_URL.strip()
        if self.NEON_URL:
            self.NEON_URL = self.NEON_URL.strip()
        if self.TRADING_API_KEY:
            self.TRADING_API_KEY = self.TRADING_API_KEY.strip()
        if self.GEMINI_API_KEY:
            self.GEMINI_API_KEY = self.GEMINI_API_KEY.strip()


settings = Settings()
