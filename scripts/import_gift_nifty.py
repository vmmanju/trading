"""
Importer script for GIFT Nifty 50 Futures historical data into indices_history.db.
"""

import os
import sqlite3

import pandas as pd


def import_gift_nifty(
    csv_path: str = "data/Gift Nifty 50 Futures Historical Data.csv",
    db_path: str = "data/history/indices_history.db",
):
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return

    df = pd.read_csv(csv_path)

    def clean_num(val):
        if pd.isna(val):
            return None
        s = str(val).replace(",", "").replace("%", "").strip()
        if "K" in s:
            try:
                return float(s.replace("K", "")) * 1000
            except ValueError:
                return None
        if "M" in s:
            try:
                return float(s.replace("M", "")) * 1000000
            except ValueError:
                return None
        try:
            return float(s)
        except ValueError:
            return None

    df["date"] = pd.to_datetime(df["Date"], format="%d-%m-%Y").dt.strftime("%Y-%m-%d")
    df["open"] = df["Open"].apply(clean_num)
    df["high"] = df["High"].apply(clean_num)
    df["low"] = df["Low"].apply(clean_num)
    df["close"] = df["Price"].apply(clean_num)
    df["volume"] = df["Vol."].apply(clean_num)
    df["symbol"] = "^GIFTNIFTY"

    df = df.sort_values("date").reset_index(drop=True)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute(
        "INSERT OR REPLACE INTO indices (id, symbol, name) VALUES (13, '^GIFTNIFTY', 'GIFT Nifty 50 Futures')"
    )
    cur.execute("DELETE FROM index_prices WHERE symbol = '^GIFTNIFTY'")

    rows = []
    for _, r in df.iterrows():
        rows.append(
            (r["symbol"], r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"])
        )

    cur.executemany(
        "INSERT INTO index_prices (symbol, date, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()

    print(
        f"Successfully imported {len(rows)} rows of ^GIFTNIFTY (from {df['date'].iloc[0]} to {df['date'].iloc[-1]}) into {db_path}."
    )


if __name__ == "__main__":
    import_gift_nifty()
