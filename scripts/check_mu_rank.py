
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    sql = "SELECT s.symbol, sc.date, sc.composite_score, sc.rank FROM scores sc JOIN stocks s ON s.id = sc.stock_id WHERE s.symbol = 'MU' ORDER BY sc.date DESC LIMIT 5"
    res = conn.execute(text(sql)).all()
    print("MU Scores:")
    for row in res:
        print(row)

    sql = "SELECT count(*) FROM scores WHERE date = '2026-05-12'"
    count = conn.execute(text(sql)).scalar()
    print(f"Total scores on 2026-05-12: {count}")

    sql = "SELECT count(*) FROM scores WHERE date = '2026-05-12' AND rank IS NOT NULL"
    count_rank = conn.execute(text(sql)).scalar()
    print(f"Total ranks on 2026-05-12: {count_rank}")
