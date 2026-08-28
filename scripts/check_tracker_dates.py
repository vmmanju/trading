
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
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
