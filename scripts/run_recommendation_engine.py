"""
CLI runner for Trade Recommendation Engine.
Usage:
    python scripts/run_recommendation_engine.py --time 0915
    python scripts/run_recommendation_engine.py --time 0930
    python scripts/run_recommendation_engine.py --time 1245
    python scripts/run_recommendation_engine.py --time 0915 --no-notify
"""

import argparse
import os
import sys

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from services.recommendation_engine import run_and_notify_recommendation


def main():
    parser = argparse.ArgumentParser(description="Trade Recommendation Engine CLI")
    parser.add_argument(
        "--time",
        type=str,
        default="0915",
        choices=["0915", "915", "0916", "916", "0930", "930", "1245"],
        help="Intraday checkpoint window (0915, 0930, 1245)",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Optional ISO date string (YYYY-MM-DD), defaults to latest available/today",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Disable sending WhatsApp message via chADi gateway",
    )

    args = parser.parse_args()
    send_notify = not args.no_notify

    print("=========================================================================")
    print(f" RUNNING TRADE RECOMMENDATION ENGINE (CHECKPOINT: {args.time})")
    print("=========================================================================\n")

    res = run_and_notify_recommendation(
        time_window=args.time,
        date_str=args.date,
        send_notify=send_notify,
    )

    print("\n--- GENERATED WHATSAPP RECOMMENDATION PAYLOAD ---")
    try:
        print(res.get("whatsapp_payload", ""))
    except UnicodeEncodeError:
        print(res.get("whatsapp_payload", "").encode("ascii", errors="replace").decode("ascii"))
    print("-------------------------------------------------\n")

    if send_notify:
        if res.get("notification_sent"):
            print("[SUCCESS] WhatsApp notification successfully dispatched via chADi Gateway!")
        else:
            print("[WARNING] Notification skipped or chADi gateway returned failure.")
    else:
        print("[INFO] Notification dispatch skipped (--no-notify).")

    print("\n=========================================================================")
    print(" RECOMMENDATION EVALUATION COMPLETED SUCCESSFULLY.")
    print("=========================================================================")


if __name__ == "__main__":
    main()
