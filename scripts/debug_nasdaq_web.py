import os
import sys
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from services.portfolio import get_latest_scoring_date, load_ranked_stocks

# Set DB to Web
os.environ["DATABASE_URL"] = (
    __import__("os").environ.get("NEON_URL")
)

latest_nasdaq = get_latest_scoring_date(market="NASDAQ")
print(f"Latest NASDAQ date (Web): {latest_nasdaq}")

if latest_nasdaq:
    df = load_ranked_stocks(latest_nasdaq, market="NASDAQ")
    print(f"Count for {latest_nasdaq}: {len(df)}")
    if not df.empty:
        print(df.head(5))
