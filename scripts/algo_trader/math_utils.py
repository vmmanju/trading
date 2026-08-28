from datetime import timedelta

import numpy as np
from scipy.stats import norm


# Black-Scholes Option Pricing Formula
def black_scholes(S, K, T, r, sigma, option_type="CE"):
    if T <= 0:
        return max(0.0, S - K) if option_type == "CE" else max(0.0, K - S)
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    if option_type == "CE":
        return S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    else:
        return K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)


def get_weekly_expiry(d):
    days_ahead = 3 - d.weekday()
    if days_ahead < 0:
        days_ahead += 7
    return d + timedelta(days=days_ahead)


def compute_score(x, a, b, is_call=True):
    m = (a + b) / 2
    if is_call:
        if b == m:
            return 0.0
        return max(0.0, min(1.0, (x - m) / (b - m)))
    else:
        if m == a:
            return 0.0
        return max(0.0, min(1.0, (m - x) / (m - a)))
