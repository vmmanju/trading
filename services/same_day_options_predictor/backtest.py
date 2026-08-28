"""
Walk-Forward Backtesting Engine for Same-Day (T) Options Predictor.
Evaluates out-of-sample performance of the ML+Bayesian Fusion engine vs Mathematical Baseline.
"""

import os
import sys
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.same_day_options_predictor.execution_policy import evaluate_trade_eligibility
from services.same_day_options_predictor.features import get_feature_cols
from services.same_day_options_predictor.model import (
    SameDayBayesianModel,
    SameDayFusionModel,
    SameDayMLModel,
    extract_pattern_key,
)


class SameDayWalkForwardBacktester:
    """
    Expanding-window walk-forward backtester for same-day (T) options prediction models.
    """

    def __init__(
        self,
        min_train_sessions: int = 120,
        refit_interval: int = 20,
        fusion_weight: float = 0.6,
        conf_threshold: float = 0.55,
    ):
        self.min_train_sessions = min_train_sessions
        self.refit_interval = refit_interval
        self.fusion_weight = fusion_weight
        self.conf_threshold = conf_threshold

    def run_backtest(self, df_same_day: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
        """
        Runs walk-forward backtest across all indices in df_same_day.
        Returns:
            Tuple[pd.DataFrame, Dict[str, Any]]: Detailed per-day predictions DataFrame and summary metrics dict.
        """
        feature_cols = get_feature_cols()
        results = []

        df_sorted = df_same_day.sort_values("date").copy()
        fusion_model = SameDayFusionModel(weight_ml=self.fusion_weight)

        for idx_name, group in df_sorted.groupby("index_name"):
            group = group.sort_values("date").reset_index(drop=True)
            n_rows = len(group)

            # Adjust min_train_sessions if history is shorter but usable
            effective_min_train = self.min_train_sessions
            if n_rows < effective_min_train:
                if n_rows >= 40:
                    effective_min_train = int(n_rows * 0.5)
                else:
                    continue

            ml_model = None
            bayes_model = SameDayBayesianModel(alpha_prior=5.0, beta_prior=5.0, decay_factor=0.97)

            # 1. Pre-warm Bayesian model on initial training set
            for k in range(effective_min_train):
                row_k = group.iloc[k]
                k_shifts = {
                    "NASDAQ Overnight": row_k.get("nasdaq_shift", 0.0),
                    "US Bond Yields": row_k.get("us_bond_shift", 0.0),
                    "Crude Oil Price": row_k.get("crude_oil_shift", 0.0),
                    "Hang Seng Overnight": row_k.get("hang_seng_shift", 0.0),
                    "FII Net Daily Change": row_k.get("fii_net_shift", 0.0),
                    "Prev Close Change": row_k.get("prev_close_change", 0.0),
                }
                k_base_call = float(row_k.get("baseline_call_score", 0.0))
                k_base_put = float(row_k.get("baseline_put_score", 0.0))
                k_base_signal = "CALL" if k_base_call > k_base_put else "PUT"

                k_key = extract_pattern_key(
                    index_name=idx_name,
                    vix_level=row_k.get("india_vix_level", 15.0),
                    baseline_direction=k_base_signal,
                    shifts=k_shifts,
                )
                is_call_outcome = row_k["target_t"] == "CALL"
                bayes_model.update(k_key, is_call_outcome)

            # 2. Walk forward out-of-sample testing loop
            for i in range(effective_min_train, n_rows):
                current_row = group.iloc[i]
                dt_str = str(current_row["date"])
                actual_target = str(current_row["target_t"])
                target_return_t = float(current_row["target_return_t"])

                # Update Bayesian model with day i-1 outcome before predicting day i
                if i > effective_min_train:
                    prev_row = group.iloc[i - 1]
                    p_shifts = {
                        "NASDAQ Overnight": prev_row.get("nasdaq_shift", 0.0),
                        "US Bond Yields": prev_row.get("us_bond_shift", 0.0),
                        "Crude Oil Price": prev_row.get("crude_oil_shift", 0.0),
                        "Hang Seng Overnight": prev_row.get("hang_seng_shift", 0.0),
                        "FII Net Daily Change": prev_row.get("fii_net_shift", 0.0),
                        "Prev Close Change": prev_row.get("prev_close_change", 0.0),
                    }
                    p_base_call = float(prev_row.get("baseline_call_score", 0.0))
                    p_base_put = float(prev_row.get("baseline_put_score", 0.0))
                    p_base_signal = "CALL" if p_base_call > p_base_put else "PUT"

                    p_key = extract_pattern_key(
                        index_name=idx_name,
                        vix_level=prev_row.get("india_vix_level", 15.0),
                        baseline_direction=p_base_signal,
                        shifts=p_shifts,
                    )
                    bayes_model.update(p_key, is_call_outcome=(prev_row["target_t"] == "CALL"))

                # Refit ML model periodically
                if ml_model is None or (i - effective_min_train) % self.refit_interval == 0:
                    train_df = group.iloc[0:i]
                    X_train = np.asarray(train_df[feature_cols].values, dtype=float)
                    y_train = train_df["target_t"].values

                    if len(np.unique(y_train)) >= 2:
                        ml_model = SameDayMLModel(c_reg=0.5, calibrate=True)
                        ml_model.fit(X_train, y_train)

                # Extract test row features
                X_test = np.asarray(current_row[feature_cols].values, dtype=float).reshape(1, -1)

                if ml_model is not None:
                    df_ml_probs = ml_model.predict_proba(X_test)
                    p_ml_call = float(df_ml_probs["CALL"].iloc[0])
                else:
                    p_ml_call = 0.5

                # Extract pattern key for day i
                t_shifts = {
                    "NASDAQ Overnight": current_row.get("nasdaq_shift", 0.0),
                    "US Bond Yields": current_row.get("us_bond_shift", 0.0),
                    "Crude Oil Price": current_row.get("crude_oil_shift", 0.0),
                    "Hang Seng Overnight": current_row.get("hang_seng_shift", 0.0),
                    "FII Net Daily Change": current_row.get("fii_net_shift", 0.0),
                    "Prev Close Change": current_row.get("prev_close_change", 0.0),
                }
                base_call = float(current_row.get("baseline_call_score", 0.0))
                base_put = float(current_row.get("baseline_put_score", 0.0))
                base_signal = (
                    "CALL"
                    if base_call > base_put
                    else ("PUT" if base_put > base_call else "UNDECIDED")
                )

                t_key = extract_pattern_key(
                    index_name=idx_name,
                    vix_level=current_row.get("india_vix_level", 15.0),
                    baseline_direction=base_signal,
                    shifts=t_shifts,
                )

                post = bayes_model.get_posterior(t_key)
                p_bayes_call = float(post["p_bayes_call"])

                fused = fusion_model.fuse(p_ml_call=p_ml_call, p_bayes_call=p_bayes_call)
                p_final_call = float(fused["p_call"])
                p_final_put = float(fused["p_put"])

                # Missing critical sources check
                missing_srcs = []
                if pd.isna(current_row.get("nasdaq_shift")):
                    missing_srcs.append("NASDAQ")
                if pd.isna(current_row.get("open_t")):
                    missing_srcs.append("OPEN_PRICE")

                # Execution policy check
                eligibility = evaluate_trade_eligibility(
                    index_name=idx_name,
                    p_final_call=p_final_call,
                    p_final_put=p_final_put,
                    bayes_lower=post["ci_lower"],
                    bayes_upper=post["ci_upper"],
                    bayes_n_eff=post["n_eff"],
                    india_vix_level=current_row.get("india_vix_level"),
                    vix_is_fresh=True,
                    pivot_pos=current_row.get("pivot_pos"),
                    open_price=current_row.get("open_t"),
                    baseline_signal=base_signal,
                    missing_critical_sources=missing_srcs,
                    conf_threshold=self.conf_threshold,
                )

                ml_direction = eligibility["direction"]
                ml_eligible = eligibility["eligible"]
                ml_action = ml_direction if ml_eligible else "NO_TRADE"
                ml_confidence = eligibility["final_confidence"]

                # Baseline execution logic
                base_no_trade = base_signal == "UNDECIDED" or base_call < 0.55 and base_put < 0.55
                baseline_action = base_signal if not base_no_trade else "NO_TRADE"

                # Trade returns: positive if direction matches price movement
                ml_ret = (
                    (target_return_t if ml_direction == "CALL" else -target_return_t)
                    if ml_action != "NO_TRADE"
                    else 0.0
                )
                base_ret = (
                    (target_return_t if base_signal == "CALL" else -target_return_t)
                    if baseline_action != "NO_TRADE"
                    else 0.0
                )

                results.append(
                    {
                        "date": dt_str,
                        "index_name": idx_name,
                        "actual_target": actual_target,
                        "target_return_t": target_return_t,
                        "ml_action": ml_action,
                        "ml_direction": ml_direction,
                        "ml_confidence": ml_confidence,
                        "p_ml_call": p_ml_call,
                        "p_bayes_call": p_bayes_call,
                        "p_final_call": p_final_call,
                        "p_final_put": p_final_put,
                        "no_trade_reason": eligibility["no_trade_reason"],
                        "baseline_action": baseline_action,
                        "baseline_signal": base_signal,
                        "baseline_call_score": base_call,
                        "baseline_put_score": base_put,
                        "baseline_no_trade": base_no_trade,
                        "ml_correct": (ml_direction == actual_target),
                        "ml_traded_correct": (
                            (ml_action == actual_target) if ml_action != "NO_TRADE" else None
                        ),
                        "baseline_correct": (base_signal == actual_target),
                        "baseline_traded_correct": (
                            (baseline_action == actual_target)
                            if baseline_action != "NO_TRADE"
                            else None
                        ),
                        "ml_return": ml_ret,
                        "baseline_return": base_ret,
                    }
                )

        df_res = pd.DataFrame(results)
        summary = self._compute_summary_metrics(df_res)
        return df_res, summary

    def _compute_summary_metrics(self, df_res: pd.DataFrame) -> dict[str, Any]:
        """
        Computes aggregate performance metrics comparing ML vs Baseline.
        """
        if df_res.empty:
            return {}

        summary = {}

        for idx_name in df_res["index_name"].unique():
            sub = df_res[df_res["index_name"] == idx_name].copy()
            n_total = len(sub)
            if n_total == 0:
                continue

            # ML Metrics
            ml_traded = sub[sub["ml_action"] != "NO_TRADE"]
            n_ml_traded = len(ml_traded)
            n_ml_hits = ml_traded["ml_traded_correct"].sum() if n_ml_traded > 0 else 0
            ml_traded_acc = (n_ml_hits / n_ml_traded) if n_ml_traded > 0 else 0.0
            ml_overall_acc = sub["ml_correct"].mean()
            ml_coverage = (n_ml_traded / n_total) if n_total > 0 else 0.0
            ml_cum_ret = ml_traded["ml_return"].sum() if n_ml_traded > 0 else 0.0
            ml_mean_ret = ml_traded["ml_return"].mean() if n_ml_traded > 0 else 0.0

            # Brier score calculation
            y_true_binary = (sub["actual_target"] == "CALL").astype(int)
            brier_ml = float(brier_score_loss(y_true_binary, sub["p_final_call"]))

            # Baseline Metrics
            base_traded = sub[sub["baseline_action"] != "NO_TRADE"]
            n_base_traded = len(base_traded)
            n_base_hits = base_traded["baseline_traded_correct"].sum() if n_base_traded > 0 else 0
            base_traded_acc = (n_base_hits / n_base_traded) if n_base_traded > 0 else 0.0
            base_overall_acc = sub["baseline_correct"].mean()
            base_coverage = (n_base_traded / n_total) if n_total > 0 else 0.0
            base_cum_ret = base_traded["baseline_return"].sum() if n_base_traded > 0 else 0.0
            base_mean_ret = base_traded["baseline_return"].mean() if n_base_traded > 0 else 0.0

            # ML Metrics - CALL breakdown
            ml_calls = sub[sub["ml_action"] == "CALL"]
            n_ml_calls = len(ml_calls)
            hits_ml_calls = (ml_calls["actual_target"] == "CALL").sum() if n_ml_calls > 0 else 0
            acc_ml_calls = (hits_ml_calls / n_ml_calls) if n_ml_calls > 0 else 0.0
            ret_ml_calls = ml_calls["ml_return"].sum() if n_ml_calls > 0 else 0.0

            # ML Metrics - PUT breakdown
            ml_puts = sub[sub["ml_action"] == "PUT"]
            n_ml_puts = len(ml_puts)
            hits_ml_puts = (ml_puts["actual_target"] == "PUT").sum() if n_ml_puts > 0 else 0
            acc_ml_puts = (hits_ml_puts / n_ml_puts) if n_ml_puts > 0 else 0.0
            ret_ml_puts = ml_puts["ml_return"].sum() if n_ml_puts > 0 else 0.0

            # Baseline Metrics - CALL breakdown
            base_calls = sub[sub["baseline_action"] == "CALL"]
            n_base_calls = len(base_calls)
            hits_base_calls = (
                (base_calls["actual_target"] == "CALL").sum() if n_base_calls > 0 else 0
            )
            acc_base_calls = (hits_base_calls / n_base_calls) if n_base_calls > 0 else 0.0
            ret_base_calls = base_calls["baseline_return"].sum() if n_base_calls > 0 else 0.0

            # Baseline Metrics - PUT breakdown
            base_puts = sub[sub["baseline_action"] == "PUT"]
            n_base_puts = len(base_puts)
            hits_base_puts = (base_puts["actual_target"] == "PUT").sum() if n_base_puts > 0 else 0
            acc_base_puts = (hits_base_puts / n_base_puts) if n_base_puts > 0 else 0.0
            ret_base_puts = base_puts["baseline_return"].sum() if n_base_puts > 0 else 0.0

            summary[idx_name] = {
                "total_days": n_total,
                "ml": {
                    "overall_accuracy": ml_overall_acc,
                    "traded_days": n_ml_traded,
                    "traded_hits": int(n_ml_hits),
                    "traded_accuracy": ml_traded_acc,
                    "coverage_rate": ml_coverage,
                    "brier_score": brier_ml,
                    "cumulative_return": ml_cum_ret,
                    "mean_trade_return": ml_mean_ret,
                    "call_stats": {
                        "traded_days": n_ml_calls,
                        "traded_hits": int(hits_ml_calls),
                        "traded_accuracy": acc_ml_calls,
                        "cumulative_return": ret_ml_calls,
                    },
                    "put_stats": {
                        "traded_days": n_ml_puts,
                        "traded_hits": int(hits_ml_puts),
                        "traded_accuracy": acc_ml_puts,
                        "cumulative_return": ret_ml_puts,
                    },
                },
                "baseline": {
                    "overall_accuracy": base_overall_acc,
                    "traded_days": n_base_traded,
                    "traded_hits": int(n_base_hits),
                    "traded_accuracy": base_traded_acc,
                    "coverage_rate": base_coverage,
                    "brier_score": None,
                    "cumulative_return": base_cum_ret,
                    "mean_trade_return": base_mean_ret,
                    "call_stats": {
                        "traded_days": n_base_calls,
                        "traded_hits": int(hits_base_calls),
                        "traded_accuracy": acc_base_calls,
                        "cumulative_return": ret_base_calls,
                    },
                    "put_stats": {
                        "traded_days": n_base_puts,
                        "traded_hits": int(hits_base_puts),
                        "traded_accuracy": acc_base_puts,
                        "cumulative_return": ret_base_puts,
                    },
                },
            }

        return summary
