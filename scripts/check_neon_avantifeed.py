
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    sym = "AVANTIFEED.NS"
    val = conn.execute(
        text(
            f"SELECT close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' AND p.date = '2026-04-27'"
        )
    ).scalar()
    print(f"{sym} price in Neon for 04/27: {val}")
