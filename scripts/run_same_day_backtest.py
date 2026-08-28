"""
Executable script for running Same-Day Options Prediction Walk-Forward Backtest
and generating Head-to-Head Baseline vs ML Accuracy Comparison Report.
"""

import os
import sqlite3
import sys
from typing import Any

import pandas as pd

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.same_day_options_predictor.backtest import SameDayWalkForwardBacktester
from services.same_day_options_predictor.features import DEFAULT_DB_PATH, build_same_day_dataset

REPORT_PATH = os.path.join(_project_root, "data", "same_day_backtest_report.md")
RESULT_DB_PATH = os.path.join(_project_root, "data", "history", "same_day_ml.db")


def init_db(db_path: str):
    """Creates local SQLite database and table for same-day ML backtest results."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS same_day_backtest_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trade_date TEXT NOT NULL,
        index_name TEXT NOT NULL,
        engine_name TEXT NOT NULL,
        direction TEXT,
        action TEXT,
        confidence REAL,
        call_score REAL,
        put_score REAL,
        p_ml_call REAL,
        p_bayes_call REAL,
        p_final_call REAL,
        no_trade_reason TEXT,
        actual_target TEXT,
        target_return_t REAL,
        is_correct INTEGER,
        trade_return REAL
    )
    """)
    conn.commit()
    conn.close()


