"""
Production Inference Pipeline for Same-Day (T) Options Predictor.
Coordinates dataset building, model cache loading/training, ML + Bayesian logit fusion,
and 6-gate execution policy eligibility evaluation.
"""

import os
import pickle
import sys
from typing import Any

import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.same_day_options_predictor.execution_policy import evaluate_trade_eligibility
from services.same_day_options_predictor.features import (
    DEFAULT_DB_PATH,
    build_same_day_dataset,
    get_feature_cols,
)
from services.same_day_options_predictor.model import (
    SameDayBayesianModel,
    SameDayFusionModel,
    SameDayMLModel,
    extract_pattern_key,
)

_CACHE_DIR = os.path.join(_project_root, "data", "model_cache")


def _cache_path(idx_name: str) -> str:
    """Returns file path for cached same-day model state for a given index."""
    safe_name = idx_name.replace(" ", "_").lower()
    return os.path.join(_CACHE_DIR, f"sdt_{safe_name}_state.pkl")


def _save_model_cache(
    idx_name: str, ml_model: SameDayMLModel, bayes_model: SameDayBayesianModel, trained_up_to: str
):
    """Persists fitted ML model and Bayesian pattern counts to disk."""
    os.makedirs(_CACHE_DIR, exist_ok=True)
    state = {
        "ml_pipeline": ml_model.pipeline,
        "ml_classes": ml_model.classes_,
        "bayes_patterns": bayes_model.patterns,
        "bayes_alpha_prior": bayes_model.alpha_prior,
        "bayes_beta_prior": bayes_model.beta_prior,
        "bayes_decay_factor": bayes_model.decay_factor,
        "trained_up_to": trained_up_to,
    }
    with open(_cache_path(idx_name), "wb") as f:
        pickle.dump(state, f)


def _load_model_cache(idx_name: str) -> dict[str, Any] | None:
    """Loads cached model state from disk, returns None if not found or corrupt."""
    path = _cache_path(idx_name)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None


