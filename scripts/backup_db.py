"""
Database Backup Utility.
Safely backs up local SQLite database files and dumps PostgreSQL tables to CSV format.
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, inspect

# Ensure project root is on path
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.config import settings


def backup_database():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = _project_root / "backups"
    backup_dir.mkdir(exist_ok=True)

    db_url = settings.DATABASE_URL
    print(f"Inspecting database for backup. Configured URL: {db_url}")

    if db_url.startswith("sqlite://"):
        # SQLite backup
        db_path_str = db_url.replace("sqlite:///", "")
        db_path = _project_root / db_path_str
        if db_path.exists():
            backup_file = backup_dir / f"sqlite_backup_{timestamp}.db"
            shutil.copy2(db_path, backup_file)
            print(f"SUCCESS: SQLite database backed up to {backup_file}")
        else:
            print(f"WARNING: SQLite database file not found at {db_path}")

    elif db_url.startswith("postgresql"):
        # PostgreSQL backup to CSVs
        print("Starting PostgreSQL table dump to CSVs...")
        pg_backup_dir = backup_dir / f"postgres_backup_{timestamp}"
        pg_backup_dir.mkdir(exist_ok=True)

        try:
            engine = create_engine(db_url)
            inspector = inspect(engine)
            tables = inspector.get_table_names()

            for table in tables:
                print(f"  Dumping table '{table}'...")
                df = pd.read_sql_table(table, engine)
                csv_path = pg_backup_dir / f"{table}.csv"
                df.to_csv(csv_path, index=False)
                print(f"  Saved to {csv_path}")

            print(f"SUCCESS: PostgreSQL tables successfully dumped to {pg_backup_dir}")
        except Exception as e:
            print(f"ERROR: PostgreSQL backup failed: {e}")
            sys.exit(1)
    else:
        print(f"ERROR: Unsupported database protocol in URL: {db_url}")
        sys.exit(1)


if __name__ == "__main__":
    backup_database()
