import yfinance as yf
from sqlalchemy import create_engine, text

engine = create_engine("postgresql://postgres:ailearner1@localhost:5432/aistocks")
symbols = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]

print(f"{'Symbol':<15} | {'DB Price (04/27)':<18} | {'Live Price':<12}")
print("-" * 55)

for sym in symbols:
    # Get DB price
    with engine.connect() as conn:
        db_val = conn.execute(
            text(
                f"SELECT close FROM prices p JOIN stocks s ON s.id = p.stock_id WHERE s.symbol = '{sym}' AND p.date = '2026-04-27'"
            )
        ).scalar()

    # Get Live price
    df = yf.download(sym, period="1d", auto_adjust=True, progress=False)
    live_val = df["Close"].iloc[-1] if not df.empty else None

    print(f"{sym:<15} | {db_val!s:<18} | {live_val!s:<12}")
