import math
import time
from typing import Any
import pandas as pd


def _z_to_0_100(value: Any) -> float:
    try:
        z = float(value)
    except (TypeError, ValueError):
        z = 0.0
    return round(50.0 * (1.0 + math.erf(z / math.sqrt(2.0))), 2)


def _vol_risk_to_0_100(value: Any) -> float:
    """Factor volatility_score is inverted: lower is riskier volatility."""
    return round(100.0 - _z_to_0_100(value), 2)


def _rank_to_0_100(rank: Any, total: int) -> float:
    try:
        rank_int = int(rank)
    except (TypeError, ValueError):
        return 50.0
    if total <= 1:
        return 50.0
    return round(max(0.0, min(100.0, 100.0 * (1.0 - (rank_int - 1) / (total - 1)))), 2)


def _add_display_scores(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    out = df.copy()
    total = len(out)
    if "rank" in out.columns:
        out["composite_display_score"] = out["rank"].apply(lambda r: _rank_to_0_100(r, total))
    elif "composite_score" in out.columns:
        out["composite_display_score"] = out["composite_score"].apply(_z_to_0_100)
    if "volatility_score" in out.columns:
        out["vol_risk_display_score"] = out["volatility_score"].apply(_vol_risk_to_0_100)
    return out


def _recommendation_color(rec: str) -> str:
    if rec in ("Strong Buy", "Buy"):
        return "green"
    if rec == "Hold":
        return "#CCCC00"
    if rec == "Reduce":
        return "orange"
    if rec == "Avoid":
        return "red"
    return "gray"


def _interp_text(factor: str, beta: float) -> str:
    """Return a one-line human interpretation of a factor coefficient sign."""
    if abs(beta) < 1e-6:
        return f"**{factor.capitalize()}** coefficient ≈ 0 — no systematic bias detected."
    interpretations: dict[str, tuple[str, str]] = {
        "momentum": (
            "Model *underestimates* high-momentum stocks — actual returns exceed prediction.",
            "Model *overestimates* high-momentum stocks — actual returns trail prediction.",
        ),
        "quality": (
            "Model *underestimates* high-quality stocks.",
            "Model *overestimates* high-quality stocks.",
        ),
        "value": (
            "Model *underestimates* high-value stocks.",
            "Model *overestimates* high-value stocks.",
        ),
        "volatility": (
            "Model *underestimates* high-volatility stocks — riskier than priced.",
            "Model *overestimates* high-volatility stocks — less risky than priced.",
        ),
    }
    pos_text, neg_text = interpretations.get(
        factor, ("Positive bias detected.", "Negative bias detected.")
    )
    return pos_text if beta > 0 else neg_text


def _log_execution_time(task_name: str, start_time: float) -> None:
    elapsed = time.time() - start_time
    mp_flag = True
    try:
        import streamlit as st
        mp_flag = st.session_state.get("use_multiprocessing", True)
    except Exception:
        pass
    msg = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Task: {task_name} | Multiprocessing: {mp_flag} | Time: {elapsed:.2f}s"
    print(msg)
    try:
        with open("analysis_times.log", "a") as f:
            f.write(msg + "\n")
    except Exception:
        pass
