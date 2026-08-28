"""
Nifty, Bank Nifty, and Midcap Nifty F&O Extractor.
Filters the HDFC Security Master file to extract specific index derivative contracts.
"""

import sys
from pathlib import Path

import pandas as pd

# Ensure project root is on path
_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


def extract_indices():
    master_path = _project_root / "data" / "ir-security-master.csv"
    output_path = _project_root / "data" / "nifty_fo_contracts.csv"

    if not master_path.exists():
        print(f"ERROR: HDFC Security Master file not found at {master_path}")
        sys.exit(1)

    print(f"Reading security master file: {master_path.name}...")
    df = pd.read_csv(master_path, low_memory=False)

    # Target indices & segments
    target_symbols = ["NIFTY", "BANKNIFTY", "MIDCPNIFTY"]
    target_segments = ["FUTIDX", "OPTIDX"]

    print("Filtering Nifty 50, Bank Nifty, and Midcap Nifty Futures/Options...")
    filtered_df = df[
        df["symbol_name"].isin(target_symbols) & df["instrument_segment"].isin(target_segments)
    ].copy()

    # Save the filtered results
    filtered_df.to_csv(output_path, index=False)
    print(f"SUCCESS: Saved {len(filtered_df)} filtered contracts to {output_path.name}\n")

    # Display Summary
    print("=== Extraction Summary ===")
    summary = (
        filtered_df.groupby(["symbol_name", "instrument_segment"]).size().unstack(fill_value=0)
    )
    print(summary.to_string())
    print("\nNext Near-Month Expiry Dates:")
    for symbol in target_symbols:
        expiries = (
            filtered_df[filtered_df["symbol_name"] == symbol]["expiry_date"].dropna().unique()
        )
        sorted_expiries = sorted(list(expiries))
        print(f"  - {symbol}: Expiries = {sorted_expiries[:3]}")


if __name__ == "__main__":
    extract_indices()
