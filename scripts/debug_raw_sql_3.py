
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    count = conn.execute(text("SELECT COUNT(*) FROM stocks WHERE symbol NOT LIKE '%.NS'")).scalar()
    print(f"NASDAQ stocks count: {count}")

    if count > 0:
        print("Sample NASDAQ stocks:")
        res = conn.execute(
            text("SELECT symbol FROM stocks WHERE symbol NOT LIKE '%.NS' LIMIT 5")
        ).all()
        print(res)

        # Check scores for one
        sym = res[0][0]
        score_count = conn.execute(
            text(
                f"SELECT COUNT(*) FROM scores sc JOIN stocks s ON s.id = sc.stock_id WHERE s.symbol = '{sym}'"
            )
        ).scalar()
        print(f"Scores for {sym}: {score_count}")
