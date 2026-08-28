import os
import sys
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from app.assistant.function_registry import list_stocks

# Set DB to Web
os.environ["DATABASE_URL"] = (
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)

try:
    res = list_stocks({"top_n": 10, "market": "NASDAQ"})
    print(res)
except Exception:
    import traceback

    traceback.print_exc()
