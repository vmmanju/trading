
from sqlalchemy import create_engine, text

engine = create_engine("postgresql://postgres:ailearner1@localhost:5432/aistocks")
with engine.connect() as conn:
    res = conn.execute(text("SELECT COUNT(1) FROM factors WHERE date > '2026-04-17'")).scalar()
    print(f"New factor records: {res}")
    res2 = conn.execute(text("SELECT COUNT(1) FROM scores WHERE date > '2026-04-17'")).scalar()
    print(f"New score records: {res2}")
