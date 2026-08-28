"""
Execution Policy and NO_TRADE 6-Gate Decision Module
for Same-Day (T) Options Prediction Engine.
"""

from typing import Any


def evaluate_trade_eligibility(
    index_name: str,
    p_final_call: float,
    p_final_put: float,
    bayes_lower: float,
    bayes_upper: float,
    bayes_n_eff: float,
    india_vix_level: float | None = None,
    vix_is_fresh: bool = True,
    pivot_pos: float | None = None,
    pivot_s1: float | None = None,
    pivot_r1: float | None = None,
    open_price: float | None = None,
    baseline_signal: str = "UNDECIDED",
    missing_critical_sources: list[str] | None = None,
    conf_threshold: float = 0.55,
    edge_threshold: float = 0.02,
    max_interval_width: float = 0.35,
    min_n_eff: float = 3.0,
) -> dict[str, Any]:
    """
    Evaluates 6 NO_TRADE decision gates for trade eligibility.
    Always returns direction ('CALL'/'PUT') and final confidence regardless of eligibility.
    """
    if missing_critical_sources is None:
        missing_critical_sources = []

    # Direction and primary confidence
    direction = "CALL" if p_final_call >= p_final_put else "PUT"
    final_confidence = max(p_final_call, p_final_put)

    reasons = []

    # Helper to normalize direction
    base_upper = str(baseline_signal).upper()
    if "CALL" in base_upper or "UP" in base_upper:
        norm_base = "CALL"
    elif "PUT" in base_upper or "DOWN" in base_upper:
        norm_base = "PUT"
    else:
        norm_base = "UNDECIDED"

    # Gate 0: Model Agreement Check (Mathematical/Baseline vs ML/Bayesian Direction)
    # Consensus (Directional Tie-Breaker) is enforced ONLY for Nifty 50 based on Experiment 4 results
    is_nifty50 = str(index_name).strip() in ["Nifty 50", "^NSEI", "NSE 50"]
    model_agreement_passed = True
    if is_nifty50 and norm_base in ["CALL", "PUT"]:
        model_agreement_passed = direction == norm_base
        if not model_agreement_passed:
            reasons.append(f"MODEL_DISAGREEMENT (ML={direction} vs Math/Baseline={norm_base})")

    # Gate 1: Confidence Check
    conf_passed = final_confidence >= conf_threshold
    if not conf_passed:
        reasons.append(f"LOW_CONFIDENCE ({final_confidence:.3f} < {conf_threshold})")

    # Gate 2: VIX Risk Check
    vix_passed = True
    vix_rule = "Pass"
    if india_vix_level is not None:
        if india_vix_level >= 35.0:
            vix_passed = False
            vix_rule = f"EXTREME_VIX ({india_vix_level:.1f} >= 35.0)"
        elif index_name in ["NSE Midcap", "Nifty Midcap 50"]:
            if india_vix_level >= 16.0 and direction == "PUT":
                vix_passed = False
                vix_rule = f"MIDCAP_VIX_HIGH_PUT (VIX {india_vix_level:.1f} >= 16.0)"
            elif india_vix_level < 16.0 and direction == "CALL":
                vix_passed = False
                vix_rule = f"MIDCAP_VIX_LOW_CALL (VIX {india_vix_level:.1f} < 16.0)"
    if not vix_is_fresh:
        vix_passed = False
        vix_rule = "VIX_NOT_FRESH"

    if not vix_passed:
        reasons.append(f"VIX_RISK ({vix_rule})")

    # Gate 3: Support / Resistance (Pivot) Check
    pivot_passed = True
    pivot_rule = "Pass"
    if pivot_pos is not None:
        if index_name in ["Nifty 50", "^NSEI"] and direction == "PUT" and pivot_pos > 0.15:
            pivot_passed = False
            pivot_rule = f"NIFTY_PUT_POS_TOO_HIGH (pos={pivot_pos:.2f} > 0.15)"
        elif (
            index_name in ["NSE Midcap", "Nifty Midcap 50", "^NSEMDCP50"]
            and direction == "CALL"
            and pivot_pos < 0.85
        ):

            pivot_passed = False
            pivot_rule = f"MIDCAP_CALL_POS_TOO_LOW (pos={pivot_pos:.2f} < 0.85)"
        elif pivot_pos < -0.20 or pivot_pos > 1.20:
            pivot_passed = False
            pivot_rule = f"EXTREME_PIVOT_OUTLIER (pos={pivot_pos:.2f})"

    if not pivot_passed:
        reasons.append(f"PIVOT_FILTER ({pivot_rule})")

    # Gate 4: Posterior Quality Check
    interval_width = bayes_upper - bayes_lower
    posterior_passed = (interval_width <= max_interval_width) and (bayes_n_eff >= min_n_eff)
    if not posterior_passed:
        reasons.append(
            f"POSTERIOR_UNCERTAINTY (width={interval_width:.2f}, n_eff={bayes_n_eff:.1f})"
        )

    # Gate 5: Net Edge Check
    estimated_edge = abs(final_confidence - 0.5)
    edge_passed = estimated_edge >= edge_threshold
    if not edge_passed:
        reasons.append(f"INSUFFICIENT_EDGE ({estimated_edge:.3f} < {edge_threshold})")

    # Gate 6: Source Freshness Check
    freshness_passed = len(missing_critical_sources) == 0
    if not freshness_passed:
        reasons.append(f"SOURCE_STALE (missing: {', '.join(missing_critical_sources)})")

    # Overall eligibility
    eligible = (
        model_agreement_passed
        and conf_passed
        and vix_passed
        and pivot_passed
        and posterior_passed
        and edge_passed
        and freshness_passed
    )

    no_trade_reason = " | ".join(reasons) if reasons else None

    return {
        "eligible": eligible,
        "direction": direction,
        "final_confidence": final_confidence,
        "model_agreement": model_agreement_passed,
        "baseline_direction": norm_base,
        "gate_results": {
            "model_agreement_check": {
                "passed": model_agreement_passed,
                "ml_direction": direction,
                "baseline_direction": norm_base,
            },
            "confidence_check": {
                "passed": conf_passed,
                "value": final_confidence,
                "threshold": conf_threshold,
            },
            "vix_check": {
                "passed": vix_passed,
                "vix_level": india_vix_level if india_vix_level is not None else 0.0,
                "rule": vix_rule,
            },
            "support_resistance_check": {
                "passed": pivot_passed,
                "pos": pivot_pos if pivot_pos is not None else 0.0,
                "rule": pivot_rule,
            },
            "posterior_quality_check": {
                "passed": posterior_passed,
                "interval_width": interval_width,
                "n_eff": bayes_n_eff,
            },
            "edge_check": {
                "passed": edge_passed,
                "estimated_edge": estimated_edge,
                "cost_threshold": edge_threshold,
            },
            "source_freshness_check": {
                "passed": freshness_passed,
                "missing": missing_critical_sources,
            },
        },
        "no_trade_reason": no_trade_reason,
    }
