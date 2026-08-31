import os

from sqlalchemy import create_engine, text

db_url = os.environ.get(
    "DATABASE_URL",
    __import__("os").environ.get("NEON_URL"),
)
engine = create_engine(db_url)

with engine.connect() as conn:
    c = conn.execute(text("SELECT COUNT(*) FROM prices WHERE date = '2026-04-27'")).scalar()
    print(f"Price records for 2026-04-27: {c}")
    c2 = conn.execute(text("SELECT COUNT(*) FROM scores WHERE date = '2026-04-27'")).scalar()
    print(f"Score records for 2026-04-27: {c2}")
