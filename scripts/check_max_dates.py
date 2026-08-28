import os

from sqlalchemy import create_engine, text

# Get database URL from env if available, else use default
db_url = os.environ.get("DATABASE_URL", "postgresql://postgres:ailearner1@localhost:5432/aistocks")
engine = create_engine(db_url)

symbols = ["BSE.NS", "AVANTIFEED.NS", "HINDCOPPER.NS"]
with engine.connect() as conn:
    print(f"Connecting to: {db_url[:20]}...")
    rows = conn.execute(
        text(
            f"SELECT s.symbol, MAX(p.date) FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol IN {tuple(symbols)} GROUP BY s.symbol"
        )
    ).fetchall()
    for r in rows:
        print(f"{r[0]} | {r[1]}")
