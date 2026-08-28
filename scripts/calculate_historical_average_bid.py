"""
Historical Option Price/Bid Estimator using Black-Scholes and 1-Minute Index Spot Data.
Calculates historical average option bid prices (represented by 9:18 AM and 9:20 AM IST closes)
for Nifty 50, Bank Nifty, and Midcap Nifty over the available 1-minute historical data window.
"""

import calendar
import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import yfinance as yf
from scipy.stats import norm


# Black-Scholes Option Pricing Formula
def black_scholes(S, K, T, r, sigma, option_type="CE"):
    """
    Theoretical Black-Scholes-Merton option pricing formula.
    S: Spot price
    K: Strike price
    T: Time to expiry in years
    r: Risk-free rate
    sigma: Implied volatility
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


def get_weekly_expiry(d):
    """Finds the nearest upcoming Thursday on or after date d."""
    days_ahead = 3 - d.weekday()
    if days_ahead < 0:
        days_ahead += 7
    return d + timedelta(days=days_ahead)


def get_monthly_expiry(d):
    """Finds the last Thursday of the month on or after date d."""
    year, month = d.year, d.month
    c = calendar.monthcalendar(year, month)
    thursdays = [week[3] for week in c if week[3] != 0]
    last_thursday = max(thursdays)
    expiry_dt = datetime(year, month, last_thursday).date()

    if expiry_dt < d:
        # If past last Thursday of current month, find next month's last Thursday
        next_month = month + 1 if month < 12 else 1
        next_year = year if month < 12 else year + 1
        c_next = calendar.monthcalendar(next_year, next_month)
        thursdays_next = [week[3] for week in c_next if week[3] != 0]
        last_thursday_next = max(thursdays_next)
        expiry_dt = datetime(next_year, next_month, last_thursday_next).date()

    return expiry_dt


def main():
    print("=" * 80)
    print(" HISTORICAL OPTION BID PRICE CALCULATOR (9:18 AM & 9:20 AM IST)")
    print("=" * 80)

    # 1. Download India VIX for implied volatility
    print("Downloading India VIX historical data for volatility inputs...")
    vix_df = yf.download("^INDIAVIX", period="1mo", progress=False)
    if isinstance(vix_df.columns, pd.MultiIndex):
        vix_df.columns = vix_df.columns.get_level_values(0)

    # Standard Indian Risk-free rate
    r = 0.0675

    # Target index configurations
    indices = {
        "Nifty 50": {"ticker": "^NSEI", "strike_step": 50},
        "Bank Nifty": {"ticker": "^NSEBANK", "strike_step": 100},
        "NSE Midcap": {"ticker": "^NSEMDCP50", "strike_step": 50},

    }

    # Prepare results container
    detailed_rows = []

    # UTC timestamps corresponding to IST:
    # 09:18 AM IST = 03:48:00 UTC
    # 09:20 AM IST = 03:50:00 UTC
    t_918_utc = "03:48:00"
    t_920_utc = "03:50:00"

    for name, config in indices.items():
        ticker = config["ticker"]
        step = config["strike_step"]

        print(f"\nDownloading 1-minute data for {name} ({ticker})...")
        df = yf.download(ticker, period="7d", interval="1m", progress=False)

        if df.empty:
            print(f"ERROR: Could not download 1-minute data for {name}.")
            continue

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        # Group by date
        df["Date_Str"] = df.index.strftime("%Y-%m-%d")
        unique_dates = sorted(df["Date_Str"].unique())

        print(f"Found {len(unique_dates)} trading days: {unique_dates}")

        for date_str in unique_dates:
            df_day = df[df["Date_Str"] == date_str]
            d_obj = datetime.strptime(date_str, "%Y-%m-%d").date()

            # Get VIX for previous trading day to use as Implied Volatility
            vix_val = 16.0  # default 16%
            try:
                avail_vix = vix_df[vix_df.index.date < d_obj]
                if not avail_vix.empty:
                    vix_val = float(avail_vix.iloc[-1]["Close"])
            except Exception:
                pass
            sigma = vix_val / 100.0

            # Find Spot prices at 9:18 and 9:20 AM IST
            s_918, s_920 = None, None

            # Try exact match
            for idx_time, row in df_day.iterrows():
                t_str = idx_time.strftime("%H:%M:%S")
                if t_str == t_918_utc:
                    s_918 = float(row["Close"])
                elif t_str == t_920_utc:
                    s_920 = float(row["Close"])

            # Fallback if exact match is not found (scan window 03:46 to 03:52 UTC)
            if s_918 is None or s_920 is None:
                times = df_day.index.strftime("%H:%M:%S").tolist()
                closes = df_day["Close"].tolist()

                # Helper to find closest minute close
                def find_closest(target_t):
                    target_sec = (
                        int(target_t.split(":")[0]) * 3600 + int(target_t.split(":")[1]) * 60
                    )
                    best_diff = 9999
                    best_val = None
                    for t_str, val in zip(times, closes):
                        h, m, s = map(int, t_str.split(":"))
                        sec = h * 3600 + m * 60 + s
                        diff = abs(sec - target_sec)
                        if diff < best_diff and diff <= 180:  # Allow up to 3 minutes skew
                            best_diff = diff
                            best_val = val
                    return best_val

                if s_918 is None:
                    s_918 = find_closest(t_918_utc)
                if s_920 is None:
                    s_920 = find_closest(t_920_utc)

            if s_918 is None or s_920 is None:
                print(f"  - {date_str}: Missing morning candle data. Skipped.")
                continue

            # Spot Average
            spot_avg = (s_918 + s_920) / 2.0

            # Select At-the-Money (ATM) Strike
            K_atm = round(spot_avg / step) * step

            # Expiry dates
            weekly_exp = get_weekly_expiry(d_obj)
            monthly_exp = get_monthly_expiry(d_obj)

            # Time to expiry (in years)
            t_weekly = max(1, (weekly_exp - d_obj).days) / 365.0
            t_monthly = max(1, (monthly_exp - d_obj).days) / 365.0

            # Weekly Calculations
            w_call_918 = black_scholes(s_918, K_atm, t_weekly, r, sigma, "CE")
            w_put_918 = black_scholes(s_918, K_atm, t_weekly, r, sigma, "PE")
            w_call_920 = black_scholes(s_920, K_atm, t_weekly, r, sigma, "CE")
            w_put_920 = black_scholes(s_920, K_atm, t_weekly, r, sigma, "PE")

            w_call_avg = (w_call_918 + w_call_920) / 2.0
            w_put_avg = (w_put_918 + w_put_920) / 2.0

            # Monthly Calculations
            m_call_918 = black_scholes(s_918, K_atm, t_monthly, r, sigma, "CE")
            m_put_918 = black_scholes(s_918, K_atm, t_monthly, r, sigma, "PE")
            m_call_920 = black_scholes(s_920, K_atm, t_monthly, r, sigma, "CE")
            m_put_920 = black_scholes(s_920, K_atm, t_monthly, r, sigma, "PE")

            m_call_avg = (m_call_918 + m_call_920) / 2.0
            m_put_avg = (m_put_918 + m_put_920) / 2.0

            detailed_rows.append(
                {
                    "Index": name,
                    "Date": date_str,
                    "Spot_918": s_918,
                    "Spot_920": s_920,
                    "Spot_Avg": spot_avg,
                    "ATM_Strike": K_atm,
                    "Prev_VIX": vix_val,
                    "Weekly_Expiry": weekly_exp.isoformat(),
                    "Weekly_Days": (weekly_exp - d_obj).days,
                    "W_Call_918": w_call_918,
                    "W_Call_920": w_call_920,
                    "W_Call_Avg": w_call_avg,
                    "W_Put_918": w_put_918,
                    "W_Put_920": w_put_920,
                    "W_Put_Avg": w_put_avg,
                    "Monthly_Expiry": monthly_exp.isoformat(),
                    "Monthly_Days": (monthly_exp - d_obj).days,
                    "M_Call_918": m_call_918,
                    "M_Call_920": m_call_920,
                    "M_Call_Avg": m_call_avg,
                    "M_Put_918": m_put_918,
                    "M_Put_920": m_put_920,
                    "M_Put_Avg": m_put_avg,
                }
            )

    df_results = pd.DataFrame(detailed_rows)

    # Save results to CSV
    os.makedirs("data", exist_ok=True)
    csv_path = "data/historical_average_bids.csv"
    df_results.to_csv(csv_path, index=False)
    print(f"\nSaved detailed historical estimations to {csv_path}\n")

    # Print summaries
    for idx_name in indices:
        df_idx = df_results[df_results["Index"] == idx_name]
        if df_idx.empty:
            continue

        print("\n" + "=" * 105)
        print(f" SUMMARY FOR {idx_name.upper()}")
        print("=" * 105)
        print(
            f"{'Date':^10} | {'Spot Avg':^10} | {'ATM Strike':^10} | {'VIX':^6} | {'W Call Avg':^11} | {'W Put Avg':^11} | {'M Call Avg':^11} | {'M Put Avg':^11} |"
        )
        print("-" * 105)
        for _, row in df_idx.iterrows():
            print(
                f"{row['Date']:^10} | {row['Spot_Avg']:^10.2f} | {row['ATM_Strike']:^10} | {row['Prev_VIX']:^6.2f} | {row['W_Call_Avg']:^11.2f} | {row['W_Put_Avg']:^11.2f} | {row['M_Call_Avg']:^11.2f} | {row['M_Put_Avg']:^11.2f} |"
            )
        print("-" * 105)

        # Calculate index averages
        mean_w_call = df_idx["W_Call_Avg"].mean()
        mean_w_put = df_idx["W_Put_Avg"].mean()
        mean_m_call = df_idx["M_Call_Avg"].mean()
        mean_m_put = df_idx["M_Put_Avg"].mean()

        print(
            f"{'OVERALL AVERAGE':^23} | {'':^10} | {'':^6} | {mean_w_call:^11.2f} | {mean_w_put:^11.2f} | {mean_m_call:^11.2f} | {mean_m_put:^11.2f} |"
        )
        print("=" * 105)


if __name__ == "__main__":
    main()
