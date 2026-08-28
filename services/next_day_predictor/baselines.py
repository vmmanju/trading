import os
import sys

import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


class NaiveFrequencyBaseline:
    """
    Baseline 0: Naive Frequency Benchmark.
    Predicts the majority class based on a trailing window of historical sessions
    or past-day momentum.
    """

    def __init__(self, window_size: int = 50, strategy: str = "majority"):
        self.window_size = window_size
        self.strategy = strategy  # 'majority' or 'momentum'

    def evaluate_walk_forward(self, df_canonical: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
        """
        Executes an expanding / rolling walk-forward evaluation for Baseline 0.
        Returns (predictions_dataframe, summary_metrics).
        """
        results = []
        df_sorted = df_canonical.sort_values("date").copy()

        for idx_name, group in df_sorted.groupby("index_name"):
            group = group.sort_values("date").reset_index(drop=True)
            n_rows = len(group)

            for i in range(self.window_size, n_rows):
                history = group.iloc[i - self.window_size : i]
                current_row = group.iloc[i]

                target_3c = current_row["target_class_t1"]
                target_bin = current_row["target_binary_t1"]

                if pd.isna(target_3c) or pd.isna(target_bin):
                    continue

                if self.strategy == "majority":
                    # Most frequent class in trailing window
                    pred_3c = (
                        history["target_class_t1"].mode().iloc[0]
                        if not history["target_class_t1"].empty
                        else "CALL"
                    )
                    pred_bin = (
                        history["target_binary_t1"].mode().iloc[0]
                        if not history["target_binary_t1"].empty
                        else "CALL"
                    )
                elif self.strategy == "momentum":
                    # Predict same direction as day t
                    last_dir = current_row["dir_0"]
                    pred_3c = "CALL" if last_dir == 1 else ("PUT" if last_dir == -1 else "NO_TRADE")
                    pred_bin = "CALL" if last_dir >= 0 else "PUT"
                else:
                    pred_3c = "CALL"
                    pred_bin = "CALL"

                results.append(
                    {
                        "date": current_row["date"],
                        "index_name": idx_name,
                        "actual_3class": target_3c,
                        "pred_3class": pred_3c,
                        "correct_3class": (target_3c == pred_3c),
                        "actual_binary": target_bin,
                        "pred_binary": pred_bin,
                        "correct_binary": (target_bin == pred_bin),
                        "target_return_t1": current_row["target_return_t1"],
                    }
                )

        df_res = pd.DataFrame(results)

        # Calculate summary metrics
        metrics = self._compute_metrics(df_res)
        return df_res, metrics

    def _compute_metrics(self, df_res: pd.DataFrame) -> dict:
        if df_res.empty:
            return {}

        acc_3c = df_res["correct_3class"].mean()
        acc_bin = df_res["correct_binary"].mean()

        by_index = {}
        for idx_name, sub in df_res.groupby("index_name"):
            by_index[idx_name] = {
                "total_evaluations": len(sub),
                "accuracy_3class": sub["correct_3class"].mean(),
                "accuracy_binary": sub["correct_binary"].mean(),
                "3class_confusion": pd.crosstab(sub["actual_3class"], sub["pred_3class"]).to_dict(),
                "binary_confusion": pd.crosstab(sub["actual_binary"], sub["pred_binary"]).to_dict(),
            }

        return {
            "strategy": self.strategy,
            "window_size": self.window_size,
            "total_evaluations": len(df_res),
            "overall_accuracy_3class": acc_3c,
            "overall_accuracy_binary": acc_bin,
            "metrics_by_index": by_index,
        }


if __name__ == "__main__":
    from services.next_day_predictor.features import build_canonical_dataset

    print("Testing Naive Frequency Baseline 0...")
    df_canon, _ = build_canonical_dataset(start_date="2015-01-01")

    baseline_maj = NaiveFrequencyBaseline(window_size=50, strategy="majority")
    df_res_maj, metrics_maj = baseline_maj.evaluate_walk_forward(df_canon)
    print(f"Majority Baseline 0 Binary Accuracy: {metrics_maj['overall_accuracy_binary']*100:.2f}%")
    print(
        f"Majority Baseline 0 3-Class Accuracy: {metrics_maj['overall_accuracy_3class']*100:.2f}%"
    )

    baseline_mom = NaiveFrequencyBaseline(window_size=1, strategy="momentum")
    df_res_mom, metrics_mom = baseline_mom.evaluate_walk_forward(df_canon)
    print(f"Momentum Baseline 0 Binary Accuracy: {metrics_mom['overall_accuracy_binary']*100:.2f}%")
    print(
        f"Momentum Baseline 0 3-Class Accuracy: {metrics_mom['overall_accuracy_3class']*100:.2f}%"
    )
