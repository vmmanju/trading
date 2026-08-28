
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    sql = """
    SELECT 
        CASE WHEN s.symbol LIKE '%.NS' THEN 'NSE' ELSE 'NASDAQ' END as market,
        count(f.id) as fundamental_rows,
        count(DISTINCT f.stock_id) as stock_count
    FROM fundamentals f
    JOIN stocks s ON s.id = f.stock_id
    GROUP BY 1
    """
    res = conn.execute(text(sql)).all()
    print(f"{'Market':10} {'Stocks':10} {'Fundamentals':10}")
    print("-" * 35)
    for row in res:
        print(f"{row[0]:10} {row[1]:<10} {row[2]:<10}")
