import json
import os
import sys

import pandas as pd

# Ensure project root is on path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from sqlalchemy import select

from app.database import get_db_context
from app.models import OptionsTraderState


def export_live_predictions(output_csv="data/live_916_predictions.csv"):
    """
    Extracts the live 9:16 AM predictions stored in the OptionsTraderState JSON blob
    and exports them to a flattened CSV file for accuracy experiments.
    """
    os.makedirs(os.path.dirname(output_csv), exist_ok=True)

    with get_db_context() as db:
        res = db.execute(
            select(OptionsTraderState.state_json).where(OptionsTraderState.key == "active_state")
        ).scalar()

    if not res:
        print("No active state found in database.")
        return

    state = json.loads(res)
    predictions_data = state.get("predictions", {})

    if not predictions_data:
        print("No predictions found in the active state.")
        return

    flattened_records = []

    for date_str, index_preds in predictions_data.items():
        for index_name, details in index_preds.items():
            if isinstance(details, dict):
                record = {
                    "trade_date": date_str,
                    "index_name": index_name,
                    "predicted_signal": details.get("signal"),
                    "confidence": details.get("confidence"),
                    "call_score": details.get("call_score"),
                    "put_score": details.get("put_score"),
                    "margin": details.get("margin"),
                }
                flattened_records.append(record)

    if not flattened_records:
        print("No valid prediction records found.")
        return

    df = pd.DataFrame(flattened_records)

    # Sort chronologically
    df = df.sort_values(by=["trade_date", "index_name"])

    # Save to CSV
    df.to_csv(output_csv, index=False)
    print(f"Successfully extracted {len(df)} live predictions.")
    print(f"Data saved to: {os.path.abspath(output_csv)}")


if __name__ == "__main__":
    export_live_predictions()
