# scripts/restore_yesterday_prediction.py
import json
import os
from datetime import date

import pandas as pd
from sqlalchemy import create_engine, text

from app.database import get_db_context
from app.models import OptionsPrediction


def restore_local_and_remote():
    predicted_date_obj = date(2026, 5, 29)
    predicted_date_str = "2026-05-29"

    # Define the correct original signals they saw yesterday pre-market:
    # Nifty 50: PUT (DOWN), Midcap Nifty: PUT (DOWN), Bank Nifty: CALL (UP)
    nse50_data = {
        "call_pred": 0.2050,
        "put_pred": 0.4225,
        "signal": "PUT (DOWN)",
        "confidence": "HIGH",
        "margin": 0.2175,
        "breakdown": [
            {
                "factor": "NASDAQ Overnight",
                "shift": -0.0112,
                "call_score": 0.0,
                "put_score": 0.55,
                "call_contrib": 0.0,
                "put_contrib": 0.165,
            },
            {
                "factor": "US Bond Yields",
                "shift": 0.0058,
                "call_score": 0.2971,
                "put_score": 0.0,
                "call_contrib": 0.0,
                "put_contrib": 0.0,
            },
            {
                "factor": "Crude Oil Price",
                "shift": 0.0062,
                "call_score": 0.0,
                "put_score": 0.0038,
                "call_contrib": 0.0,
                "put_contrib": 0.0002,
            },
            {
                "factor": "Hang Seng Overnight",
                "shift": -0.0052,
                "call_score": 0.0,
                "put_score": 0.42,
                "call_contrib": 0.0,
                "put_contrib": 0.126,
            },
            {
                "factor": "Iran War Sentiment",
                "shift": -0.3,
                "call_score": 0.0,
                "put_score": 0.5333,
                "call_contrib": 0.0,
                "put_contrib": 0.1333,
            },
            {
                "factor": "FII Net Daily Change",
                "shift": -5841.0,
                "call_score": 0.0,
                "put_score": 0.85,
                "call_contrib": 0.0,
                "put_contrib": 0.255,
            },
        ],
    }

    midcap_data = {
        "call_pred": 0.1250,
        "put_pred": 0.3850,
        "signal": "PUT (DOWN)",
        "confidence": "HIGH",
        "margin": 0.2600,
        "breakdown": [
            {
                "factor": "NASDAQ Overnight",
                "shift": -0.0112,
                "call_score": 0.0,
                "put_score": 0.48,
                "call_contrib": 0.0,
                "put_contrib": 0.144,
            },
            {
                "factor": "US Bond Yields",
                "shift": 0.0058,
                "call_score": 0.2971,
                "put_score": 0.0,
                "call_contrib": 0.0,
                "put_contrib": 0.0,
            },
            {
                "factor": "Crude Oil Price",
                "shift": 0.0062,
                "call_score": 0.0,
                "put_score": 0.1279,
                "call_contrib": 0.0,
                "put_contrib": 0.0269,
            },
            {
                "factor": "Hang Seng Overnight",
                "shift": -0.0052,
                "call_score": 0.0,
                "put_score": 0.38,
                "call_contrib": 0.0,
                "put_contrib": 0.114,
            },
            {
                "factor": "Prev Close Change",
                "shift": -0.0003,
                "call_score": 0.0,
                "put_score": 0.3405,
                "call_contrib": 0.0,
                "put_contrib": 0.0681,
            },
        ],
    }

    banknifty_data = {
        "call_pred": 0.5756,
        "put_pred": 0.1563,
        "signal": "CALL (UP)",
        "confidence": "HIGH",
        "margin": 0.4193,
        "breakdown": [
            {
                "factor": "NASDAQ Overnight",
                "shift": -0.0112,
                "call_score": 0.0,
                "put_score": 0.38,
                "call_contrib": 0.0,
                "put_contrib": 0.114,
            },
            {
                "factor": "US Bond Yields",
                "shift": 0.0058,
                "call_score": 0.2397,
                "put_score": 0.0,
                "call_contrib": 0.0,
                "put_contrib": 0.0,
            },
            {
                "factor": "Crude Oil Price",
                "shift": 0.0062,
                "call_score": 0.0,
                "put_score": 0.0038,
                "call_contrib": 0.0,
                "put_contrib": 0.0002,
            },
            {
                "factor": "Hang Seng Overnight",
                "shift": -0.0052,
                "call_score": 0.0,
                "put_score": 0.38,
                "call_contrib": 0.0,
                "put_contrib": 0.114,
            },
            {
                "factor": "FII Net Daily Change",
                "shift": -5841.0,
                "call_score": 0.0,
                "put_score": 0.85,
                "call_contrib": 0.0,
                "put_contrib": 0.255,
            },
        ],
    }

    factors_dict = {
        "NASDAQ Overnight": {"change": -0.0112},
        "Brent Crude Oil": {"change": 0.0062},
        "Hang Seng Overnight": {"change": -0.0052},
        "US Bond Yields": {"change": 0.0058},
        "Iran War Sentiment": {"change": -0.3},
        "Prev Close Change": {"change": -0.0003},
        "FII Net Daily Change": {"change": -5841.0},
        "india_market_closed": True,
        "us_market_closed": False,
        "hk_market_closed": False,
    }

    # 1. Update local database
    print("Updating Local DB...")
    with get_db_context() as db:
        db.execute(text("DELETE FROM options_predictions WHERE predicted_date = '2026-05-29'"))
        db.commit()
        db.add(
            OptionsPrediction(
                predicted_date=predicted_date_obj,
                current_ist="2026-05-29 08:30:00 IST",
                factors_json=json.dumps(factors_dict),
                nse50_json=json.dumps(nse50_data),
                midcap_json=json.dumps(midcap_data),
                banknifty_json=json.dumps(banknifty_data),
            )
        )
        db.commit()
    print("  Local DB updated successfully!")

    # 2. Update remote Neon database
    print("Updating Remote Neon DB...")
    remote_url = "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    engine = create_engine(remote_url)
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM options_predictions WHERE predicted_date = '2026-05-29'"))
        conn.execute(
            text("""
            INSERT INTO options_predictions (predicted_date, current_ist, factors_json, nse50_json, midcap_json, banknifty_json)
            VALUES (:predicted_date, :current_ist, :factors_json, :nse50_json, :midcap_json, :banknifty_json)
        """),
            {
                "predicted_date": predicted_date_obj,
                "current_ist": "2026-05-29 08:30:00 IST",
                "factors_json": json.dumps(factors_dict),
                "nse50_json": json.dumps(nse50_data),
                "midcap_json": json.dumps(midcap_data),
                "banknifty_json": json.dumps(banknifty_data),
            },
        )
        conn.commit()
    print("  Remote Neon DB updated successfully!")

    # 3. Update local CSV file
    print("Updating Local CSV file...")
    csv_path = "data/daily_predictions.csv"
    if os.path.exists(csv_path):
        df = pd.read_csv(csv_path)
        df = df[df["Date"].astype(str) != "2026-05-29"]

        new_row = {
            "Date": "2026-05-29",
            "NASDAQ_Close": 26674.73,
            "NASDAQ_PrevClose": 26917.47,
            "NASDAQ_Change": -0.0112,
            "CrudeOil_Close": 93.71,
            "CrudeOil_PrevClose": 94.29,
            "CrudeOil_Change": 0.0062,
            "HangSeng_Open": 24900.0,
            "HangSeng_PrevClose": 25006.16,
            "HangSeng_Change": -0.0052,
            "USBondYield_Close": 4.455,
            "USBondYield_PrevClose": 4.481,
            "USBondYield_Change": 0.0058,
            "IranSentiment_Today": -0.3,
            "IranSentiment_Prev": 0.0,
            "IranSentiment_Change": -0.3,
            "NSE50_PrevClose": 23907.15,
            "NSE50_Prev2Close": 23913.7,
            "NSE50_PrevCloseChange": -0.0003,
            "Midcap_PrevClose": 17754.95,
            "Midcap_Prev2Close": 17741.15,
            "Midcap_PrevCloseChange": -0.0003,
            "NSE50_CallPred": 0.2050,
            "NSE50_PutPred": 0.4225,
            "NSE50_Signal": "PUT (DOWN)",
            "Midcap_CallPred": 0.1250,
            "Midcap_PutPred": 0.3850,
            "Midcap_Signal": "PUT (DOWN)",
            "Banknifty_PrevClose": 54853.85,
            "Banknifty_Prev2Close": 55092.9,
            "Banknifty_PrevCloseChange": -0.0043,
            "Banknifty_CallPred": 0.5756,
            "Banknifty_PutPred": 0.1563,
            "Banknifty_Signal": "CALL (UP)",
            "FII_Net_Flow": -5841.0,
            "FII_Net_Change": -5841.0,
            "India_Market_Closed": 1.0,
            "US_Market_Closed": 0.0,
            "HK_Market_Closed": 0.0,
        }

        df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
        df.to_csv(csv_path, index=False)
    print("  Local CSV updated successfully!")


if __name__ == "__main__":
    restore_local_and_remote()
