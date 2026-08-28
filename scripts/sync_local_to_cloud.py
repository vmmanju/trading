import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

NEON_URL = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
SQLITE_URL = f"sqlite:///{(_project_root / 'data' / 'history' / 'core_stocks.db').resolve()}"


def main():
    print("Connecting to local and cloud databases...")
    local_engine = create_engine(SQLITE_URL)
    cloud_engine = create_engine(NEON_URL)

    with local_engine.connect() as l_conn, cloud_engine.connect() as c_conn:
        # Get mapping of stock symbols to IDs in Cloud
        cloud_stocks = pd.read_sql("SELECT id, symbol FROM stocks", c_conn)
        cloud_stock_map = cloud_stocks.set_index("symbol")["id"].to_dict()

        # Get mapping of stock symbols to IDs in Local
        local_stocks = pd.read_sql("SELECT id, symbol FROM stocks", l_conn)
        local_stock_map = local_stocks.set_index("id")["symbol"].to_dict()

        print("Fetching prices since 2026-07-23 from Local DB...")
        # Fetch local prices for August (or late July)
        local_prices = pd.read_sql(
            """
            SELECT stock_id, date, open, high, low, close, volume 
            FROM prices 
            WHERE date >= '2026-07-23'
        """,
            l_conn,
        )

        if local_prices.empty:
            print("No recent prices found in local DB.")
            return

        print(f"Loaded {len(local_prices)} recent price records from local.")

        # Translate local stock_ids to cloud stock_ids
        translated_rows = []
        skipped = 0

        for _, row in local_prices.iterrows():
            sym = local_stock_map.get(row["stock_id"])
            if not sym:
                skipped += 1
                continue

            c_id = cloud_stock_map.get(sym)
            if not c_id:
                skipped += 1
                continue

            translated_rows.append(
                {
                    "stock_id": int(c_id),
                    "date": str(row["date"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            )

        print(f"Prepared {len(translated_rows)} records for Cloud. (Skipped {skipped})")

        if not translated_rows:
            return

        # Bulk upsert to Cloud DB
        print("Upserting into Cloud PostgreSQL...")

        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from app.models import Price

        with Session(cloud_engine) as session:
            chunk_size = 5000
            total_inserted = 0

            for i in range(0, len(translated_rows), chunk_size):
                chunk = translated_rows[i : i + chunk_size]
                stmt = pg_insert(Price).values(chunk)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["stock_id", "date"],
                    set_={
                        "open": stmt.excluded.open,
                        "high": stmt.excluded.high,
                        "low": stmt.excluded.low,
                        "close": stmt.excluded.close,
                        "volume": stmt.excluded.volume,
                    },
                )
                session.execute(stmt)
                total_inserted += len(chunk)
                print(f"  Upserted {total_inserted}/{len(translated_rows)} records...")

            session.commit()
            print("Successfully synced local prices to cloud.")


if __name__ == "__main__":
    main()
