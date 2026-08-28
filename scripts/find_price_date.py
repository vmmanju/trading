from sqlalchemy import create_engine, text

engine = create_engine("postgresql://postgres:ailearner1@localhost:5432/aistocks")
with engine.connect() as conn:
    rows = conn.execute(
        text(
            "SELECT date, s.symbol, p.close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE p.close BETWEEN 3392.1 AND 3392.3"
        )
    ).fetchall()
    for r in rows:
        print(f"{r.symbol} | {r.date} | {r.close}")
