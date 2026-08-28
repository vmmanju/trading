import sqlite3
import sys
from pathlib import Path

from sqlalchemy import text

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


def check_latest_date(name, url):
    print(f"Checking {name}...")
    try:
        from sqlalchemy import create_engine

        test_engine = create_engine(url)
        with test_engine.connect() as conn:
            p_date = conn.execute(text("SELECT MAX(date) FROM prices")).scalar()
            p_cnt = conn.execute(text("SELECT COUNT(*) FROM prices")).scalar()
            s_cnt = conn.execute(text("SELECT COUNT(*) FROM stocks")).scalar()
            print(f"  {name} PG DB: Stocks={s_cnt}, Prices={p_cnt}, Latest price date={p_date}")
    except Exception as e:
        print(f"  Error checking {name} PG DB: {e}")


def check_sqlite_history():
    print("Checking Local History SQLite Databases...")
    c_db = _project_root / "data" / "history" / "core_stocks.db"
    i_db = _project_root / "data" / "history" / "indices_history.db"

    if c_db.exists():
        try:
            conn = sqlite3.connect(c_db)
            max_d = conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
            cnt = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
            s_cnt = conn.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
            print(f"  core_stocks.db: Stocks={s_cnt}, Price rows={cnt}, Latest date={max_d}")
            conn.close()
        except Exception as e:
            print(f"  core_stocks.db error: {e}")
    else:
        print(f"  core_stocks.db missing at {c_db}")

    if i_db.exists():
        try:
            conn = sqlite3.connect(i_db)
            max_d = conn.execute("SELECT MAX(date) FROM index_prices").fetchone()[0]
            cnt = conn.execute("SELECT COUNT(*) FROM index_prices").fetchone()[0]
            print(f"  indices_history.db: Index price rows={cnt}, Latest date={max_d}")
            conn.close()
        except Exception as e:
            print(f"  indices_history.db error: {e}")
    else:
        print(f"  indices_history.db missing at {i_db}")


local_url = "postgresql://postgres:ailearner1@localhost:5432/aistocks"
remote_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"

check_sqlite_history()
check_latest_date("Local", local_url)
check_latest_date("Remote (Neon)", remote_url)
