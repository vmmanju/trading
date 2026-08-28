
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    row = conn.execute(
        text(
            "SELECT composite_score, rank FROM scores s JOIN stocks st ON st.id = s.stock_id WHERE st.symbol = 'BSE.NS' AND s.date = '2026-04-27'"
        )
    ).fetchone()
    print(f"BSE.NS Score on 04/27: {row}")
