import sys
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select

from app.assistant.symbol_resolver import invalidate_cache, resolve_symbol
from app.database import get_db_context
from app.models import Stock

# Check local
with get_db_context() as db:
    goog = db.execute(select(Stock.symbol).where(Stock.symbol == "GOOG")).scalar()
    print(f"GOOG in local DB: {goog}")

invalidate_cache()
print(f"Resolved 'GOOG': {resolve_symbol('GOOG')}")
print(f"Resolved 'RELIANCE': {resolve_symbol('RELIANCE')}")
