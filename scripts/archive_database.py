import os
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

# Paths
_project_root = Path(__file__).resolve().parent.parent
db_path = _project_root / "data" / "history" / "core_stocks.db"
archive_path = _project_root / "data" / "history" / "core_stocks_archive.db"


def archive_and_purge():
    if not db_path.exists():
        print(f"Error: Database {db_path} does not exist.")
        return

    # 1. Archive the database safely (overwrite if exists)
    print(f"Step 1: Backing up database to {archive_path.name}...")
    shutil.copy2(db_path, archive_path)
    print(
        f"  Backup successful. Archive size: {os.path.getsize(archive_path) / 1024 / 1024:.2f} MB"
    )

    # 2. Connect to the original DB to purge old records
    print("Step 2: Purging records older than 5 years from core_stocks.db...")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Enable WAL mode for safety and speed during deletion
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")

    # Calculate cutoff date (exactly 5 years ago from today)
    cutoff_date = (date.today() - timedelta(days=5 * 365)).isoformat()
    print(f"  Cutoff date: {cutoff_date}")

    tables_to_purge = ["prices", "factors", "scores"]

    for table in tables_to_purge:
        try:
            print(f"  Purging from {table}...")
            cursor.execute(f"DELETE FROM {table} WHERE date < ?", (cutoff_date,))
            deleted = cursor.rowcount
            conn.commit()
            print(f"    Deleted {deleted} rows from {table}.")
        except Exception as e:
            print(f"    Error purging {table}: {e}")

    # 3. Reclaim physical disk space
    print("Step 3: Vacuuming database to reclaim disk space...")
    try:
        cursor.execute("VACUUM")
        conn.commit()
        print("  Vacuum successful.")
    except Exception as e:
        print(f"  Error during vacuum: {e}")

    conn.close()

    # 4. Final Verification
    final_size = os.path.getsize(db_path) / 1024 / 1024
    print(f"Archival complete! New active database size: {final_size:.2f} MB")


if __name__ == "__main__":
    archive_and_purge()
