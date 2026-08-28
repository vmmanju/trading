
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    print("--- Sample NASDAQ scores ---")
    res = conn.execute(
        text(
            "SELECT s.symbol, sc.date FROM scores sc JOIN stocks s ON s.id = sc.stock_id WHERE s.symbol NOT LIKE '%.NS' LIMIT 5"
        )
    ).all()
    print(res)

    print("\n--- Max date for NASDAQ ---")
    max_date = conn.execute(
        text(
            "SELECT MAX(sc.date) FROM scores sc JOIN stocks s ON s.id = sc.stock_id WHERE s.symbol NOT LIKE '%.NS'"
        )
    ).scalar()
    print(f"Max date: {max_date}")

    print("\n--- Max date for NSE ---")
    max_date_nse = conn.execute(
        text(
            "SELECT MAX(sc.date) FROM scores sc JOIN stocks s ON s.id = sc.stock_id WHERE s.symbol LIKE '%.NS'"
        )
    ).scalar()
    print(f"Max date NSE: {max_date_nse}")
