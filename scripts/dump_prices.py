
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    for sym in ["BSE.NS", "AVANTIFEED.NS"]:
        print(f"--- {sym} ---")
        rows = conn.execute(
            text(
                f"SELECT p.id, p.stock_id, p.date, p.close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' ORDER BY p.date DESC LIMIT 5"
            )
        ).fetchall()
        for r in rows:
            print(f"PriceID: {r.id} | StockID: {r.stock_id} | Date: {r.date} | Close: {r.close}")
