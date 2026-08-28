from sqlalchemy import create_engine, text

engine = create_engine("postgresql://postgres:ailearner1@localhost:5432/aistocks")
with engine.connect() as conn:
    sym = "BSE.NS"
    rows = conn.execute(
        text(
            f"SELECT date, close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' ORDER BY date DESC LIMIT 5"
        )
    ).fetchall()
    for r in rows:
        print(f"{r.date} | {r.close}")
