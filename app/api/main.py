import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routers import (
    auth_web,
    calibration,
    chadi,
    chadi_web,
    governance,
    portfolios,
    predictions,
    research,
    stocks,
    trading,
)
from app.assistant.router import router as assistant_router

app = FastAPI(
    title="AI Stock Engine API",
    description="Clean, modular, production-ready API for the full AI Stock Engine.",
    version="1.0.0",
)


@app.on_event("startup")
def on_startup():
    from app.database import Base, engine
    from sqlalchemy import text

    Base.metadata.create_all(bind=engine)
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32);"))
            conn.execute(text("ALTER TABLE options_predictions ADD COLUMN IF NOT EXISTS finnifty_json VARCHAR(4096);"))
    except Exception as e:
        print(f"[STARTUP MIGRATION ERROR] {e}")



# Mount Static Files
static_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
if os.path.exists(static_dir):
    app.mount("/assistant", StaticFiles(directory=static_dir, html=True), name="assistant")


_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://localhost:3000",
    "https://jooju.in",
    "https://www.jooju.in",
    "https://app.jooju.in",
    "https://jouju.in",
    "https://www.jouju.in",
    "https://app.jouju.in",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_origin_regex=r"https://.*(jooju\.in|jouju\.in|run\.app)",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(stocks.router, prefix="/api/v1")
app.include_router(portfolios.router, prefix="/api/v1")
app.include_router(research.router, prefix="/api/v1")
app.include_router(calibration.router, prefix="/api/v1")
app.include_router(governance.router, prefix="/api/v1")
app.include_router(trading.router, prefix="/api/v1")
app.include_router(assistant_router, prefix="/api/v1")
app.include_router(auth_web.router, prefix="/api/v1")
app.include_router(predictions.router, prefix="/api/v1")
app.include_router(chadi.router, prefix="/api/v1")
app.include_router(chadi_web.router, prefix="/api/v1")


@app.get("/health")
@app.get("/api/v1/health")
def health_check():
    from services.portfolio import get_latest_scoring_date

    latest = get_latest_scoring_date()

    # Stubbed calibration date (connect to actual DB/Calibration later)
    last_calibration = "2024-01-01"

    return {
        "status": "ok",
        "engine": "ready",
        "last_calibration": last_calibration,
        "last_rebalance": latest.isoformat() if latest else "N/A",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
