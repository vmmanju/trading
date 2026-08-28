
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(
        text(
            "SELECT stock_id, weight, date FROM portfolio_allocations WHERE strategy_type = 'Manju_Portfolio' ORDER BY date DESC LIMIT 30"
        )
    ).fetchall()
    for r in rows:
        print(f"Date: {r.date} | StockID: {r.stock_id} | Weight: {r.weight}")
