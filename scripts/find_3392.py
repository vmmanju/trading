import os

from sqlalchemy import create_engine, text

db_url = os.environ.get("DATABASE_URL", "postgresql://postgres:ailearner1@localhost:5432/aistocks")
engine = create_engine(db_url)

with engine.connect() as conn:
    print(f"Searching in {db_url[:20]}...")
    rows = conn.execute(
        text(
            "SELECT s.symbol, p.date, p.close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE p.close BETWEEN 3392.1 AND 3392.3"
        )
    ).fetchall()
    for r in rows:
        print(f"{r.symbol} | {r.date} | {r.close}")
