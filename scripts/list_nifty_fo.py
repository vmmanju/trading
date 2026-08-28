"""
Nifty F&O Instrument List Utility.
Fetches active Nifty 50 option expiries and strikes.
"""


import yfinance as yf


def list_nifty_instruments():
    print("=== Nifty 50 Index F&O Instruments ===\n")
    print("Fetching Nifty 50 option chain details via yfinance...")

    nifty = yf.Ticker("^NSEI")

    # 1. Fetch Option Expiry Dates
    try:
        expiries = nifty.options
        if not expiries:
            print("No active option expiries found.")
            return

        print(f"\nAvailable Expiry Dates ({len(expiries)} expiries found):")
        for exp in expiries[:5]:  # Display next 5 expiries
            print(f"  - {exp}")
        if len(expiries) > 5:
            print("  ... and more.")

        # 2. Fetch Option Chain for nearest expiry to list strikes
        nearest_expiry = expiries[0]
        print(f"\nStrikes for nearest expiry ({nearest_expiry}):")
        opt_chain = nifty.option_chain(nearest_expiry)

        calls = opt_chain.calls
        puts = opt_chain.puts

        # Get unique strikes
        strikes = sorted(list(set(calls["strike"].tolist() + puts["strike"].tolist())))

        print(f"  Total Strike Prices: {len(strikes)}")
        print(f"  Range: {min(strikes)} to {max(strikes)}")
        print("\n  Sample Strikes (Around Spot/At-the-Money):")

        # Display a subset of strikes (middle 15 strikes)
        mid_idx = len(strikes) // 2
        start_idx = max(0, mid_idx - 7)
        end_idx = min(len(strikes), mid_idx + 8)

        for strike in strikes[start_idx:end_idx]:
            # Print CALL and PUT symbol formats
            # Standard NSE option naming: NIFTYYYMMDDFORMATSTRIKE
            # e.g., NIFTY260606C22000 or similar
            print(f"  - Strike: {strike:.1f}  (Call & Put contracts available)")

    except Exception as e:
        print(f"Error fetching options data: {e}")


if __name__ == "__main__":
    list_nifty_instruments()
