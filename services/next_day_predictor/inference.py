import os
import pickle
import sys

import numpy as np
import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.next_day_predictor.features import (
    DEFAULT_DB_PATH,
    build_canonical_dataset,
    get_feature_cols,
)
from services.next_day_predictor.model import (
    BayesianPatternModel,
    LogitFusionModel,
    MLProbabilityModel,
)

# Model cache directory
_CACHE_DIR = os.path.join(_project_root, "data", "model_cache")


def _cache_path(idx_name: str) -> str:
    """Returns the file path for a cached model state for a given index."""
    safe_name = idx_name.replace(" ", "_").lower()
    return os.path.join(_CACHE_DIR, f"ndp_{safe_name}_state.pkl")


def _save_model_cache(
    idx_name: str, ml_model, bayes_model, trained_up_to: str, use_bayes: bool = False
):
    """Persists fitted ML model + optional Bayesian state to disk."""
    os.makedirs(_CACHE_DIR, exist_ok=True)
    state = {
        "ml_pipeline": ml_model.pipeline,
        "ml_classes": ml_model.classes_,
        "use_bayes": use_bayes,
        "bayes_patterns": bayes_model.patterns if bayes_model else None,
        "bayes_alpha_prior": bayes_model.alpha_prior if bayes_model else None,
        "bayes_beta_prior": bayes_model.beta_prior if bayes_model else None,
        "bayes_decay_factor": bayes_model.decay_factor if bayes_model else None,
        "trained_up_to": trained_up_to,
    }
    with open(_cache_path(idx_name), "wb") as f:
        pickle.dump(state, f)


def _load_model_cache(idx_name: str) -> dict | None:
    """Loads cached model state from disk, returns None if not found or corrupt."""
    path = _cache_path(idx_name)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None


