import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select

from app.database import get_db_context
from app.models import Stock

with get_db_context() as db:
    res = db.execute(select(Stock.symbol).where(~Stock.symbol.like("%.NS"))).all()
    print(f"Local NASDAQ stocks: {len(res)}")
    if res:
        print(f"Sample: {res[:5]}")
