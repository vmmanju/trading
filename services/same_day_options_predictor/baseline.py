"""
Baseline Mathematical Scoring Engine for Same-Day (T) Options Prediction.
Extracted from app/assistant/function_registry.py.

Provides linear tail scoring and Support/Resistance (pivot) multipliers
for Nifty 50, Nifty Midcap 50, Bank Nifty, and SENSEX.
"""

from typing import Any

from services.confidence_classifier import classify_empirical_confidence

# Tail parameters for all 4 indices (hardcoded from tail analysis including GIFT Nifty)
NSE50_PARAMS: dict[str, dict[str, Any]] = {
    "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0171), "call_coeff": 0.2000, "put_coeff": 0.1000},
    "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
    "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1000, "put_coeff": 0.0500},
    "Hang Seng Overnight": {
        "neg_range": (-0.0197, 0.0132),
        "call_coeff": 0.3000,
        "put_coeff": 0.1000,
    },
    "GIFT Nifty Overnight": {
        "neg_range": (-0.0214, 0.0308),
        "call_coeff": 0.2500,
        "put_coeff": 0.2000,
    },
    "Iran War Sentiment": {
        "neg_range": (-1.0000, 2.0000),
        "call_coeff": 0.0000,
        "put_coeff": 0.2000,
    },
    "FII Net Daily Change": {
        "neg_range": (-2743.76, 6478.17),
        "call_coeff": 0.0500,
        "put_coeff": 0.2000,
    },
    "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
}

