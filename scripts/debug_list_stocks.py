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
    __import__("os").environ.get("NEON_URL")
)

try:
    res = list_stocks({"top_n": 10, "market": "NASDAQ"})
    print(res)
except Exception:
    import traceback

    traceback.print_exc()
