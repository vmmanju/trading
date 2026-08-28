import os
import sys
from pathlib import Path

# Add project root to sys.path
root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))


from services.portfolio import get_latest_scoring_date, load_ranked_stocks

# Set DB to Web manually
os.environ["DATABASE_URL"] = (
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)

latest = get_latest_scoring_date()
print(f"Latest scoring date (Web): {latest}")

if latest:
    # Load all ranked stocks
    df_all = load_ranked_stocks(latest)
    print(f"Total stocks ranked: {len(df_all)}")

    nse = df_all[df_all["symbol"].str.endswith(".NS")]
    nasdaq = df_all[~df_all["symbol"].str.endswith(".NS")]

    print(f"NSE stocks: {len(nse)}")
    print(f"NASDAQ stocks: {len(nasdaq)}")

    if len(nasdaq) > 0:
        print("\nTop 5 NASDAQ:")
        print(nasdaq.head(5)[["symbol", "rank"]])

    if len(nse) > 0:
        print("\nTop 5 NSE:")
        print(nse.head(5)[["symbol", "rank"]])

    # Test with market filter
    df_nasdaq_filtered = load_ranked_stocks(latest, market="NASDAQ")
    print(f"\nFiltered market='NASDAQ' count: {len(df_nasdaq_filtered)}")

    df_nse_filtered = load_ranked_stocks(latest, market="NSE")
    print(f"Filtered market='NSE' count: {len(df_nse_filtered)}")
else:
    print("No scoring data found.")
