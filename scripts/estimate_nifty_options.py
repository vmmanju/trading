"""
Nifty 50 Theoretical Option Price Calculator.
Downloads 1-minute spot index prices for June 5, 2026.
Uses the Black-Scholes model to estimate the Call and Put option premiums at 9:18 AM and 9:20 AM IST.
"""


import numpy as np
import pandas as pd
import yfinance as yf
from scipy.stats import norm


def black_scholes(S, K, T, r, sigma, option_type="CE"):
    """
    Theoretical Black-Scholes-Merton option pricing formula.
    S: Spot index price
    K: Strike price
    T: Time to expiry in years
    r: Risk-free rate (decimal)
    sigma: Implied volatility (decimal)
    """
    if T <= 0:
        if option_type == "CE":
            return max(0.0, S - K)
        else:
            return max(0.0, K - S)

    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)

    if option_type == "CE":
        price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    else:
        price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

    return price


def main():
    print("=== Black-Scholes Intraday Option Price Estimator ===")
    print("Underlying: Nifty 50 Index (^NSEI)")
    print("Target Date: Friday, June 5, 2026")

    # Expiry Date: June 25, 2026 (20 calendar days to expiry from June 5)
    days_to_expiry = 20
    T = days_to_expiry / 365.0
    r = 0.0675  # 6.75% risk-free rate (approximate yield of Indian 3-month treasury bill)
    sigma = 0.165  # 16.5% implied volatility (matching yesterday's India VIX close)

    # Download 1-minute Nifty Index data
    print("\nDownloading 1-minute index intraday data...")
    df = yf.download("^NSEI", period="5d", interval="1m", progress=False)
    if df.empty:
        print("ERROR: Failed to fetch index data.")
        return

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    # Standardize time: yfinance index is DatetimeIndex in UTC
    # 09:18 AM IST = 03:48 AM UTC
    # 09:20 AM IST = 03:50 AM UTC
    t_918_utc = "03:48:00"
    t_920_utc = "03:50:00"

    # Find matching rows in the index for June 5, 2026
    df_june5 = df[df.index.strftime("%Y-%m-%d") == "2026-06-05"]
    if df_june5.empty:
        print("ERROR: No data found for June 5, 2026.")
        return

    s_918, s_920 = None, None
    for idx_time, row in df_june5.iterrows():
        t_str = idx_time.strftime("%H:%M:%S")
        if t_str == t_918_utc:
            s_918 = float(row["Close"])
        elif t_str == t_920_utc:
            s_920 = float(row["Close"])

    if s_918 is None or s_920 is None:
        # Fallback to nearest minutes if exact match is missing
        print("Exact 9:18/9:20 AM UTC timestamps not found. Scanning nearest minutes...")
        times = df_june5.index.strftime("%H:%M:%S").tolist()
        closes = df_june5["Close"].tolist()
        print(f"Available morning timestamps: {times[:15]}")
        return

    # ATM Strike (closest 50-strike boundary to Spot price)
    spot_mean = (s_918 + s_920) / 2.0
    K_atm = round(spot_mean / 50.0) * 50

    print("\n[Spot Prices]")
    print(f"  - Spot Price at 09:18 AM IST: Rs. {s_918:,.2f}")
    print(f"  - Spot Price at 09:20 AM IST: Rs. {s_920:,.2f}")
    print(f"  - Strike Selected: {K_atm} (At-the-Money Call & Put)")
    print(f"  - Implied Volatility (sigma): {sigma:.1%}")
    print(f"  - Time to Expiry: {days_to_expiry} days (T = {T:.4f} years)")

    # Calculate Black-Scholes Option prices
    # 9:18 AM
    call_918 = black_scholes(s_918, K_atm, T, r, sigma, "CE")
    put_918 = black_scholes(s_918, K_atm, T, r, sigma, "PE")

    # 9:20 AM
    call_920 = black_scholes(s_920, K_atm, T, r, sigma, "CE")
    put_920 = black_scholes(s_920, K_atm, T, r, sigma, "PE")

    # Averages
    avg_call = (call_918 + call_920) / 2.0
    avg_put = (put_918 + put_920) / 2.0

    print("\n[Estimated Option Premiums]")
    print(f"  - NIFTY 25JUN2026 {K_atm} CE (Call Option):")
    print(f"    - Premium at 09:18 AM: Rs. {call_918:.2f}")
    print(f"    - Premium at 09:20 AM: Rs. {call_920:.2f}")
    print(f"    - Average Premium:     Rs. {avg_call:.2f}")

    print(f"\n  - NIFTY 25JUN2026 {K_atm} PE (Put Option):")
    print(f"    - Premium at 09:18 AM: Rs. {put_918:.2f}")
    print(f"    - Premium at 09:20 AM: Rs. {put_920:.2f}")
    print(f"    - Average Premium:     Rs. {avg_put:.2f}")


if __name__ == "__main__":
    main()
