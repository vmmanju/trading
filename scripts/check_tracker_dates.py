
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

symbols = [
    "AVANTIFEED.NS",
    "BSE.NS",
    "HINDCOPPER.NS",
    "MCX.NS",
    "MTARTECH.NS",
    "NATIONALUM.NS",
    "STLTECH.NS",
]
with engine.connect() as conn:
    print(f"Connecting to: {db_url[:20]}...")
    rows = conn.execute(
        text(
            f"SELECT s.symbol, MAX(p.date), COUNT(p.date) FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol IN {tuple(symbols)} GROUP BY s.symbol"
        )
    ).fetchall()
    for r in rows:
        print(f"{r[0]} | {r[1]} | Count: {r[2]}")
