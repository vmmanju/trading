
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(
        text("SELECT strategy_type, count(*) FROM portfolio_allocations GROUP BY strategy_type")
    ).fetchall()
    for r in rows:
        print(f"Strategy: {r[0]} | Count: {r[1]}")
