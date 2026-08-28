from datetime import date

from sqlalchemy import create_engine, text

db_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
engine = create_engine(db_url)

# Simulate the UI query
stock_ids = [141, 144]  # AVANTIFEED, BSE
target_date = date(2026, 4, 27)

with engine.connect() as conn:
    # Use text for simplicity to match my previous findings
    rows = conn.execute(
        text(
            "SELECT stock_id, close, date FROM prices WHERE stock_id IN (141, 144) AND date <= '2026-04-27' ORDER BY stock_id, date DESC"
        )
    ).fetchall()

    p_lookup = {}
    for pid, pclose, pdate in rows:
        if pid not in p_lookup:
            p_lookup[pid] = (pclose, pdate)

    print(f"Results: {p_lookup}")
