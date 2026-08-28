"""Application configuration with environment variable loading."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Configuration loaded from environment variables."""

    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/aistocks"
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
    CHADI_API_URL: str = "https://chadi-api-50634892143.us-central1.run.app/api/v1/sendmsg"
    CHADI_API_KEY: str = "chadi_test_1234567890"
    USER_PHONE_NUMBER: str = "+919966403190"

    # Chadi Universal Mobile App API Integration
    CHADI_UNIVERSAL_API_URL: str = "https://chadi-universal-api-50634892143.us-central1.run.app/api/v1/events"
    CHADI_UNIVERSAL_API_KEY: str = "chadi_univ_test_1234567890"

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
        if self.TRADING_API_KEY:
            self.TRADING_API_KEY = self.TRADING_API_KEY.strip()
        if self.GEMINI_API_KEY:
            self.GEMINI_API_KEY = self.GEMINI_API_KEY.strip()


settings = Settings()
