
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(
        text(
            "SELECT s.symbol, pa.weight, pa.date FROM portfolio_allocations pa JOIN stocks s ON s.id = pa.stock_id WHERE pa.strategy_type = 'user::Manju_Portfolio' AND pa.date = '2026-04-27'"
        )
    ).fetchall()
    for r in rows:
        print(f"Symbol: {r.symbol} | Weight: {r.weight}")
