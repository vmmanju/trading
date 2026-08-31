
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(
        text("SELECT conname FROM pg_constraint WHERE conrelid = 'prices'::regclass")
    ).fetchall()
    for r in rows:
        print(f"Constraint: {r.conname}")
