import os
import sys

import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.next_day_predictor.backtest import WalkForwardBacktester
from services.next_day_predictor.baselines import NaiveFrequencyBaseline
from services.next_day_predictor.features import build_canonical_dataset


def run_full_experiment():
    print("=========================================================================")
    print(" NEXT-DAY OPTIONS PREDICTOR — PHASE A & B FULL EXPERIMENT RUN")
    print("=========================================================================\n")

    # 1. Build Canonical Dataset
    print("[1/4] Building Canonical Dataset from indices_history.db (2015-01-01 to Present)...")
    df_canon, report = build_canonical_dataset(start_date="2015-01-01", tau_multiplier=0.15)
    print(f"  -> Total Rows: {report['total_rows']} across {report['unique_dates']} trading dates")
    print(f"  -> Date Range: {report['date_range'][0]} to {report['date_range'][1]}")

    # 2. Evaluate Baseline 0 Benchmark
    print("\n[2/4] Running Baseline 0 (Naive Majority Class Benchmark)...")
    bl_maj = NaiveFrequencyBaseline(window_size=50, strategy="majority")
    _, metrics_maj = bl_maj.evaluate_walk_forward(df_canon)

    baseline_acc = metrics_maj["overall_accuracy_binary"] * 100
    print(f"  -> Baseline 0 Out-of-Sample Accuracy: {baseline_acc:.2f}%")

    # 3. Candidate Model Specifications
    candidates = [
        # 3-Day Candidates
        {
            "name": "Candidate 1 (3-Day ML+Bayes LogReg)",
            "lookback": 3,
            "model": "logreg",
            "bayes": True,
        },
        {
            "name": "Candidate 2 (3-Day ML-Only LogReg)",
            "lookback": 3,
            "model": "logreg",
            "bayes": False,
        },
        {"name": "Candidate 3 (3-Day ML+Bayes GBT)", "lookback": 3, "model": "gbt", "bayes": True},
        {"name": "Candidate 4 (3-Day ML-Only GBT)", "lookback": 3, "model": "gbt", "bayes": False},
        # 4-Day Candidates
        {
            "name": "Candidate 5 (4-Day ML+Bayes LogReg)",
            "lookback": 4,
            "model": "logreg",
            "bayes": True,
        },
        {
            "name": "Candidate 6 (4-Day ML-Only LogReg)",
            "lookback": 4,
            "model": "logreg",
            "bayes": False,
        },
        {"name": "Candidate 7 (4-Day ML+Bayes GBT)", "lookback": 4, "model": "gbt", "bayes": True},
        # 5-Day Candidate
        {
            "name": "Candidate 8 (5-Day ML+Bayes LogReg)",
            "lookback": 5,
            "model": "logreg",
            "bayes": True,
        },
    ]

    print("\n[3/4] Running Walk-Forward Out-of-Sample Backtests across Candidates...")
    comparison_results = []
    best_df_res = None
    best_cand_name = ""
    best_win_rate = 0.0

    for cand in candidates:
        print(f"\n  Testing {cand['name']}...")
        tester = WalkForwardBacktester(
            lookback_n=cand["lookback"],
            model_type=cand["model"],
            use_bayes=cand["bayes"],
            fusion_weight=0.5,
            target_col="target_binary_t1",
            confidence_threshold=0.55,
            min_train_sessions=500,
            refit_interval=20,
        )
        df_res, metrics = tester.run_backtest(df_canon)

        win_rate = metrics.get("trade_win_rate", 0.0) * 100
        coverage = metrics.get("coverage_rate", 0.0) * 100
        cum_ret = metrics.get("cumulative_return_pct", 0.0)
        brier = metrics.get("brier_score", 0.0)

        print(
            f"    -> Out-of-Sample Win Rate: {win_rate:6.2f}% | Coverage: {coverage:5.1f}% | Brier Score: {brier:.4f}"
        )
        print(
            f"    -> Cumulative Return: {cum_ret:+7.2f}% across {metrics.get('total_trades_taken', 0)} trades"
        )

        comparison_results.append(
            {
                "Candidate": cand["name"],
                "Lookback_N": cand["lookback"],
                "Model_Type": cand["model"],
                "Use_Bayes": cand["bayes"],
                "Trades_Taken": metrics.get("total_trades_taken", 0),
                "Coverage_Pct": round(coverage, 2),
                "Win_Rate_Pct": round(win_rate, 2),
                "Cum_Return_Pct": round(cum_ret, 2),
                "Brier_Score": round(brier, 4),
            }
        )

        if win_rate > best_win_rate:
            best_win_rate = win_rate
            best_df_res = df_res
            best_cand_name = cand["name"]

    # 4. Summary Table & Report Generation
    print("\n" + "=" * 90)
    print(" FINAL OUT-OF-SAMPLE CANDIDATE COMPARISON MATRIX")
    print("=" * 90)

    df_comp = pd.DataFrame(comparison_results)
    df_comp["Lift_vs_Baseline"] = df_comp["Win_Rate_Pct"] - baseline_acc
    print(df_comp.to_string(index=False))

    print(f"\n[WINNING MODEL]: {best_cand_name} (Win Rate: {best_win_rate:.2f}%)")

    # Save output artifacts
    output_dir = os.path.join(_project_root, "data")
    os.makedirs(output_dir, exist_ok=True)
    comp_path = os.path.join(output_dir, "phase_b_candidate_comparison.csv")
    df_comp.to_csv(comp_path, index=False)

    if best_df_res is not None:
        preds_path = os.path.join(output_dir, "phase_b_best_model_predictions.csv")
        best_df_res.to_csv(preds_path, index=False)
        print(f"Saved candidate comparison matrix to {comp_path}")
        print(f"Saved winning model predictions to {preds_path}")

    print("\n=========================================================================")
    print(" PHASE B COMPLETED SUCCESSFULLY! OUT-OF-SAMPLE VALIDATION DONE.")
    print("=========================================================================")


if __name__ == "__main__":
    run_full_experiment()
