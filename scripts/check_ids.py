
from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

with engine.connect() as conn:
    sym = conn.execute(text("SELECT symbol FROM stocks WHERE id = 100")).scalar()
    print(f"ID 100: {sym}")
    sym = conn.execute(text("SELECT symbol FROM stocks WHERE id = 144")).scalar()
    print(f"ID 144: {sym}")
