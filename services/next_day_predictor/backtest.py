import os
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.next_day_predictor.features import get_feature_cols
from services.next_day_predictor.model import (
    BayesianPatternModel,
    LogitFusionModel,
    MLProbabilityModel,
)


class WalkForwardBacktester:
    """
    Expanding-window walk-forward evaluation engine for Next-Day Options Predictor.
    Evaluates out-of-sample performance across all indices and candidates.
    """

    def __init__(
        self,
        lookback_n: int = 4,
        model_type: str = "logreg",
        use_bayes: bool = True,
        fusion_weight: float = 0.5,
        target_col: str = "target_binary_t1",
        confidence_threshold: float = 0.55,
        min_train_sessions: int = 500,
        refit_interval: int = 20,  # Refit ML model every 20 sessions for speed
    ):
        self.lookback_n = lookback_n
        self.model_type = model_type
        self.use_bayes = use_bayes
        self.fusion_weight = fusion_weight
        self.target_col = target_col
        self.confidence_threshold = confidence_threshold
        self.min_train_sessions = min_train_sessions
        self.refit_interval = refit_interval

    def run_backtest(self, df_canonical: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
        """
        Executes out-of-sample walk-forward backtest across all indices in df_canonical.
        Returns (results_dataframe, summary_metrics).
        """
        feature_cols = get_feature_cols(lookback_n=self.lookback_n, include_macro=True)
        results = []

        # Sort dataset by date
        df_sorted = df_canonical.sort_values("date").copy()

        for idx_name, group in df_sorted.groupby("index_name"):
            group = group.sort_values("date").reset_index(drop=True)
            n_rows = len(group)

            if n_rows <= self.min_train_sessions:
                print(
                    f"Skipping {idx_name}: insufficient rows ({n_rows} <= {self.min_train_sessions})"
                )
                continue

            ml_model = None
            fusion = LogitFusionModel(weight_ml=self.fusion_weight)
            bayes_model = BayesianPatternModel(alpha_prior=8.0, beta_prior=8.0, decay_factor=0.98)

            # Pre-train Bayesian model on initial history
            for k in range(self.min_train_sessions):
                row_k = group.iloc[k]
                pattern_k = tuple(
                    row_k["dir_0" if lag == 0 else f"dir_lag_{lag}"]
                    for lag in range(self.lookback_n)
                )
                actual_k = row_k[self.target_col]
                if pd.notna(actual_k):
                    is_call = actual_k == "CALL"
                    bayes_model.update(pattern_k, is_call)

            for i in range(self.min_train_sessions, n_rows):
                current_row = group.iloc[i]
                actual_target = current_row[self.target_col]

                # Skip row if future target is NaN (e.g., today's live row)
                if pd.isna(actual_target):
                    continue

                # 1. Refit ML model periodically or initially
                if ml_model is None or (i - self.min_train_sessions) % self.refit_interval == 0:
                    train_df = group.iloc[0:i].dropna(subset=[self.target_col] + feature_cols)
                    X_train = np.asarray(train_df[feature_cols].values, dtype=float)
                    y_train = train_df[self.target_col].values

                    if len(np.unique(y_train)) < 2:
                        continue

                    ml_model = MLProbabilityModel(model_type=self.model_type, calibrate=True)
                    ml_model.fit(X_train, y_train)

                # 2. Extract test features
                X_test = np.asarray(current_row[feature_cols].values, dtype=float).reshape(1, -1)

                # Check for NaNs in X_test
                if np.isnan(X_test).any():
                    continue

                probs_df = ml_model.predict_proba(X_test)

                p_ml_call = float(probs_df["CALL"].iloc[0]) if "CALL" in probs_df.columns else 0.5
                p_ml_put = (
                    float(probs_df["PUT"].iloc[0])
                    if "PUT" in probs_df.columns
                    else (1.0 - p_ml_call)
                )

                # 3. Apply Bayesian Fusion if enabled
                pattern_test = tuple(
                    current_row["dir_0" if lag == 0 else f"dir_lag_{lag}"]
                    for lag in range(self.lookback_n)
                )

                if self.use_bayes:
                    p_bayes_call, b_low, b_high = bayes_model.get_posterior(pattern_test)
                    p_final_call = fusion.fuse(p_ml_call, p_bayes_call)
                    p_final_put = 1.0 - p_final_call
                else:
                    p_bayes_call, b_low, b_high = p_ml_call, 0.0, 1.0
                    p_final_call = p_ml_call
                    p_final_put = p_ml_put

                # 4. Apply Decision Policy
                if p_final_call >= self.confidence_threshold and p_final_call > p_final_put:
                    action = "CALL"
                    confidence = p_final_call
                elif p_final_put >= self.confidence_threshold and p_final_put > p_final_call:
                    action = "PUT"
                    confidence = p_final_put
                else:
                    action = "NO_TRADE"
                    confidence = max(p_final_call, p_final_put)

                # 5. Evaluate Decision
                is_trade_taken = action != "NO_TRADE"
                correct = (action == actual_target) if is_trade_taken else False

                results.append(
                    {
                        "date": current_row["date"],
                        "index_name": idx_name,
                        "actual_target": actual_target,
                        "action": action,
                        "confidence": confidence,
                        "p_ml_call": p_ml_call,
                        "p_bayes_call": p_bayes_call,
                        "p_final_call": p_final_call,
                        "bayes_lower": b_low,
                        "bayes_upper": b_high,
                        "is_trade_taken": is_trade_taken,
                        "correct": correct,
                        "target_return_t1": current_row["target_return_t1"],
                    }
                )

                # Update Bayesian model with day i outcome for next session
                is_call_outcome = actual_target == "CALL"
                bayes_model.update(pattern_test, is_call_outcome)

        df_res = pd.DataFrame(results)
        metrics = self._compute_metrics(df_res)
        return df_res, metrics

    def _compute_metrics(self, df_res: pd.DataFrame) -> dict:
        if df_res.empty:
            return {}

        total_sessions = len(df_res)
        trades_df = df_res[df_res["is_trade_taken"]].copy()
        n_trades = len(trades_df)

        win_rate = trades_df["correct"].mean() if n_trades > 0 else 0.0
        coverage_rate = n_trades / total_sessions if total_sessions > 0 else 0.0

        # Mean return on taken trades (positive if CALL and return>0 or PUT and return<0)
        if n_trades > 0:
            trades_df["trade_return"] = np.where(
                trades_df["action"] == "CALL",
                trades_df["target_return_t1"],
                -trades_df["target_return_t1"],
            )
            mean_trade_return = trades_df["trade_return"].mean()
            cumulative_return = trades_df["trade_return"].sum()
        else:
            mean_trade_return = 0.0
            cumulative_return = 0.0

        # Overall Brier Score calibration metric (binary CALL=1, PUT=0)
        y_true_bin = (df_res["actual_target"] == "CALL").astype(int)
        brier = float(brier_score_loss(y_true_bin, df_res["p_final_call"]))

        # Per index breakdown
        by_index = {}
        for idx_name, sub in df_res.groupby("index_name"):
            sub_trades = sub[sub["is_trade_taken"]]
            n_sub_trades = len(sub_trades)
            by_index[idx_name] = {
                "total_sessions": len(sub),
                "trades_taken": n_sub_trades,
                "coverage_rate": n_sub_trades / len(sub) if len(sub) > 0 else 0.0,
                "win_rate": sub_trades["correct"].mean() if n_sub_trades > 0 else 0.0,
                "brier_score": float(
                    brier_score_loss(
                        (sub["actual_target"] == "CALL").astype(int), sub["p_final_call"]
                    )
                ),
            }

        return {
            "lookback_n": self.lookback_n,
            "model_type": self.model_type,
            "use_bayes": self.use_bayes,
            "fusion_weight": self.fusion_weight,
            "total_sessions": total_sessions,
            "total_trades_taken": n_trades,
            "coverage_rate": coverage_rate,
            "trade_win_rate": win_rate,
            "mean_trade_return_pct": mean_trade_return * 100,
            "cumulative_return_pct": cumulative_return * 100,
            "brier_score": brier,
            "metrics_by_index": by_index,
        }
