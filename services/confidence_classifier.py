def classify_empirical_confidence(
    index_name: str, signal: str, signed_margin: float
) -> tuple[str, bool]:
    """
    Classifies prediction confidence based on recommended contiguous cumulative margin thresholds.

    Classification Rules (Win Rate >= 50% Rule):
    - HIGH: Peak empirical accuracy contiguous range.
    - MEDIUM: Solid tradeable accuracy contiguous range (Win Rate >= 50%).
    - LOW: Weak margin or gap-fill over-extension decay range (Win Rate < 50%), triggers NO TRADE.

    Returns:
        tuple[str, bool]: (confidence_level, is_low_confidence_no_trade)
    """
    abs_m = abs(signed_margin)

    # Normalize index name
    norm_idx = index_name.strip()
    if norm_idx in [
        "NSE Midcap",
        "Midcap",
        "Nifty Midcap 50",
        "Nifty Midcap Select",
        "NIFTY MID SELECT",
        "NIFTY_MID_SELECT.NS",
        "MIDCPNIFTY",
    ]:
        norm_idx = "Nifty Midcap 50"
    elif norm_idx in ["Nifty 50", "NSE 50", "NIFTY"]:
        norm_idx = "Nifty 50"
    elif norm_idx in ["Bank Nifty", "BANKNIFTY"]:
        norm_idx = "Bank Nifty"

    if norm_idx == "Nifty 50":
        if signal == "CALL":
            if 0.25 <= abs_m < 0.45:
                return "HIGH", False
            elif 0.20 <= abs_m < 0.25:
                return "MEDIUM", False
            else:
                return "LOW", True
        elif signal == "PUT":
            if abs_m >= 0.35:
                return "HIGH", False
            elif 0.15 <= abs_m < 0.35:
                return "MEDIUM", False
            else:
                return "LOW", True

    elif norm_idx == "Bank Nifty":
        if signal == "CALL":
            if 0.15 <= abs_m < 0.35:
                return "HIGH", False
            elif 0.05 <= abs_m < 0.15:
                return "MEDIUM", False
            else:
                return "LOW", True
        elif signal == "PUT":
            if abs_m >= 0.40:
                return "HIGH", False
            elif 0.25 <= abs_m < 0.40:
                return "MEDIUM", False
            else:
                return "LOW", True

    elif norm_idx == "Nifty Midcap 50":
        if signal == "CALL":
            if abs_m >= 0.10:
                return "HIGH", False
            elif 0.05 <= abs_m < 0.10:
                return "MEDIUM", False
            else:
                return "LOW", True
        elif signal == "PUT":
            if abs_m >= 0.35:
                return "HIGH", False
            elif 0.30 <= abs_m < 0.35:
                return "MEDIUM", False
            else:
                return "LOW", True

    elif norm_idx == "Finnifty":
        if abs_m >= 0.15:
            return "HIGH", False
        elif 0.05 <= abs_m < 0.15:
            return "MEDIUM", False
        else:
            return "LOW", True

    # Fallback for SENSEX or unmapped indices
    if abs_m >= 0.15:
        return "HIGH", False
    elif abs_m >= 0.05:
        return "MEDIUM", False
    else:
        return "LOW", True
