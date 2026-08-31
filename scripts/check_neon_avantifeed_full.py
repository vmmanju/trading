
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    sym = "AVANTIFEED.NS"
    rows = conn.execute(
        text(
            f"SELECT date, close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' ORDER BY date DESC LIMIT 10"
        )
    ).fetchall()
    for r in rows:
        print(f"{r.date} | {r.close}")