def save_results_to_db(df_res: pd.DataFrame, db_path: str = RESULT_DB_PATH):
    """Persists backtest rows to SQLite database."""
    init_db(db_path)
    conn = sqlite3.connect(db_path)

    rows_to_insert = []

    for _, row in df_res.iterrows():
        # Insert ML engine row
        rows_to_insert.append(
            (
                row["date"],
                row["index_name"],
                "ml_bayes_v1",
                row["ml_direction"],
                row["ml_action"],
                float(row["ml_confidence"]),
                float(row["p_final_call"]),
                float(row["p_final_put"]),
                float(row["p_ml_call"]),
                float(row["p_bayes_call"]),
                float(row["p_final_call"]),
                row["no_trade_reason"],
                row["actual_target"],
                float(row["target_return_t"]),
                1 if row["ml_traded_correct"] else (0 if row["ml_action"] != "NO_TRADE" else None),
                float(row["ml_return"]),
            )
        )

        # Insert Baseline engine row
        rows_to_insert.append(
            (
                row["date"],
                row["index_name"],
                "baseline",
                row["baseline_signal"],
                row["baseline_action"],
                max(row["baseline_call_score"], row["baseline_put_score"]),
                float(row["baseline_call_score"]),
                float(row["baseline_put_score"]),
                None,
                None,
                None,
                "BASELINE_NO_TRADE" if row["baseline_no_trade"] else None,
                row["actual_target"],
                float(row["target_return_t"]),
                (
                    1
                    if row["baseline_traded_correct"]
                    else (0 if row["baseline_action"] != "NO_TRADE" else None)
                ),
                float(row["baseline_return"]),
            )
        )

    cursor = conn.cursor()
    cursor.execute("DELETE FROM same_day_backtest_results")  # Clear prior run
    cursor.executemany(
        """
    INSERT INTO same_day_backtest_results (
        trade_date, index_name, engine_name, direction, action, confidence,
        call_score, put_score, p_ml_call, p_bayes_call, p_final_call,
        no_trade_reason, actual_target, target_return_t, is_correct, trade_return
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        rows_to_insert,
    )

    conn.commit()
    conn.close()


def generate_markdown_report(summary: dict[str, Any], report_path: str = REPORT_PATH) -> str:
    """Generates head-to-head comparison markdown report."""
    lines = []
    lines.append("# Same-Day (T) Options Prediction: Baseline vs ML Accuracy Report\n")
    lines.append("## Head-to-Head Comparison (Identical Dates & Indices)\n")
    lines.append(
        "| Index | Engine | Total Days | Traded Days | Traded Hits | Traded Accuracy | Brier Score | Cum. Return |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")

    for idx_name, stats in summary.items():
        base = stats["baseline"]
        ml = stats["ml"]
        total_days = stats["total_days"]

        # Baseline line
        b_acc = f"{base['traded_accuracy']*100:.1f}%"
        b_ret = f"{base['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | Mathematical Baseline | {total_days} | {base['traded_days']} | "
            f"{base['traded_hits']} | {b_acc} | — | {b_ret} |"
        )

        # ML line
        m_acc = f"{ml['traded_accuracy']*100:.1f}%"
        m_brier = f"{ml['brier_score']:.3f}" if ml["brier_score"] is not None else "—"
        m_ret = f"{ml['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | ML + Bayesian Fusion | {total_days} | {ml['traded_days']} | "
            f"{ml['traded_hits']} | {m_acc} | {m_brier} | {m_ret} |"
        )

    # ── CALL PREDICTIONS SECTION ──
    lines.append("\n## CALL Predictions Breakdown\n")
    lines.append("| Index | Engine | CALL Traded Days | CALL Hits | CALL Accuracy | Cum. Return |")
    lines.append("|---|---|---|---|---|---|")
    for idx_name, stats in summary.items():
        base_c = stats["baseline"].get(
            "call_stats",
            {"traded_days": 0, "traded_hits": 0, "traded_accuracy": 0.0, "cumulative_return": 0.0},
        )
        ml_c = stats["ml"].get(
            "call_stats",
            {"traded_days": 0, "traded_hits": 0, "traded_accuracy": 0.0, "cumulative_return": 0.0},
        )

        b_c_acc = f"{base_c['traded_accuracy']*100:.1f}%"
        b_c_ret = f"{base_c['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | Mathematical Baseline | {base_c['traded_days']} | {base_c['traded_hits']} | {b_c_acc} | {b_c_ret} |"
        )

        m_c_acc = f"{ml_c['traded_accuracy']*100:.1f}%"
        m_c_ret = f"{ml_c['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | ML + Bayesian Fusion | {ml_c['traded_days']} | {ml_c['traded_hits']} | {m_c_acc} | {m_c_ret} |"
        )

    # ── PUT PREDICTIONS SECTION ──
    lines.append("\n## PUT Predictions Breakdown\n")
    lines.append("| Index | Engine | PUT Traded Days | PUT Hits | PUT Accuracy | Cum. Return |")
    lines.append("|---|---|---|---|---|---|")
    for idx_name, stats in summary.items():
        base_p = stats["baseline"].get(
            "put_stats",
            {"traded_days": 0, "traded_hits": 0, "traded_accuracy": 0.0, "cumulative_return": 0.0},
        )
        ml_p = stats["ml"].get(
            "put_stats",
            {"traded_days": 0, "traded_hits": 0, "traded_accuracy": 0.0, "cumulative_return": 0.0},
        )

        b_p_acc = f"{base_p['traded_accuracy']*100:.1f}%"
        b_p_ret = f"{base_p['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | Mathematical Baseline | {base_p['traded_days']} | {base_p['traded_hits']} | {b_p_acc} | {b_p_ret} |"
        )

        m_p_acc = f"{ml_p['traded_accuracy']*100:.1f}%"
        m_p_ret = f"{ml_p['cumulative_return']*100:+.2f}%"
        lines.append(
            f"| {idx_name} | ML + Bayesian Fusion | {ml_p['traded_days']} | {ml_p['traded_hits']} | {m_p_acc} | {m_p_ret} |"
        )

    content = "\n".join(lines)
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w") as f:
        f.write(content)

    return content


def main():
    print("Building Same-Day historical dataset...")
    df_dataset, meta = build_same_day_dataset(db_path=DEFAULT_DB_PATH, start_date="2023-01-01")
    print(f"Dataset built: {meta['total_rows']} rows across {meta['indices_count']} indices.")

    if df_dataset.empty:
        print("Error: Empty dataset.")
        return

    print("Running Walk-Forward Backtester...")
    backtester = SameDayWalkForwardBacktester(
        min_train_sessions=100, refit_interval=20, conf_threshold=0.55
    )
    df_res, summary = backtester.run_backtest(df_dataset)

    print(f"Backtest completed across {len(df_res)} evaluation rows.")

    report = generate_markdown_report(summary, REPORT_PATH)
    print("\n" + report + "\n")

    print("Saving detailed results to SQLite database...")
    save_results_to_db(df_res, RESULT_DB_PATH)
    print(f"Results saved to {RESULT_DB_PATH}")


if __name__ == "__main__":
    main()
