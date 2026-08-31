
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    sym = conn.execute(text("SELECT symbol FROM stocks WHERE id = 100")).scalar()
    print(f"ID 100: {sym}")
    sym = conn.execute(text("SELECT symbol FROM stocks WHERE id = 144")).scalar()
    print(f"ID 144: {sym}")
