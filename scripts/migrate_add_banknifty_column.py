import sys
from pathlib import Path

# Add project root to path
script_dir = Path(__file__).resolve().parent
project_root = script_dir.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import text

from app.database import engine


def migrate():
    try:
        with engine.begin() as conn:
            print("Adding 'banknifty_json' column to options_predictions table...")
            # Use raw SQL to add the column
            conn.execute(
                text(
                    "ALTER TABLE options_predictions ADD COLUMN IF NOT EXISTS banknifty_json VARCHAR(4096)"
                )
            )
            print("Migration successful.")
    except Exception as e:
        print(f"Error during migration: {e}")


if __name__ == "__main__":
    migrate()
