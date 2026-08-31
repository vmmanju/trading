import os
import sys
from pathlib import Path

# Set DB to Web
os.environ["DATABASE_URL"] = (
    __import__("os").environ.get("NEON_URL")
)

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from app.config import settings

print(f"Settings DATABASE_URL: {settings.DATABASE_URL}")

from app.database import engine

print(f"Engine URL: {engine.url}")

from services.portfolio import get_latest_scoring_date, load_ranked_stocks

latest_nasdaq = get_latest_scoring_date(market="NASDAQ")
print(f"Latest NASDAQ date: {latest_nasdaq}")

if latest_nasdaq:
    df = load_ranked_stocks(latest_nasdaq, market="NASDAQ")
    print(f"Count for {latest_nasdaq}: {len(df)}")
