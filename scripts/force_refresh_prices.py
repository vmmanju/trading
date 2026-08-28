import os
import sys
from pathlib import Path

# Project root setup
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


import yfinance as yf
from sqlalchemy import create_engine, select, update

from app.models import Price, Stock

# Ensure DB context uses correct URL
db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
os.environ["DATABASE_URL"] = db_url

symbols = [
    "AVANTIFEED.NS",
    "BSE.NS",
    "HINDCOPPER.NS",
    "MCX.NS",
    "MTARTECH.NS",
    "NATIONALUM.NS",
    "STLTECH.NS",
]


def refresh_specific_stocks():
    engine = create_engine(db_url)
    with engine.connect() as conn:
        for symbol in symbols:
            print(f"Refreshing {symbol}...")
            data = yf.download(symbol, period="5d", auto_adjust=True, progress=False)
            if data.empty:
                print(f"  No data for {symbol}")
                continue

            # Get stock_id
            stock_id = conn.execute(select(Stock.id).where(Stock.symbol == symbol)).scalar()
            if not stock_id:
                print(f"  Stock {symbol} not found in DB")
                continue

            for dt, row in data.iterrows():
                d = dt.date()
                # yf.download can return a multi-index row if a single ticker is passed but columns are multi-indexed
                # or just a simple series.
                try:
                    close = float(row["Close"])
                    open_val = float(row["Open"])
                    high_val = float(row["High"])
                    low_val = float(row["Low"])
                    vol_val = float(row["Volume"])
                except (KeyError, TypeError):
                    # fallback for multi-index or other structures
                    close = float(
                        row.iloc[0]
                    )  # Assuming Close is first if multi-index and only one ticker
                    open_val = 0.0
                    high_val = 0.0
                    low_val = 0.0
                    vol_val = 0.0

                print(f"  {d}: {close}")

                # Check if exists
                existing = conn.execute(
                    select(Price.id).where(Price.stock_id == stock_id, Price.date == d)
                ).scalar()
                if existing:
                    conn.execute(update(Price).where(Price.id == existing).values(close=close))
                else:
                    from sqlalchemy import insert

                    conn.execute(
                        insert(Price).values(
                            stock_id=stock_id,
                            date=d,
                            close=close,
                            open=open_val,
                            high=high_val,
                            low=low_val,
                            volume=vol_val,
                        )
                    )
        conn.commit()
    print("Done.")


if __name__ == "__main__":
    refresh_specific_stocks()
