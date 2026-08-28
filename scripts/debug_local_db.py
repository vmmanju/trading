import sys
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from sqlalchemy import select

from app.database import get_db_context
from app.models import Score, Stock

with get_db_context() as db:
    rows = db.execute(select(Stock.symbol).limit(10)).all()
    print("Sample symbols:", [r[0] for r in rows])

    # Check latest score date
    latest = db.execute(select(Score.date).order_by(Score.date.desc()).limit(1)).scalar()
    print("Latest score date:", latest)

    if latest:
        # Check counts for latest date
        nse_count = db.execute(
            select(Score).join(Stock).where(Score.date == latest, Stock.symbol.like("%.NS"))
        ).rowcount
        # Rowcount might be -1 for select
        nse_rows = db.execute(
            select(Stock.symbol).join(Score).where(Score.date == latest, Stock.symbol.like("%.NS"))
        ).all()
        print(f"NSE stocks for {latest}: {len(nse_rows)}")

        nasdaq_rows = db.execute(
            select(Stock.symbol).join(Score).where(Score.date == latest, ~Stock.symbol.like("%.NS"))
        ).all()
        print(f"NASDAQ stocks for {latest}: {len(nasdaq_rows)}")
