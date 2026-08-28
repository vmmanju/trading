
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    sid = conn.execute(text("SELECT id FROM stocks WHERE symbol = 'BSE.NS'")).scalar()
    print(f"BSE.NS stock_id: {sid}")
    ids = conn.execute(
        text(
            "SELECT DISTINCT stock_id FROM prices WHERE stock_id IN (SELECT id FROM stocks WHERE symbol = 'BSE.NS')"
        )
    ).fetchall()
    print(f"BSE.NS stock_ids in prices: {ids}")
