import os
import sys
from pathlib import Path

from sqlalchemy import text

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from app.database import get_db_context


def migrate_db(name, url=None):
    if url:
        os.environ["DATABASE_URL"] = url
    else:
        os.environ.pop("DATABASE_URL", None)

    print(f"\n--- Migrating {name} ---")
    try:
        with get_db_context() as db:
            # Update user_portfolios
            res1 = db.execute(text("UPDATE user_portfolios SET user_id = 2 WHERE user_id = 1"))
            # Update portfolio_tracker_positions
            res2 = db.execute(
                text("UPDATE portfolio_tracker_positions SET user_id = 2 WHERE user_id = 1")
            )
            # Update portfolio_sales
            res3 = db.execute(text("UPDATE portfolio_sales SET user_id = 2 WHERE user_id = 1"))

            db.commit()
            print(f"Updated user_portfolios: {res1.rowcount} rows")
            print(f"Updated portfolio_tracker_positions: {res2.rowcount} rows")
            print(f"Updated portfolio_sales: {res3.rowcount} rows")
    except Exception as e:
        print(f"Error: {e}")


def main():
    # Local
    migrate_db("Local SQLite")

    # Remote Neon
    remote_url = os.getenv("NEON_URL")
    if remote_url:
        migrate_db("Remote Neon", remote_url)
    else:
        print("Skipping Remote Neon: NEON_URL environment variable not set.")


if __name__ == "__main__":
    main()
