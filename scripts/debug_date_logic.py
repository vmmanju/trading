import os
import sys

# Set DB to Web BEFORE anything else
os.environ["DATABASE_URL"] = (
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)

from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select

from app.database import get_db_context
from app.models import Score, Stock
from services.portfolio import get_latest_scoring_date

print(f"Direct call market='NASDAQ': {get_latest_scoring_date(market='NASDAQ')}")
print(f"Direct call market='NSE': {get_latest_scoring_date(market='NSE')}")

with get_db_context() as db:
    stmt = select(Score.date).join(Stock, Stock.id == Score.stock_id).order_by(Score.date.desc())
    stmt_nasdaq = stmt.where(~Stock.symbol.like("%.NS"))
    row = db.execute(stmt_nasdaq.limit(1)).scalars().first()
    print(f"Manual query NASDAQ date: {row}")
