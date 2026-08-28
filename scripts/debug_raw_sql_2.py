
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    print("--- 10 symbols from stocks ---")
    res = conn.execute(text("SELECT symbol FROM stocks LIMIT 10")).all()
    print(res)

    print("\n--- 10 rows from scores JOIN stocks ---")
    res2 = conn.execute(
        text("SELECT s.symbol, sc.date FROM scores sc JOIN stocks s ON s.id = sc.stock_id LIMIT 10")
    ).all()
    print(res2)