def predict_same_day(
    as_of_date: str | None = None,
    db_path: str = DEFAULT_DB_PATH,
    use_cache: bool = True,
    conf_threshold: float = 0.55,
    min_train_sessions: int = 120,
) -> dict[str, Any]:
    """
    Production real-time inference pipeline for Same-Day (T) Options Predictor.

    Args:
        as_of_date: Optional ISO date string ('YYYY-MM-DD'). Defaults to latest date in DB.
        db_path: Path to indices_history.db SQLite database.
        use_cache: If True, uses cached trained models if available up to as_of_date.
        conf_threshold: Minimum confidence threshold for execution policy.
        min_train_sessions: Minimum training rows required (default 120).

    Returns:
        Dict[str, Any] containing structured predictions for all target indices.
    """
    feature_cols = get_feature_cols()

    # 1. Build historical feature dataset
    df_dataset, _ = build_same_day_dataset(db_path=db_path, start_date="2023-01-01")

    if df_dataset.empty:
        raise ValueError("Same-day feature dataset is empty. Cannot generate predictions.")

    if as_of_date:
        as_of_dt = pd.to_datetime(as_of_date)
        df_dataset = df_dataset[pd.to_datetime(df_dataset["date"]) <= as_of_dt].copy()

    if df_dataset.empty:
        raise ValueError(f"No data available on or before {as_of_date}.")

    latest_date_str = df_dataset["date"].max()

    predictions = {}
    target_indices = ["Nifty 50", "Bank Nifty", "Finnifty", "Nifty Midcap 50", "SENSEX"]

    fusion_model = SameDayFusionModel(weight_ml=0.6)

    for idx_name in target_indices:
        sub = (
            df_dataset[df_dataset["index_name"] == idx_name]
            .sort_values("date")
            .reset_index(drop=True)
        )
        if sub.empty:
            continue

        target_idx = sub.index[sub["date"] == latest_date_str]
        if len(target_idx) == 0:
            continue

        t_pos = int(target_idx[0])
        if t_pos < min_train_sessions:
            # Insufficient sessions to train robust model
            continue

        row_t = sub.iloc[t_pos]

        ml_model = None
        bayes_model = None
        cache_hit = False

        if use_cache:
            cached = _load_model_cache(idx_name)
            if cached and cached.get("trained_up_to") == latest_date_str:
                ml_model = SameDayMLModel(c_reg=0.5, calibrate=True)
                ml_model.pipeline = cached["ml_pipeline"]
                ml_model.classes_ = cached["ml_classes"]

                bayes_model = SameDayBayesianModel(
                    alpha_prior=cached["bayes_alpha_prior"],
                    beta_prior=cached["bayes_beta_prior"],
                    decay_factor=cached["bayes_decay_factor"],
                )
                bayes_model.patterns = cached["bayes_patterns"]
                cache_hit = True

        if ml_model is None or bayes_model is None:
            # Fit models from scratch on historical training set [0, t_pos - 1]
            train_df = sub.iloc[:t_pos].copy()

            X_train = train_df[feature_cols].values
            y_train = train_df["target_t"].values

            ml_model = SameDayMLModel(c_reg=0.5, calibrate=True)
            ml_model.fit(X_train, y_train)

            bayes_model = SameDayBayesianModel(alpha_prior=5.0, beta_prior=5.0, decay_factor=0.97)
            for _, tr_row in train_df.iterrows():
                tr_shifts = {
                    "NASDAQ Overnight": tr_row.get("nasdaq_shift", 0.0),
                    "US Bond Yields": tr_row.get("us_bond_shift", 0.0),
                    "Crude Oil Price": tr_row.get("crude_oil_shift", 0.0),
                    "Hang Seng Overnight": tr_row.get("hang_seng_shift", 0.0),
                    "FII Net Daily Change": tr_row.get("fii_net_shift", 0.0),
                    "Prev Close Change": tr_row.get("prev_close_change", 0.0),
                }
                tr_base_signal = (
                    "CALL"
                    if tr_row.get("baseline_call_score", 0.0)
                    > tr_row.get("baseline_put_score", 0.0)
                    else "PUT"
                )
                tr_key = extract_pattern_key(
                    index_name=idx_name,
                    vix_level=tr_row.get("india_vix_level", 15.0),
                    baseline_direction=tr_base_signal,
                    shifts=tr_shifts,
                )
                is_call_outcome = tr_row["target_t"] == "CALL"
                bayes_model.update(tr_key, is_call_outcome)

            _save_model_cache(idx_name, ml_model, bayes_model, latest_date_str)

        # Predict on day t
        X_target = row_t[feature_cols].values.reshape(1, -1)
        df_ml_probs = ml_model.predict_proba(X_target)
        p_ml_call = float(df_ml_probs["CALL"].iloc[0])

        target_shifts = {
            "NASDAQ Overnight": row_t.get("nasdaq_shift", 0.0),
            "US Bond Yields": row_t.get("us_bond_shift", 0.0),
            "Crude Oil Price": row_t.get("crude_oil_shift", 0.0),
            "Hang Seng Overnight": row_t.get("hang_seng_shift", 0.0),
            "FII Net Daily Change": row_t.get("fii_net_shift", 0.0),
            "Prev Close Change": row_t.get("prev_close_change", 0.0),
        }
        base_call = float(row_t.get("baseline_call_score", 0.0))
        base_put = float(row_t.get("baseline_put_score", 0.0))
        base_signal = (
            "CALL" if base_call > base_put else ("PUT" if base_put > base_call else "UNDECIDED")
        )

        target_key = extract_pattern_key(
            index_name=idx_name,
            vix_level=row_t.get("india_vix_level", 15.0),
            baseline_direction=base_signal,
            shifts=target_shifts,
        )

        post = bayes_model.get_posterior(target_key)
        p_bayes_call = float(post["p_bayes_call"])

        fused = fusion_model.fuse(p_ml_call=p_ml_call, p_bayes_call=p_bayes_call)
        p_call = float(fused["p_call"])
        p_put = float(fused["p_put"])

        # Determine missing critical sources
        missing_sources = []
        if pd.isna(row_t.get("nasdaq_shift")):
            missing_sources.append("NASDAQ")
        if pd.isna(row_t.get("open_t")):
            missing_sources.append("OPEN_PRICE")

        # Evaluate eligibility via Phase 4 execution policy
        eligibility = evaluate_trade_eligibility(
            index_name=idx_name,
            p_final_call=p_call,
            p_final_put=p_put,
            bayes_lower=post["ci_lower"],
            bayes_upper=post["ci_upper"],
            bayes_n_eff=post["n_eff"],
            india_vix_level=row_t.get("india_vix_level"),
            vix_is_fresh=True,
            pivot_pos=row_t.get("pivot_pos"),
            open_price=row_t.get("open_t"),
            baseline_signal=base_signal,
            missing_critical_sources=missing_sources,
            conf_threshold=conf_threshold,
        )

        direction = eligibility["direction"]
        is_eligible = eligibility["eligible"]
        final_signal = direction if is_eligible else "NO_TRADE"

        predictions[idx_name] = {
            "signal": final_signal,
            "direction": direction,
            "confidence": eligibility["final_confidence"],
            "model_agreement": eligibility.get("model_agreement", True),
            "p_call": p_call,
            "p_put": p_put,
            "p_ml_call": p_ml_call,
            "p_bayes_call": p_bayes_call,
            "bayes_credible_lower": post["ci_lower"],
            "bayes_credible_upper": post["ci_upper"],
            "bayes_n_eff": post["n_eff"],
            "baseline_signal": base_signal,
            "baseline_call_score": base_call,
            "baseline_put_score": base_put,
            "no_trade_reason": eligibility["no_trade_reason"],
            "gate_results": eligibility["gate_results"],
            "open_price": float(row_t.get("open_t", 0.0)),
            "pivot_pos": (
                float(row_t.get("pivot_pos", 0.0)) if not pd.isna(row_t.get("pivot_pos")) else None
            ),
            "cache_hit": cache_hit,
        }

    return {
        "as_of_date": latest_date_str,
        "model_version": "SameDay_BinaryML_Bayes_v1",
        "engine_name": "same_day_t",
        "predictions": predictions,
    }
