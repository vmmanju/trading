
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    sym = "AVANTIFEED.NS"
    val = conn.execute(
        text(
            f"SELECT close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' AND p.date = '2026-04-27'"
        )
    ).scalar()
    print(f"{sym} price in Neon for 04/27: {val}")
