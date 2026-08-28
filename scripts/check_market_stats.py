
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    sql = """
    SELECT 
        CASE WHEN s.symbol LIKE '%.NS' THEN 'NSE' ELSE 'NASDAQ' END as market,
        count(p.id) as price_rows,
        count(DISTINCT p.stock_id) as stock_count,
        min(p.date) as earliest,
        max(p.date) as latest
    FROM prices p
    JOIN stocks s ON s.id = p.stock_id
    GROUP BY 1
    """
    res = conn.execute(text(sql)).all()
    print(f"{'Market':10} {'Stocks':10} {'Prices':10} {'Earliest':12} {'Latest'}")
    print("-" * 60)
    for row in res:
        print(f"{row[0]:10} {row[1]:<10} {row[2]:<10} {row[3]!s:12} {row[4]!s}")
