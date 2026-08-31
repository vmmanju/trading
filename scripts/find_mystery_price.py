
from sqlalchemy import create_engine, text

db_url = __import__("os").environ.get("NEON_URL")
engine = create_engine(db_url)

with engine.connect() as conn:
    rows = conn.execute(text("SELECT * FROM prices WHERE close BETWEEN 2749 AND 2750")).fetchall()
    print(f"Found: {rows}")
