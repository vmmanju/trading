
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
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