def predict_next_day(
    as_of_date: str | None = None,
    db_path: str = DEFAULT_DB_PATH,
    confidence_threshold: float = 0.55,
    use_cache: bool = True,
    use_bayes: bool = False,
    model_type: str = "logreg",
    lookback_n: int = 4
) -> dict:
    """
    Production real-time inference pipeline for Next-Day Options Predictor using Candidate 6
    (4-Day Lookback, Calibrated LogReg, ML-Only, Overnight Gap Target).

    Args:
        as_of_date: Optional ISO date string to use as "today". Defaults to latest in DB.
        db_path: Path to indices_history.db.
        confidence_threshold: Minimum probability to trigger a CALL or PUT signal.
        use_cache: If True, attempts to load cached ML models from disk.
                   Re-trains only if the cache is stale (trained on an older date).
        use_bayes: If False (default, Candidate 6), relies purely on ML probabilities without Bayesian priors.

    Returns structured predictions dictionary for all 4 target indices.
    """
    feature_cols = get_feature_cols(lookback_n=lookback_n, include_macro=True)

    # 1. Build canonical dataset up to present
    df_canon, report = build_canonical_dataset(db_path=db_path, start_date="2015-01-01")

    if df_canon.empty:
        raise ValueError("Canonical dataset is empty. Cannot generate predictions.")

    # Override target to predict Overnight Gap (Close to Open)
    df_canon["gap_return"] = (df_canon["target_open_t1"] - df_canon["close"]) / df_canon["close"]
    df_canon["target_binary_t1"] = np.where(df_canon["gap_return"] > 0, "CALL", "PUT")
    df_canon.loc[df_canon["target_open_t1"].isna(), "target_binary_t1"] = np.nan

    if as_of_date:
        as_of_dt = pd.to_datetime(as_of_date)
        df_canon = df_canon[df_canon["date"] <= as_of_dt].copy()

    latest_date = df_canon["date"].max()
    latest_date_str = latest_date.strftime("%Y-%m-%d")

    predictions = {}

    # 2. Predict for each target index
    for idx_name in ["Nifty 50", "Bank Nifty", "Finnifty", "NSE Midcap", "SENSEX"]:
        sub = (
            df_canon[df_canon["index_name"] == idx_name].sort_values("date").reset_index(drop=True)
        )
        if sub.empty:
            continue

        # Target row is the latest available trading date t
        target_idx = sub.index[sub["date"] == latest_date]
        if len(target_idx) == 0:
            print(f"Warning: {idx_name} missing data for latest date {latest_date_str}")
            continue

        t_pos = int(target_idx[0])
        if t_pos < 100:
            print(f"Warning: {idx_name} has insufficient historical sessions ({t_pos} < 100)")
            continue

        # 3. Try loading cached model state
        ml_model = None
        bayes_model = None
        cache_hit = False

        if use_cache:
            cached = _load_model_cache(idx_name)
            if (
                cached
                and cached.get("trained_up_to") == latest_date_str
                and cached.get("use_bayes", False) == use_bayes
            ):
                ml_model = MLProbabilityModel(model_type=model_type, calibrate=False)
                ml_model.pipeline = cached["ml_pipeline"]
                ml_model.classes_ = cached["ml_classes"]

                if use_bayes and cached.get("bayes_patterns") is not None:
                    bayes_model = BayesianPatternModel(
                        alpha_prior=cached["bayes_alpha_prior"],
                        beta_prior=cached["bayes_beta_prior"],
                        decay_factor=cached["bayes_decay_factor"],
                    )
                    bayes_model.patterns = cached["bayes_patterns"]
                cache_hit = True

        # 4. If no valid cache, train from scratch
        if not cache_hit:
            # Historical training data strictly before session t (rows 0 to t_pos-1)
            train_df = sub.iloc[0:t_pos].dropna(subset=["target_binary_t1"] + feature_cols)

            X_train = np.asarray(train_df[feature_cols].values, dtype=float)
            y_train = np.asarray(train_df["target_binary_t1"].values, dtype=str)

            if len(np.unique(y_train)) < 2:
                continue

            # Fit Stage 1 ML Model (Gradient Boosted Trees, Uncalibrated to preserve 0.5 prior)
            ml_model = MLProbabilityModel(model_type=model_type, calibrate=False)
            ml_model.fit(X_train, y_train)

            # Build & Pre-warm Stage 2 Bayesian Pattern Model only if use_bayes is True
            if use_bayes:
                bayes_model = BayesianPatternModel(alpha_prior=8.0, beta_prior=8.0, decay_factor=0.98)
                for k in range(t_pos):
                    row_k = sub.iloc[k]
                    pattern_k = tuple(
                        row_k["dir_0" if lag == 0 else f"dir_lag_{lag}"] for lag in range(lookback_n)
                    )
                    actual_k = row_k["target_binary_t1"]
                    if pd.notna(actual_k):
                        bayes_model.update(pattern_k, actual_k == "CALL")
            else:
                bayes_model = None

            # Persist to cache for next call
            if use_cache:
                _save_model_cache(
                    idx_name, ml_model, bayes_model, latest_date_str, use_bayes=use_bayes
                )

        # 5. Extract Session t Test Features
        latest_row = sub.iloc[t_pos]
        X_test = np.asarray(latest_row[feature_cols].values, dtype=float).reshape(1, -1)

        if np.isnan(X_test).any():
            print(f"Warning: NaNs in feature vector for {idx_name} on {latest_date_str}")
            continue

        probs_df = ml_model.predict_proba(X_test)
        p_ml_call = float(probs_df["CALL"].iloc[0]) if "CALL" in probs_df.columns else 0.5
        p_ml_put = (
            float(probs_df["PUT"].iloc[0]) if "PUT" in probs_df.columns else (1.0 - p_ml_call)
        )

        # 6. Apply Bayesian Fusion if enabled, otherwise use ML probabilities directly
        pattern_test = tuple(
            latest_row["dir_0" if lag == 0 else f"dir_lag_{lag}"] for lag in range(lookback_n)
        )

        if use_bayes and bayes_model is not None:
            p_bayes_call, b_low, b_high = bayes_model.get_posterior(pattern_test)
            fusion = LogitFusionModel(weight_ml=0.5)
            p_final_call = fusion.fuse(p_ml_call, p_bayes_call)
            p_final_put = 1.0 - p_final_call
        else:
            p_bayes_call, b_low, b_high = p_ml_call, 0.0, 1.0
            p_final_call = p_ml_call
            p_final_put = p_ml_put

        # 7. Apply Decision Policy
        if p_final_call >= confidence_threshold and p_final_call > p_final_put:
            signal = "CALL"
            confidence = p_final_call
        elif p_final_put >= confidence_threshold and p_final_put > p_final_call:
            signal = "PUT"
            confidence = p_final_put
        else:
            signal = "NO_TRADE"
            confidence = max(p_final_call, p_final_put)

        predictions[idx_name] = {
            "as_of_date": latest_date_str,
            "predict_for_date": "NEXT_TRADING_DAY",
            "signal": signal,
            "confidence": round(float(confidence), 4),
            "p_call": round(float(p_final_call), 4),
            "p_put": round(float(p_final_put), 4),
            "p_ml_call": round(float(p_ml_call), 4),
            "p_bayes_call": round(float(p_bayes_call), 4) if use_bayes else None,
            "bayes_credible_lower": round(float(b_low), 4) if use_bayes else None,
            "bayes_credible_upper": round(float(b_high), 4) if use_bayes else None,
            "use_bayes": use_bayes,
            "pattern_sequence": [int(x) for x in pattern_test if pd.notna(x)],
            "close_price": float(latest_row["close"]),
            "open_price": float(latest_row["open"]),
            "cache_hit": cache_hit,
        }

    model_version = (
        "Candidate_7_4Day_ML_Bayes_GBT_GapTarget_v1" if use_bayes else "Candidate_4Day_ML_Only_GBT_GapTarget_v1"
    )

    return {
        "as_of_date": latest_date_str,
        "model_version": model_version,
        "predictions": predictions,
    }


if __name__ == "__main__":
    import time

    print("Testing real-time production inference pipeline...")

    # First call — cold (trains from scratch)
    t0 = time.time()
    res = predict_next_day(use_cache=True)
    t1 = time.time()
    print(f"\nCold inference completed in {t1 - t0:.2f}s (as of {res['as_of_date']}):")
    for idx_name, pred in res["predictions"].items():
        hit = "CACHE" if pred.get("cache_hit") else "TRAIN"
        print(
            f"  * {idx_name:12s} -> [{hit}] Signal: {pred['signal']:8s} | Conf: {pred['confidence']*100:.1f}%"
        )

    # Second call — warm (loads from cache)
    t2 = time.time()
    res2 = predict_next_day(use_cache=True)
    t3 = time.time()
    print(f"\nWarm inference completed in {t3 - t2:.2f}s (as of {res2['as_of_date']}):")
    for idx_name, pred in res2["predictions"].items():
        hit = "CACHE" if pred.get("cache_hit") else "TRAIN"
        print(
            f"  * {idx_name:12s} -> [{hit}] Signal: {pred['signal']:8s} | Conf: {pred['confidence']*100:.1f}%"
        )