MIDCAP_PARAMS: dict[str, dict[str, Any]] = {
    "NASDAQ Overnight": {"neg_range": (-0.0201, 0.0218), "call_coeff": 0.1500, "put_coeff": 0.1000},
    "US Bond Yields": {"neg_range": (-0.0251, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
    "Crude Oil Price": {"neg_range": (-0.0784, 0.1156), "call_coeff": 0.1500, "put_coeff": 0.1500},
    "Hang Seng Overnight": {
        "neg_range": (-0.0100, 0.0146),
        "call_coeff": 0.3000,
        "put_coeff": 0.4000,
    },
    "GIFT Nifty Overnight": {
        "neg_range": (-0.0214, 0.0308),
        "call_coeff": 0.2000,
        "put_coeff": 0.2000,
    },
    "Prev Close Change": {
        "neg_range": (-0.0326, 0.0172),
        "call_coeff": 0.1000,
        "put_coeff": 0.0000,
    },
    "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
}

BANKNIFTY_PARAMS: dict[str, dict[str, Any]] = {
    "NASDAQ Overnight": {"neg_range": (-0.0151, 0.0171), "call_coeff": 0.1500, "put_coeff": 0.2500},
    "US Bond Yields": {"neg_range": (-0.0215, 0.0226), "call_coeff": 0.0000, "put_coeff": 0.1000},
    "Crude Oil Price": {"neg_range": (-0.1024, 0.1156), "call_coeff": 0.1000, "put_coeff": 0.0400},
    "Hang Seng Overnight": {
        "neg_range": (-0.0197, 0.0087),
        "call_coeff": 0.3500,
        "put_coeff": 0.1000,
    },
    "GIFT Nifty Overnight": {
        "neg_range": (-0.0214, 0.0308),
        "call_coeff": 0.2500,
        "put_coeff": 0.2000,
    },
    "FII Net Daily Change": {
        "neg_range": (-2213.32, 6478.17),
        "call_coeff": 0.0500,
        "put_coeff": 0.2600,
    },
    "Regime Change": {"neg_range": (-0.0233, 0.0221), "call_coeff": 0.1000, "put_coeff": 0.0500},
}

SENSEX_PARAMS: dict[str, dict[str, Any]] = {
    "NASDAQ Overnight": {"neg_range": (-0.0159, 0.0280), "call_coeff": 0.1000, "put_coeff": 0.2500},
    "US Bond Yields": {"neg_range": (-0.0132, 0.0166), "call_coeff": 0.0000, "put_coeff": 0.3500},
    "Crude Oil Price": {"neg_range": (-0.0722, 0.1532), "call_coeff": 0.1000, "put_coeff": 0.0500},
    "Hang Seng Overnight": {
        "neg_range": (-0.0197, 0.0132),
        "call_coeff": 0.5500,
        "put_coeff": 0.1500,
    },
    "GIFT Nifty Overnight": {
        "neg_range": (-0.0214, 0.0308),
        "call_coeff": 0.2500,
        "put_coeff": 0.2000,
    },
    "Prev Close Change": {
        "neg_range": (-0.0326, 0.0395),
        "call_coeff": 0.0000,
        "put_coeff": 0.0000,
    },
    "FII Net Daily Change": {
        "neg_range": (-6795.7600, 10883.4800),
        "call_coeff": 0.0000,
        "put_coeff": 0.0000,
    },
    "Iran War Sentiment": {"neg_range": (-1.0, 1.0), "call_coeff": 0.0000, "put_coeff": 0.0000},
}

FINNIFTY_PARAMS: dict[str, dict[str, Any]] = {
    "NASDAQ Overnight": {"neg_range": (-0.0196, 0.0197), "call_coeff": 0.0, "put_coeff": 0.0},
    "US Bond Yields": {"neg_range": (-0.0247, 0.0227), "call_coeff": 0.0, "put_coeff": 0.0917},
    "Crude Oil Price": {"neg_range": (-0.0319, 0.0394), "call_coeff": 0.0, "put_coeff": 0.0},
    "Hang Seng Overnight": {"neg_range": (-0.0119, 0.0138), "call_coeff": 0.0, "put_coeff": 0.0},
    "GIFT Nifty Overnight": {"neg_range": (-0.0087, 0.0094), "call_coeff": 0.6349, "put_coeff": 0.5456},
    "FII Net Daily Change": {"neg_range": (-5596.75, 6258.98), "call_coeff": 0.3651, "put_coeff": 0.3627},
}

INDEX_PARAMS_MAP = {
    "Finnifty": (FINNIFTY_PARAMS, "Finnifty"),
    "Nifty 50": (NSE50_PARAMS, "Nifty 50"),
    "NSE 50": (NSE50_PARAMS, "Nifty 50"),
    "nse50": (NSE50_PARAMS, "Nifty 50"),
    "Nifty Midcap 50": (MIDCAP_PARAMS, "Nifty Midcap 50"),
    "NSE Midcap": (MIDCAP_PARAMS, "Nifty Midcap 50"),
    "midcap": (MIDCAP_PARAMS, "Nifty Midcap 50"),
    "Bank Nifty": (BANKNIFTY_PARAMS, "Bank Nifty"),
    "BANKNIFTY": (BANKNIFTY_PARAMS, "Bank Nifty"),
    "banknifty": (BANKNIFTY_PARAMS, "Bank Nifty"),
    "SENSEX": (SENSEX_PARAMS, "SENSEX"),
    "sensex": (SENSEX_PARAMS, "SENSEX"),
}


def compute_score(x: float, a: float, b: float, is_call: bool = True) -> float:
    """
    Computes linear tail score for factor shift x within range [a, b].
    For CALL (upward): maps x in [m, b] to [0.0, 1.0], clamped.
    For PUT (downward): maps x in [a, m] to [1.0, 0.0], clamped.
    """
    m = (a + b) / 2.0
    if is_call:
        return max(0.0, min(1.0, (x - m) / (b - m))) if b != m else 0.0
    else:
        return max(0.0, min(1.0, (m - x) / (m - a))) if m != a else 0.0


def compute_pivot_position(
    high: float, low: float, close: float, open_price: float
) -> float | None:
    """
    Computes the pivot relative position 'pos' = (Open - S1) / (R1 - S1).
    Used for S&R overlay and breakout filters.

    Args:
        high, low, close: t-1 OHLC values
        open_price: t Open price

    Returns:
        float position or None if range is invalid
    """
    p_pivot = (high + low + close) / 3.0
    s1_support = (2.0 * p_pivot) - high
    r1_resistance = (2.0 * p_pivot) - low
    range_width = r1_resistance - s1_support

    if range_width > 0:
        return (open_price - s1_support) / range_width
    return None


def compute_baseline_prediction(
    index_name: str,
    shifts: dict[str, float],
    pivot_pos: float | None = None,
    vix_t1: float | None = None,
    vix_is_fresh: bool = False,
) -> dict[str, Any]:
    """
    Computes baseline mathematical Call/Put score, signal, margin, confidence,
    and NO_TRADE status for a given index.

    Args:
        index_name: Name of index (e.g. 'Nifty 50', 'Bank Nifty', 'Nifty Midcap 50', 'SENSEX')
        shifts: Dict mapping factor names to shift floats
        pivot_pos: Pivot position float (Open - S1) / (R1 - S1) if available
        vix_t1: India VIX level on t-1 if available
        vix_is_fresh: Whether VIX reading is fresh

    Returns:
        Dict with keys: index_name, call_score, put_score, margin, signal, confidence,
        no_trade_triggered, warning_msg, factor_contributions, parameter_version
    """
    if index_name not in INDEX_PARAMS_MAP:
        raise ValueError(
            f"Unknown index name '{index_name}'. Must be one of {list(INDEX_PARAMS_MAP.keys())}"
        )

    params, canonical_name = INDEX_PARAMS_MAP[index_name]

    call_score, put_score = 0.0, 0.0
    factor_contributions = []

    for factor, p in params.items():
        x = shifts.get(factor, 0.0)
        a, b = p["neg_range"]
        cs = compute_score(x, a, b, is_call=True)
        ps = compute_score(x, a, b, is_call=False)
        cc = p["call_coeff"] * cs
        pc = p["put_coeff"] * ps
        call_score += cc
        put_score += pc
        factor_contributions.append(
            {
                "factor": factor,
                "shift": round(x, 4),
                "call_score": round(cs, 4),
                "put_score": round(ps, 4),
                "call_contrib": round(cc, 4),
                "put_contrib": round(pc, 4),
            }
        )

    # Apply S&R pivot multipliers for Nifty 50 and SENSEX if pivot_pos is supplied
    call_mul, put_mul = 1.0, 1.0
    if pivot_pos is not None and canonical_name in ["Nifty 50", "SENSEX"]:
        pos_clamped = max(0.0, min(1.0, pivot_pos))
        call_mul = pos_clamped
        put_mul = 1.0 - pos_clamped
        call_score *= call_mul
        put_score *= put_mul
        for item in factor_contributions:
            item["call_contrib"] = round(item["call_contrib"] * call_mul, 4)
            item["put_contrib"] = round(item["put_contrib"] * put_mul, 4)

    # Determine direction signal
    if call_score > put_score:
        signal = "CALL (UP)"
    elif put_score > call_score:
        signal = "PUT (DOWN)"
    else:
        signal = "UNDECIDED"

    margin = abs(call_score - put_score)
    raw_sig = "CALL" if "CALL" in signal else ("PUT" if "PUT" in signal else "UNDECIDED")

    conf_raw, low_no_trade = classify_empirical_confidence(
        canonical_name, raw_sig, call_score - put_score
    )

    # Evaluate NO_TRADE conditions & warnings
    warning_msg = None
    sr_no_trade = False

    if canonical_name == "Nifty 50":
        if signal == "CALL (UP)" and pivot_pos is not None and pivot_pos < 0.75:
            sr_no_trade = True
            warning_msg = "CALL signal generated but index opened below breakout threshold (Pos < 0.75), exposing trade to resistance rejection risk."
        elif signal == "PUT (DOWN)" and pivot_pos is not None and pivot_pos > 0.15:
            sr_no_trade = True
            warning_msg = "PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
    elif canonical_name == "Nifty Midcap 50":
        if signal == "CALL (UP)" and pivot_pos is not None and pivot_pos < 0.85:
            sr_no_trade = True
            warning_msg = "CALL predicted but index opened below breakout threshold (Pos < 0.85), exposing trade to resistance rejection risk."
        elif vix_t1 is not None and vix_is_fresh and vix_t1 >= 16.0 and "PUT" in signal:
            warning_msg = "VIX >= 16 there could be a bullish reversal."
        elif vix_t1 is not None and vix_is_fresh and vix_t1 < 16.0 and "CALL" in signal:
            warning_msg = "VIX < 16, there could be bearish reversal."
    elif canonical_name == "Bank Nifty":
        if signal == "PUT (DOWN)" and pivot_pos is not None and pivot_pos > 0.15:
            sr_no_trade = True
            warning_msg = "PUT predicted but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."

    no_trade_triggered = low_no_trade or sr_no_trade
    if low_no_trade and not warning_msg:
        warning_msg = "Trade suppressed due to LOW empirical confidence level."

    final_confidence = "NO TRADE" if no_trade_triggered else conf_raw

    return {
        "index_name": canonical_name,
        "call_score": round(call_score, 4),
        "put_score": round(put_score, 4),
        "margin": round(margin, 4),
        "signal": signal,
        "confidence": final_confidence,
        "no_trade_triggered": no_trade_triggered,
        "warning_msg": warning_msg,
        "factor_contributions": factor_contributions,
        "parameter_version": "100day_tail_v1",
    }
