import os
import sys

# Set DB to Web BEFORE anything else
os.environ["DATABASE_URL"] = (
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)

import json
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

# Clear any cached imports that might have used the old engine
if "app.database" in sys.modules:
    del sys.modules["app.database"]
if "app.config" in sys.modules:
    del sys.modules["app.config"]

from app.assistant.function_registry import get_multi_stock_review, get_stock_research, list_stocks

print("--- Query 1: List top 10 US stocks ---")
res1 = list_stocks({"top_n": 10, "market": "NASDAQ"})
print(json.dumps(res1, indent=2))

print("\n--- Query 2: Review GOOG ---")
res2 = get_stock_research({"symbol": "GOOG"})
print(json.dumps(res2, indent=2))

print("\n--- Query 3: Compare AAPL and GOOG ---")
res3 = get_multi_stock_review({"symbols": ["AAPL", "GOOG"]})
print(json.dumps(res3, indent=2))
