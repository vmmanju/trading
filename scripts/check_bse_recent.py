from sqlalchemy import create_engine, text

engine = create_engine("postgresql://postgres:ailearner1@localhost:5432/aistocks")
with engine.connect() as conn:
    rows = conn.execute(
        text(
            "SELECT date, close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = 'BSE.NS' AND date > '2026-04-10' ORDER BY date DESC"
        )
    ).fetchall()
    for r in rows:
        print(f"{r.date} | {r.close}")
