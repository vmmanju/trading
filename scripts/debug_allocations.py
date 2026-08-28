
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(
        text("SELECT strategy_type, count(*) FROM portfolio_allocations GROUP BY strategy_type")
    ).fetchall()
    for r in rows:
        print(f"Strategy: {r[0]} | Count: {r[1]}")
