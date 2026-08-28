
from sqlalchemy import create_engine, text

engine = create_engine(
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)
with engine.connect() as conn:
    sql = """
    SELECT 
        relname AS table, 
        pg_size_pretty(pg_total_relation_size(relid)) AS total_size, 
        pg_size_pretty(pg_relation_size(relid)) AS data_size, 
        pg_size_pretty(pg_total_relation_size(relid) - pg_relation_size(relid)) AS index_size,
        (SELECT count(*) FROM pg_class c JOIN pg_index i ON c.oid = i.indrelid WHERE c.relname = t.relname) as index_count
    FROM pg_catalog.pg_statio_user_tables t
    ORDER BY pg_total_relation_size(relid) DESC;
    """
    res = conn.execute(text(sql)).all()
    print(f"{'Table':20} {'Total':10} {'Data':10} {'Index':10} {'IdxCount'}")
    print("-" * 60)
    for row in res:
        print(f"{row[0]:20} {row[1]:10} {row[2]:10} {row[3]:10} {row[4]}")

    print("\n--- Row Counts ---")
    tables = ["prices", "factors", "scores", "stocks", "fundamentals"]
    for t in tables:
        count = conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
        print(f"{t:20}: {count:,} rows")
