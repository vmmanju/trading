from typing import Any


def get_options_prediction(params: dict[str, Any] = None) -> dict[str, Any]:
    """
    Computes Call/Put predictions for NSE 50 and NSE Midcap using hardcoded
    model parameters from the 100-day tail analysis.

    If within the valid pre-market window (7:00-9:15 AM IST), fetches live
    global cue data. Otherwise, returns the latest prediction from the
    persisted daily_predictions.csv.
    """
    import json
    import os
    import re
    import xml.etree.ElementTree as ET
    from datetime import datetime, timedelta, timezone

    import pandas as pd
    import requests
    import yfinance as yf
    from sqlalchemy import desc, select

    from app.database import get_db_context
    from app.models import OptionsPrediction, OptionsPredictionAccuracy, OptionsTraderState
    from services.confidence_classifier import classify_empirical_confidence

    vix_t1 = None

    # Hardcoded model parameters (from 100-day tail analysis)
    NSE50_PARAMS = {
        "NASDAQ Overnight": {
            "neg_range": (-0.0201, 0.0171),
            "call_coeff": 0.2500,
            "put_coeff": 0.1500,
        },
        "US Bond Yields": {
            "neg_range": (-0.0251, 0.0226),
            "call_coeff": 0.0000,
            "put_coeff": 0.1000,
        },
        "Crude Oil Price": {
            "neg_range": (-0.1024, 0.1156),
            "call_coeff": 0.1500,
            "put_coeff": 0.0500,
        },
        "Hang Seng Overnight": {
            "neg_range": (-0.0197, 0.0132),
            "call_coeff": 0.4500,
            "put_coeff": 0.1500,
        },
        "Iran War Sentiment": {
            "neg_range": (-1.0000, 2.0000),
            "call_coeff": 0.0000,
            "put_coeff": 0.2500,
        },
        "FII Net Daily Change": {
            "neg_range": (-2743.76, 6478.17),
            "call_coeff": 0.0500,
            "put_coeff": 0.2500,
        },
        "Regime Change": {
            "neg_range": (-0.0233, 0.0221),
            "call_coeff": 0.1000,
            "put_coeff": 0.0500,
        },
    }
    MIDCAP_PARAMS = {
        "NASDAQ Overnight": {
            "neg_range": (-0.0201, 0.0218),
            "call_coeff": 0.2000,
            "put_coeff": 0.1500,
        },
        "US Bond Yields": {
            "neg_range": (-0.0251, 0.0226),
            "call_coeff": 0.0000,
            "put_coeff": 0.1000,
        },
        "Crude Oil Price": {
            "neg_range": (-0.0784, 0.1156),
            "call_coeff": 0.1800,
            "put_coeff": 0.2000,
        },
        "Hang Seng Overnight": {
            "neg_range": (-0.0100, 0.0146),
            "call_coeff": 0.3700,
            "put_coeff": 0.5000,
        },
        "Prev Close Change": {
            "neg_range": (-0.0326, 0.0172),
            "call_coeff": 0.1500,
            "put_coeff": 0.0000,
        },
        "Regime Change": {
            "neg_range": (-0.0233, 0.0221),
            "call_coeff": 0.1000,
            "put_coeff": 0.0500,
        },
    }
    BANKNIFTY_PARAMS = {
        "NASDAQ Overnight": {
            "neg_range": (-0.0151, 0.0171),
            "call_coeff": 0.2000,
            "put_coeff": 0.3500,
        },
        "US Bond Yields": {
            "neg_range": (-0.0215, 0.0226),
            "call_coeff": 0.0000,
            "put_coeff": 0.1200,
        },
        "Crude Oil Price": {
            "neg_range": (-0.1024, 0.1156),
            "call_coeff": 0.1200,
            "put_coeff": 0.0400,
        },
        "Hang Seng Overnight": {
            "neg_range": (-0.0197, 0.0087),
            "call_coeff": 0.5000,
            "put_coeff": 0.1400,
        },
        "FII Net Daily Change": {
            "neg_range": (-2213.32, 6478.17),
            "call_coeff": 0.0800,
            "put_coeff": 0.3000,
        },
        "Regime Change": {
            "neg_range": (-0.0233, 0.0221),
            "call_coeff": 0.1000,
            "put_coeff": 0.0500,
        },
    }
    SENSEX_PARAMS = {
        "NASDAQ Overnight": {
            "neg_range": (-0.0159, 0.0280),
            "call_coeff": 0.1111,
            "put_coeff": 0.3636,
        },
        "US Bond Yields": {
            "neg_range": (-0.0132, 0.0166),
            "call_coeff": 0.0000,
            "put_coeff": 0.5000,
        },
        "Crude Oil Price": {
            "neg_range": (-0.0722, 0.1532),
            "call_coeff": 0.1111,
            "put_coeff": 0.0909,
        },
        "Hang Seng Overnight": {
            "neg_range": (-0.0197, 0.0132),
            "call_coeff": 0.7778,
            "put_coeff": 0.0455,
        },
        "Prev Close Change": {
            "neg_range": (-0.0326, 0.0395),
            "call_coeff": 0.0000,
            "put_coeff": 0.0000,
        },
        "FII Net Daily Change": {
            "neg_range": (-6795.7600, 10883.4800),
            "call_coeff": 0.0000,
            "put_coeff": 0.0000,
        },
        "Iran War Sentiment": {"neg_range": (-1.0, 1.0), "call_coeff": 0.0000, "put_coeff": 0.0000},
    }
    FINNIFTY_PARAMS = {
        "NASDAQ Overnight": {"neg_range": (-0.0196, 0.0197), "call_coeff": 0.0, "put_coeff": 0.0},
        "US Bond Yields": {"neg_range": (-0.0247, 0.0227), "call_coeff": 0.0, "put_coeff": 0.0917},
        "Crude Oil Price": {"neg_range": (-0.0319, 0.0394), "call_coeff": 0.0, "put_coeff": 0.0},
        "Hang Seng Overnight": {"neg_range": (-0.0119, 0.0138), "call_coeff": 0.0, "put_coeff": 0.0},
        "GIFT Nifty Overnight": {"neg_range": (-0.0087, 0.0094), "call_coeff": 0.6349, "put_coeff": 0.5456},
        "FII Net Daily Change": {"neg_range": (-5596.75, 6258.98), "call_coeff": 0.3651, "put_coeff": 0.3627},
    }

    def _compute_score(x, a, b, is_call=True):
        m = (a + b) / 2
        if is_call:
            return max(0.0, min(1.0, (x - m) / (b - m))) if b != m else 0.0
        else:
            return max(0.0, min(1.0, (m - x) / (m - a))) if m != a else 0.0

    def _flatten_yf(df):
        if df is None or df.empty:
            return df
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.columns = [str(c).title() for c in df.columns]
        return df

    def _recent_closes(df, count=2, max_date=None):
        if df is None or df.empty:
            return []
        df = _flatten_yf(df)
        col = "Adj Close" if "Adj Close" in df.columns else "Close"
        closes = df[col].dropna()
        if max_date:
            closes = closes[closes.index.map(lambda d: d.date().isoformat() < max_date)]
        closes = closes.tail(count)
        return [(d.date().isoformat(), v) for d, v in zip(closes.index, closes.values)]

    def _hsi_gap(df):
        if df is None or df.empty:
            return None, None, None
        df = _flatten_yf(df)
        df = df.sort_index()
        if len(df) < 2:
            return None, None, None
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        return (
            latest.get("Open"),
            (prev.get("Close") or prev.get("Adj Close")),
            df.index[-1].date().isoformat(),
        )

    def _iran_sentiment(dates):
        url = "https://news.google.com/rss/search?q=Iran+war+OR+Iran+Israel+OR+Iran+conflict&hl=en-IN&gl=IN&ceid=IN:en"
        peace_words = [
            "peace",
            "ceasefire",
            "truce",
            "diplomatic",
            "de-escalat",
            "negotiation",
            "dialog",
            "calm",
            "agreements",
            "deal",
        ]
        violence_words = [
            "strike",
            "attack",
            "missile",
            "drone",
            "war",
            "violence",
            "conflict",
            "clash",
            "retaliat",
            "death",
            "casualties",
            "dead",
            "bomb",
            "blast",
            "fire",
            "threat",
            "escalat",
            "military",
            "tension",
            "fight",
        ]
        sent = {dt: {"score": 1.0, "count": 0, "peace": 0, "violence": 0} for dt in dates}
        try:
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                root = ET.fromstring(r.text)
                for item in root.findall(".//item"):
                    te = item.find("title")
                    pe = item.find("pubDate")
                    if te is None or pe is None:
                        continue
                    dm = re.search(r"\d{1,2}\s+[A-Za-z]{3}\s+\d{4}", pe.text)
                    if dm:
                        dt_iso = datetime.strptime(dm.group(0), "%d %b %Y").date().isoformat()
                        if dt_iso in sent:
                            tl = te.text.lower()
                            if any(w in tl for w in peace_words):
                                sent[dt_iso]["peace"] += 1
                            if any(w in tl for w in violence_words):
                                sent[dt_iso]["violence"] += 1
                            sent[dt_iso]["count"] += 1
        except Exception:
            pass
        for dt, d in sent.items():
            total = d["peace"] + d["violence"]
            d["score"] = round((d["peace"] - d["violence"]) / total, 2) if total > 0 else 1.0
        return sent

    def _get_fii_dii_data():
        url = "https://www.niftytrader.in/fii-dii-activity/"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }
        try:
            r = requests.get(url, headers=headers, timeout=15)
            if r.status_code == 200:
                from bs4 import BeautifulSoup

                soup = BeautifulSoup(r.text, "html.parser")
                next_data_script = soup.find("script", id="__NEXT_DATA__")
                if next_data_script:
                    data = json.loads(next_data_script.string)
                    try:
                        fii_dii_list = data["props"]["pageProps"]["series"]
                        if fii_dii_list and isinstance(fii_dii_list, list):
                            records = {}
                            for item in fii_dii_list:
                                dt = item.get("created_at")
                                if dt:
                                    date_str = dt[:10]
                                    records[date_str] = {
                                        "fii_net": item.get("fii_net_value", 0.0),
                                        "dii_net": item.get("dii_net_value", 0.0),
                                    }
                            return records
                    except KeyError:
                        pass
                    try:
                        fii_dii_list = data["props"]["pageProps"]["initialChartData"]["data"][
                            "fii_dii_data"
                        ]
                        records = {}
                        for item in fii_dii_list:
                            dt = item.get("created_at")
                            if dt:
                                date_str = dt[:10]
                                records[date_str] = {
                                    "fii_net": item.get("fii_net_value", 0.0),
                                    "dii_net": item.get("dii_net_value", 0.0),
                                }
                        return records
                    except KeyError:
                        try:
                            indices_data = data["props"]["pageProps"]["initialDatesData"]["data"][
                                "indices_data"
                            ]
                            records = {}
                            for item in indices_data:
                                dt = item.get("created_at")
                                if dt:
                                    date_str = dt[:10]
                                    records[date_str] = {
                                        "fii_net": item.get("fii_net_value", 0.0),
                                        "dii_net": item.get("dii_net_value", 0.0),
                                    }
                            return records
                        except Exception:
                            pass
        except Exception as e:
            print("DEBUG Scraper Exception in options prediction:", e)
        return {}

    # Check time window
    IST = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(IST)
    hour_min = now_ist.hour * 60 + now_ist.minute
    in_window = 420 <= hour_min <= 555 and now_ist.weekday() < 5  # 7:00-9:15 AM on weekdays
    if os.environ.get("MOCK_IN_WINDOW") == "True":
        in_window = True
    is_weekday = now_ist.weekday() < 5
    today_iso = now_ist.date().isoformat()

    # Determine if this is a delayed same-day calculation (Rule 2)
    is_delayed_today_calc = is_weekday and hour_min > 555

    # Try to load CSV data
    from pathlib import Path
    _proj_root = Path(__file__).resolve().parent.parent.parent.parent
    csv_path = str(_proj_root / "data" / "daily_predictions.csv")

    def _parse_csv_row(csv_row):
        try:
            call_p = float(csv_row.get("NSE50_CallPred", 0))
            put_p = float(csv_row.get("NSE50_PutPred", 0))
            mid_call = float(csv_row.get("Midcap_CallPred", 0))
            mid_put = float(csv_row.get("Midcap_PutPred", 0))
            bnk_call = float(csv_row.get("Banknifty_CallPred", 0))
            bnk_put = float(csv_row.get("Banknifty_PutPred", 0))
            return {
                "source": "cached",
                "note": "Showing locked prediction loaded from local CSV cache.",
                "current_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "predicted_date": str(csv_row.get("Date")),
                "india_market_closed": bool(csv_row.get("India_Market_Closed", False)),
                "us_market_closed": bool(csv_row.get("US_Market_Closed", False)),
                "hk_market_closed": bool(csv_row.get("HK_Market_Closed", False)),
                "factors": {
                    "NASDAQ Overnight": {"change": float(csv_row.get("NASDAQ_Change", 0))},
                    "Brent Crude Oil": {"change": float(csv_row.get("CrudeOil_Change", 0))},
                    "Hang Seng Overnight": {"change": float(csv_row.get("HangSeng_Change", 0))},
                    "US Bond Yields": {"change": float(csv_row.get("USBondYield_Change", 0))},
                    "Iran War Sentiment": {"change": float(csv_row.get("IranSentiment_Change", 0))},
                    "Prev Close Change": {"change": float(csv_row.get("NSE50_PrevCloseChange", 0))},
                    "FII Net Daily Change": {"change": float(csv_row.get("FII_Net_Change", 0))},
                    "Regime Change": {"change": float(csv_row.get("RegimeChange_Change", 0))},
                },
                "nse50": {
                    "call_pred": round(call_p, 4),
                    "put_pred": round(put_p, 4),
                    "signal": csv_row.get("NSE50_Signal", "N/A"),
                    "confidence": classify_empirical_confidence(
                        "Nifty 50", csv_row.get("NSE50_Signal", "CALL"), call_p - put_p
                    )[0],
                },
                "midcap": {
                    "call_pred": round(mid_call, 4),
                    "put_pred": round(mid_put, 4),
                    "signal": csv_row.get("Midcap_Signal", "N/A"),
                    "confidence": classify_empirical_confidence(
                        "Nifty Midcap 50", csv_row.get("Midcap_Signal", "CALL"), mid_call - mid_put
                    )[0],
                },
                "banknifty": {
                    "call_pred": round(bnk_call, 4),
                    "put_pred": round(bnk_put, 4),
                    "signal": csv_row.get("Banknifty_Signal", "N/A"),
                    "confidence": classify_empirical_confidence(
                        "Bank Nifty", csv_row.get("Banknifty_Signal", "CALL"), bnk_call - bnk_put
                    )[0],
                },
            }
        except Exception:
            return None

    def _check_db_for_date(target_date):
        try:
            with get_db_context() as db:
                stmt = select(OptionsPrediction).where(
                    OptionsPrediction.predicted_date == target_date
                )
                row = db.execute(stmt).scalar_one_or_none()
                if row:
                    facs = json.loads(row.factors_json)
                    return {
                        "source": "cached",
                        "note": f"Showing locked prediction computed for today's session ({target_date.isoformat()}).",
                        "current_ist": row.current_ist,
                        "predicted_date": row.predicted_date.isoformat(),
                        "india_market_closed": facs.get("india_market_closed", False),
                        "us_market_closed": facs.get("us_market_closed", False),
                        "hk_market_closed": facs.get("hk_market_closed", False),
                        "factors": facs,
                        "nse50": json.loads(row.nse50_json),
                        "midcap": json.loads(row.midcap_json),
                        "banknifty": json.loads(row.banknifty_json) if row.banknifty_json else {},
                        "sensex": (
                            json.loads(row.sensex_json) if getattr(row, "sensex_json", None) else {}
                        ),
                        "finnifty": (
                            json.loads(row.finnifty_json) if getattr(row, "finnifty_json", None) else {}
                        ),
                    }

                stmt_state = select(OptionsTraderState.state_json).where(
                    OptionsTraderState.key == "active_state"
                )
                state_res = db.execute(stmt_state).scalar()
                if state_res:
                    state_data = json.loads(state_res)
                    t_str = target_date.isoformat()
                    t_pred = state_data.get("predictions", {}).get(t_str)
                    if t_pred:

                        def map_item(p_data):
                            sig = p_data.get("signal")
                            sig_db = "UNDECIDED"
                            if sig == "CALL":
                                sig_db = "CALL (UP)"
                            elif sig == "PUT":
                                sig_db = "PUT (DOWN)"
                            return {
                                "call_pred": float(p_data.get("call_score", 0.0)),
                                "put_pred": float(p_data.get("put_score", 0.0)),
                                "signal": sig_db,
                                "confidence": p_data.get("confidence", "LOW"),
                                "margin": abs(
                                    float(p_data.get("call_score", 0.0))
                                    - float(p_data.get("put_score", 0.0))
                                ),
                            }

                        return {
                            "source": "cached",
                            "note": f"Showing locked prediction from active trading state for {t_str}.",
                            "current_ist": datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
                            "predicted_date": t_str,
                            "india_market_closed": False,
                            "us_market_closed": False,
                            "hk_market_closed": False,
                            "factors": {},
                            "nse50": map_item(t_pred.get("Nifty 50", {})),
                            "midcap": map_item(t_pred.get("NSE Midcap", {})),
                            "banknifty": map_item(t_pred.get("Bank Nifty", {})),
                            "sensex": map_item(t_pred.get("SENSEX", {})),
                            "finnifty": map_item(t_pred.get("Finnifty", {})),
                        }
        except Exception:
            pass
        return None

    def _check_csv_for_date(target_date_str):
        if os.path.exists(csv_path):
            try:
                df_csv = pd.read_csv(csv_path)
                if not df_csv.empty:
                    df_csv["Date"] = df_csv["Date"].astype(str)
                    df_today = df_csv[df_csv["Date"] == target_date_str]
                    if not df_today.empty:
                        parsed = _parse_csv_row(df_today.iloc[-1].to_dict())
                        if parsed:
                            parsed["note"] = (
                                f"Showing locked prediction loaded from local CSV cache for {target_date_str}."
                            )
                            return parsed
            except Exception:
                pass
        return None

    cached_entry = None
    is_weekend = now_ist.weekday() >= 5
    friday_iso = None
    is_web = os.getenv("ENVIRONMENT") == "web"

    if is_web:
        if is_weekend:
            friday_offset = 1 if now_ist.weekday() == 5 else 2
            friday_date = (now_ist - timedelta(days=friday_offset)).date()
            friday_iso = friday_date.isoformat()
            cached_entry = _check_db_for_date(friday_date) or _check_csv_for_date(friday_iso)
            if cached_entry:
                cached_entry["note"] = (
                    f"Showing locked prediction loaded from cache for Friday's session ({friday_iso})."
                )
        else:
            limit_date = now_ist.date()
            cached_entry = _check_db_for_date(limit_date) or _check_csv_for_date(today_iso)
            if not cached_entry:
                try:
                    with get_db_context() as db:
                        stmt = (
                            select(OptionsPrediction)
                            .where(OptionsPrediction.predicted_date <= limit_date)
                            .order_by(desc(OptionsPrediction.predicted_date))
                            .limit(1)
                        )
                        row = db.execute(stmt).scalar_one_or_none()
                        if row:
                            facs = json.loads(row.factors_json)
                            cached_entry = {
                                "source": "cached",
                                "note": f"Showing latest prediction for {row.predicted_date.isoformat()} (Cloud Cache).",
                                "current_ist": row.current_ist,
                                "predicted_date": row.predicted_date.isoformat(),
                                "india_market_closed": facs.get("india_market_closed", False),
                                "us_market_closed": facs.get("us_market_closed", False),
                                "hk_market_closed": facs.get("hk_market_closed", False),
                                "factors": facs,
                                "nse50": json.loads(row.nse50_json),
                                "midcap": json.loads(row.midcap_json),
                                "banknifty": (
                                    json.loads(row.banknifty_json) if row.banknifty_json else {}
                                ),
                                "sensex": (
                                    json.loads(row.sensex_json)
                                    if getattr(row, "sensex_json", None)
                                    else {}
                                ),
                                "finnifty": (
                                    json.loads(row.finnifty_json)
                                    if getattr(row, "finnifty_json", None)
                                    else {}
                                ),
                            }
                except Exception:
                    pass
    elif is_weekend:
        friday_offset = 1 if now_ist.weekday() == 5 else 2
        friday_date = (now_ist - timedelta(days=friday_offset)).date()
        friday_iso = friday_date.isoformat()
        cached_entry = _check_db_for_date(friday_date) or _check_csv_for_date(friday_iso)
        if cached_entry:
            cached_entry["note"] = (
                f"Showing locked prediction loaded from cache for Friday's session ({friday_iso})."
            )
    elif in_window:
        pass
    else:
        if is_delayed_today_calc:
            cached_entry = _check_db_for_date(now_ist.date()) or _check_csv_for_date(today_iso)
        else:
            if is_weekday and hour_min < 420:
                limit_date = (now_ist - timedelta(days=1)).date()
            else:
                limit_date = now_ist.date()

            try:
                with get_db_context() as db:
                    stmt = (
                        select(OptionsPrediction)
                        .where(OptionsPrediction.predicted_date <= limit_date)
                        .order_by(desc(OptionsPrediction.predicted_date))
                        .limit(1)
                    )
                    row = db.execute(stmt).scalar_one_or_none()
                    if row:
                        facs = json.loads(row.factors_json)
                        cached_entry = {
                            "source": "cached",
                            "note": f"Showing locked prediction for {row.predicted_date.isoformat()}.",
                            "current_ist": row.current_ist,
                            "predicted_date": row.predicted_date.isoformat(),
                            "india_market_closed": facs.get("india_market_closed", False),
                            "us_market_closed": facs.get("us_market_closed", False),
                            "hk_market_closed": facs.get("hk_market_closed", False),
                            "factors": facs,
                            "nse50": json.loads(row.nse50_json),
                            "midcap": json.loads(row.midcap_json),
                            "banknifty": (
                                json.loads(row.banknifty_json) if row.banknifty_json else {}
                            ),
                            "sensex": (
                                json.loads(row.sensex_json)
                                if getattr(row, "sensex_json", None)
                                else {}
                            ),
                            "finnifty": (
                                json.loads(row.finnifty_json)
                                if getattr(row, "finnifty_json", None)
                                else {}
                            ),
                        }
            except Exception:
                pass

            if not cached_entry and os.path.exists(csv_path):
                try:
                    df_csv = pd.read_csv(csv_path)
                    if not df_csv.empty:
                        df_csv["Date"] = df_csv["Date"].astype(str)
                        df_filtered = df_csv[df_csv["Date"] <= limit_date.isoformat()].sort_values(
                            by="Date", ascending=False
                        )
                        if not df_filtered.empty:
                            cached_entry = _parse_csv_row(df_filtered.iloc[0].to_dict())
                except Exception:
                    pass

    def _sanitize_cached_entry(entry):
        if not entry or not isinstance(entry, dict):
            return entry

        index_map = [
            ("nse50", "Nifty 50"),
            ("midcap", "Nifty Midcap 50"),
            ("banknifty", "Bank Nifty"),
            ("sensex", "SENSEX"),
        ]

        for key, idx_name in index_map:
            d = entry.get(key)
            if isinstance(d, dict) and "call_pred" in d and "put_pred" in d:
                c_score = float(d.get("call_pred", 0.0))
                p_score = float(d.get("put_pred", 0.0))
                diff = c_score - p_score
                sig = str(d.get("signal", ""))
                raw_sig = "CALL" if "CALL" in sig else ("PUT" if "PUT" in sig else "UNDECIDED")
                conf_raw, low_no_trade = classify_empirical_confidence(idx_name, raw_sig, diff)
                if low_no_trade or d.get("confidence") == "NO TRADE":
                    d["confidence"] = "NO TRADE"
                else:
                    d["confidence"] = conf_raw
        return entry

    if cached_entry:
        return _sanitize_cached_entry(cached_entry)

    # ── LIVE PREDICTION ──
    try:
        today_dt = now_ist
        today_iso = today_dt.date().isoformat()

        predicted_date = today_iso
        if is_weekend:
            predicted_date = friday_iso
        elif is_delayed_today_calc:
            predicted_date = today_iso
        else:
            nse_temp = yf.download(
                "^NSEI",
                start=(today_dt - timedelta(days=10)).date().isoformat(),
                end=(today_dt + timedelta(days=1)).date().isoformat(),
                progress=False,
                threads=False,
            )
            if not nse_temp.empty:
                nse_closes_temp = _recent_closes(nse_temp, count=2)
                if len(nse_closes_temp) >= 1:
                    t_minus_1_temp = nse_closes_temp[-1][0]
                    if today_iso == t_minus_1_temp:
                        if today_dt.weekday() == 4:  # Friday
                            predicted_date = (today_dt + timedelta(days=3)).date().isoformat()
                        elif today_dt.weekday() == 5:  # Saturday
                            predicted_date = (today_dt + timedelta(days=2)).date().isoformat()
                        elif today_dt.weekday() == 6:  # Sunday
                            predicted_date = (today_dt + timedelta(days=1)).date().isoformat()
                        else:
                            predicted_date = (today_dt + timedelta(days=1)).date().isoformat()

        global_end = predicted_date
        hsi_end = (
            (datetime.strptime(predicted_date, "%Y-%m-%d") + timedelta(days=1)).date().isoformat()
        )

        nse_hist = yf.download(
            "^NSEI",
            start=(datetime.strptime(predicted_date, "%Y-%m-%d") - timedelta(days=15))
            .date()
            .isoformat(),
            end=global_end,
            progress=False,
            threads=False,
        )
        if nse_hist.empty:
            return {"error": "Cannot fetch NSE index data from Yahoo Finance."}

        nse_closes = _recent_closes(nse_hist, count=3)
        if len(nse_closes) < 3:
            return {"error": "Insufficient NSE trading sessions found."}

        t_minus_1_dt, t_minus_1_cl = nse_closes[-1]
        t_minus_2_dt, t_minus_2_cl = nse_closes[-2]

        prev_close_change = (t_minus_1_cl - t_minus_2_cl) / t_minus_2_cl

        # Midcap prev close change
        midcap_hist = yf.download(
            "^NSEMDCP50",
            start=(datetime.strptime(t_minus_2_dt, "%Y-%m-%d") - timedelta(days=2))
            .date()
            .isoformat(),
            end=(datetime.strptime(t_minus_1_dt, "%Y-%m-%d") + timedelta(days=1))
            .date()
            .isoformat(),
            progress=False,
            threads=False,
        )
        midcap_closes = _recent_closes(midcap_hist, count=2)
        mid_prev_change = prev_close_change
        if len(midcap_closes) >= 2:
            mid_prev_change = (midcap_closes[-1][1] - midcap_closes[-2][1]) / midcap_closes[-2][1]

        # Bank Nifty prev close data
        banknifty_hist = yf.download(
            "^NSEBANK",
            start=(datetime.strptime(t_minus_2_dt, "%Y-%m-%d") - timedelta(days=2))
            .date()
            .isoformat(),
            end=(datetime.strptime(t_minus_1_dt, "%Y-%m-%d") + timedelta(days=1))
            .date()
            .isoformat(),
            progress=False,
            threads=False,
        )
        banknifty_closes = _recent_closes(banknifty_hist, count=2)
        bnk_prev_change = prev_close_change
        bnk_prev_cl = 0.0
        bnk_prev2_cl = 0.0
        if len(banknifty_closes) >= 2:
            bnk_prev_change = (
                banknifty_closes[-1][1] - banknifty_closes[-2][1]
            ) / banknifty_closes[-2][1]
            bnk_prev_cl = banknifty_closes[-1][1]
            bnk_prev2_cl = banknifty_closes[-2][1]

        tickers = {
            "NASDAQ": "^IXIC",
            "US Bond Yields": "^TNX",
            "Crude Oil": "BZ=F",
            "Hang Seng": "^HSI",
            "India VIX": "^INDIAVIX",
            "SENSEX": "^BSESN",
        }
        gd = {}
        for name, ticker in tickers.items():
            end_date = hsi_end if name == "Hang Seng" else global_end
            gd[name] = yf.download(
                ticker,
                start=(datetime.strptime(predicted_date, "%Y-%m-%d") - timedelta(days=10))
                .date()
                .isoformat(),
                end=end_date,
                progress=False,
                threads=False,
            )

        pred_date_obj = datetime.strptime(predicted_date, "%Y-%m-%d")
        if pred_date_obj.weekday() == 0:  # Monday
            expected_prev_date = (pred_date_obj - timedelta(days=3)).date().isoformat()
        else:
            expected_prev_date = (pred_date_obj - timedelta(days=1)).date().isoformat()

        NSE_HOLIDAYS_2026 = {
            "2026-01-26",
            "2026-03-03",
            "2026-03-26",
            "2026-03-31",
            "2026-04-03",
            "2026-04-14",
            "2026-05-01",
            "2026-05-28",
            "2026-06-26",
            "2026-09-14",
            "2026-10-02",
            "2026-10-20",
            "2026-11-10",
            "2026-11-24",
            "2026-12-25",
        }
        HSI_HOLIDAYS_2026 = {
            "2026-01-01",
            "2026-02-17",
            "2026-02-18",
            "2026-02-19",
            "2026-04-03",
            "2026-04-06",
            "2026-04-07",
            "2026-05-01",
            "2026-05-25",
            "2026-06-19",
            "2026-07-01",
            "2026-10-01",
            "2026-10-19",
            "2026-12-25",
        }
        US_HOLIDAYS_2026 = {
            "2026-01-01",
            "2026-01-19",
            "2026-02-16",
            "2026-04-03",
            "2026-05-25",
            "2026-06-19",
            "2026-07-03",
            "2026-09-07",
            "2026-11-26",
            "2026-12-25",
        }

        def _is_market_closed(df, prev_date_str, market_name=None):
            try:
                dt_obj = datetime.strptime(prev_date_str, "%Y-%m-%d")
                if dt_obj.weekday() >= 5:
                    return True
            except Exception:
                pass

            if df is not None and not df.empty:
                df = _flatten_yf(df)
                dates = [d.date().isoformat() for d in df.index]
                if prev_date_str in dates:
                    return False

            if market_name == "NSE" and prev_date_str in NSE_HOLIDAYS_2026 or market_name == "Hang Seng" and prev_date_str in HSI_HOLIDAYS_2026 or market_name == "NASDAQ" and prev_date_str in US_HOLIDAYS_2026:
                return True

            fallback_ticker = None
            if market_name == "NSE":
                fallback_ticker = "RELIANCE.NS"
            elif market_name == "Hang Seng":
                fallback_ticker = "0700.HK"
            elif market_name == "NASDAQ":
                fallback_ticker = "AAPL"

            if fallback_ticker:
                try:
                    start_val = (
                        (datetime.strptime(prev_date_str, "%Y-%m-%d") - timedelta(days=3))
                        .date()
                        .isoformat()
                    )
                    end_val = (
                        (datetime.strptime(prev_date_str, "%Y-%m-%d") + timedelta(days=2))
                        .date()
                        .isoformat()
                    )
                    fallback_df = yf.download(
                        fallback_ticker, start=start_val, end=end_val, progress=False, threads=False
                    )
                    if fallback_df is not None and not fallback_df.empty:
                        fallback_df = _flatten_yf(fallback_df)
                        fallback_dates = [d.date().isoformat() for d in fallback_df.index]
                        if prev_date_str in fallback_dates:
                            return False
                except Exception:
                    pass

            return True

        india_market_closed = _is_market_closed(nse_hist, expected_prev_date, "NSE")
        us_market_closed = _is_market_closed(gd["NASDAQ"], expected_prev_date, "NASDAQ")
        hk_market_closed = _is_market_closed(gd["Hang Seng"], expected_prev_date, "Hang Seng")

        nc = _recent_closes(gd["NASDAQ"], 2, predicted_date)
        nas_shift = (nc[-1][1] - nc[-2][1]) / nc[-2][1] if len(nc) >= 2 else 0.0

        yc = _recent_closes(gd["US Bond Yields"], 2, predicted_date)
        yld_shift = (yc[-2][1] - yc[-1][1]) / yc[-1][1] if len(yc) >= 2 else 0.0

        oc = _recent_closes(gd["Crude Oil"], 2, predicted_date)
        oil_shift = (oc[-2][1] - oc[-1][1]) / oc[-1][1] if len(oc) >= 2 else 0.0

        h_op, h_prev_cl, h_dt = _hsi_gap(gd["Hang Seng"])
        hsi_shift = (h_op - h_prev_cl) / h_prev_cl if h_op and h_prev_cl else 0.0

        vc = _recent_closes(gd["India VIX"], 1, predicted_date)
        vix_t1 = vc[-1][1] if len(vc) >= 1 else None
        vix_is_fresh = False
        if len(vc) >= 1:
            vix_dt1 = vc[-1][0]
            vix_is_fresh = (vix_dt1 == expected_prev_date) or india_market_closed

        sd = _iran_sentiment([t_minus_1_dt, predicted_date])
        s_t1 = sd.get(t_minus_1_dt, {}).get("score", 1.0)
        s_t = sd.get(predicted_date, {}).get("score", 1.0)
        sent_shift = s_t - s_t1

        fii_recs = _get_fii_dii_data()
        f_t1 = fii_recs.get(t_minus_1_dt, {}).get("fii_net", 0.0)
        f_t2 = fii_recs.get(t_minus_2_dt, {}).get("fii_net", 0.0)
        fii_shift = f_t1 - f_t2

        regime_change_shift = 0.0
        try:
            from services.sector_analytics import get_stocks_by_sector

            sec_map = get_stocks_by_sector()
            indian_cd_ids = []
            exclude_us = {
                "AMZN",
                "TSLA",
                "BKNG",
                "ABNB",
                "LULU",
                "ROST",
                "ORLY",
                "CPRT",
                "FAST",
                "EBAY",
                "PAYX",
                "SBUX",
                "MAR",
                "LCID",
                "RIVN",
            }
            for sec_name in [
                "Consumer Durables",
                "Consumer Services",
                "Consumer Staples",
                "Automobile and Auto Components",
            ]:
                for item in sec_map.get(sec_name, []):
                    sym = str(item.get("symbol", ""))
                    if sym.endswith(".NS") or sym not in exclude_us:
                        indian_cd_ids.append(item["stock_id"])
            if indian_cd_ids:
                from app.models import Price

                with get_db_context() as db:
                    stmt = (
                        select(Price.date, Price.stock_id, Price.close)
                        .where(Price.stock_id.in_(indian_cd_ids), Price.date < predicted_date)
                        .order_by(Price.date)
                    )
                    p_rows = db.execute(stmt).all()
                if p_rows:
                    pdf = pd.DataFrame(p_rows, columns=["date", "stock_id", "close"])
                    prices_w = pdf.pivot(
                        index="date", columns="stock_id", values="close"
                    ).sort_index()
                    s_rets = prices_w.pct_change()
                    sec_d = s_rets.mean(axis=1).dropna()
                    if not sec_d.empty:
                        regime_change_shift = float(sec_d.iloc[-1])
        except Exception:
            pass

        shifts = {
            "NASDAQ Overnight": nas_shift,
            "US Bond Yields": yld_shift,
            "Crude Oil Price": oil_shift,
            "Hang Seng Overnight": hsi_shift,
            "Iran War Sentiment": sent_shift,
            "Prev Close Change": prev_close_change,
            "FII Net Daily Change": fii_shift,
            "Regime Change": regime_change_shift,
        }

        missing_factors = []
        if len(nc) < 2:
            missing_factors.append("NASDAQ Overnight")
        if len(yc) < 2:
            missing_factors.append("US Bond Yields")
        if len(oc) < 2:
            missing_factors.append("Crude Oil Price")
        if h_op is None or h_prev_cl is None:
            missing_factors.append("Hang Seng Overnight")
        if not fii_recs or t_minus_1_dt not in fii_recs or t_minus_2_dt not in fii_recs:
            missing_factors.append("FII Net Daily Change")
        if len(nse_closes) < 3:
            missing_factors.append("Prev Close Change")

        y_high, y_low, y_close = None, None, None
        try:
            nse_hist_flat = _flatten_yf(nse_hist)
            y_row = nse_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])
        except Exception:
            pass

        today_open = None
        if y_high is not None and y_low is not None and y_close is not None:
            try:
                today_df = yf.download("^NSEI", start=predicted_date, progress=False)
                if not today_df.empty:
                    today_df_flat = _flatten_yf(today_df)
                    target_dt = pd.to_datetime(predicted_date)
                    if target_dt in today_df_flat.index:
                        today_row = today_df_flat.loc[target_dt]
                        if pd.notna(today_row.get("Open")):
                            today_open = float(today_row["Open"])
            except Exception:
                pass

        call_mul, put_mul = 1.0, 1.0
        n50_pos = None
        if (
            today_open is not None
            and y_high is not None
            and y_low is not None
            and y_close is not None
        ):
            try:
                p_pivot = (y_high + y_low + y_close) / 3.0
                s1_support = (2.0 * p_pivot) - y_high
                r1_resistance = (2.0 * p_pivot) - y_low
                range_width = r1_resistance - s1_support
                if range_width > 0:
                    n50_pos = (today_open - s1_support) / range_width
                    pos_clamped = max(0.0, min(1.0, n50_pos))
                    call_mul = pos_clamped
                    put_mul = 1.0 - pos_clamped
            except Exception:
                pass

        bnk_pos = None
        try:
            bnk_hist_flat = _flatten_yf(banknifty_hist)
            y_row = bnk_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            bnk_high = float(y_row["High"])
            bnk_low = float(y_row["Low"])
            bnk_close = float(y_row["Close"])

            p_pivot = (bnk_high + bnk_low + bnk_close) / 3.0
            bnk_s1 = (2.0 * p_pivot) - bnk_high
            bnk_r1 = (2.0 * p_pivot) - bnk_low
            bnk_range = bnk_r1 - bnk_s1

            bnk_open = None
            today_df = yf.download("^NSEBANK", start=predicted_date, progress=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        bnk_open = float(today_row["Open"])
            if bnk_open is not None and bnk_range > 0:
                bnk_pos = (bnk_open - bnk_s1) / bnk_range
        except Exception:
            pass

        mid_pos = None
        mid_open = None
        try:
            mid_hist_flat = _flatten_yf(midcap_hist)
            y_row = mid_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            mid_high = float(y_row["High"])
            mid_low = float(y_row["Low"])
            mid_close = float(y_row["Close"])

            p_pivot = (mid_high + mid_low + mid_close) / 3.0
            mid_s1 = (2.0 * p_pivot) - mid_high
            mid_r1 = (2.0 * p_pivot) - mid_low
            mid_range = mid_r1 - mid_s1

            mid_open = None
            today_df = yf.download("^NSEMDCP50", start=predicted_date, progress=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        mid_open = float(today_row["Open"])
            if mid_open is not None and mid_range > 0:
                mid_pos = (mid_open - mid_s1) / mid_range
        except Exception:
            pass

        bsesn_pos = None
        bsesn_call_mul, bsesn_put_mul = 1.0, 1.0
        try:
            bsesn_hist_flat = _flatten_yf(gd["SENSEX"])
            y_row = bsesn_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]
            y_high = float(y_row["High"])
            y_low = float(y_row["Low"])
            y_close = float(y_row["Close"])

            p_pivot = (y_high + y_low + y_close) / 3.0
            s1_support = (2.0 * p_pivot) - y_high
            r1_resistance = (2.0 * p_pivot) - y_low
            range_width = r1_resistance - s1_support

            bsesn_open = None
            today_df = yf.download("^BSESN", start=predicted_date, progress=False, threads=False)
            if not today_df.empty:
                today_df_flat = _flatten_yf(today_df)
                target_dt = pd.to_datetime(predicted_date)
                if target_dt in today_df_flat.index:
                    today_row = today_df_flat.loc[target_dt]
                    if pd.notna(today_row.get("Open")):
                        bsesn_open = float(today_row["Open"])
            if bsesn_open is not None and range_width > 0:
                bsesn_pos = (bsesn_open - s1_support) / range_width
                pos_clamped = max(0.0, min(1.0, bsesn_pos))
                bsesn_call_mul = pos_clamped
                bsesn_put_mul = 1.0 - pos_clamped
        except Exception:
            pass

        n50_call, n50_put = 0.0, 0.0
        n50_details = []
        for f, p in NSE50_PARAMS.items():
            x = shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            n50_call += cc
            n50_put += pc
            n50_details.append(
                {
                    "factor": f,
                    "shift": round(x, 4),
                    "call_score": round(cs, 4),
                    "put_score": round(ps, 4),
                    "call_contrib": round(cc, 4),
                    "put_contrib": round(pc, 4),
                }
            )

        if call_mul != 1.0 or put_mul != 1.0:
            n50_call *= call_mul
            n50_put *= put_mul
            for item in n50_details:
                item["call_contrib"] = round(item["call_contrib"] * call_mul, 4)
                item["put_contrib"] = round(item["put_contrib"] * put_mul, 4)

        n50_missing = [f for f in NSE50_PARAMS if f in missing_factors]
        if n50_missing:
            n50_sig = "UNRELIABLE / SKIPPED"
        else:
            n50_sig = (
                "CALL (UP)"
                if n50_call > n50_put
                else ("PUT (DOWN)" if n50_put > n50_call else "UNDECIDED")
            )
        n50_margin = abs(n50_call - n50_put)

        mid_shifts = shifts.copy()
        mid_shifts["Prev Close Change"] = mid_prev_change
        mid_call, mid_put = 0.0, 0.0
        mid_details = []
        for f, p in MIDCAP_PARAMS.items():
            x = mid_shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            mid_call += cc
            mid_put += pc
            mid_details.append(
                {
                    "factor": f,
                    "shift": round(x, 4),
                    "call_score": round(cs, 4),
                    "put_score": round(ps, 4),
                    "call_contrib": round(cc, 4),
                    "put_contrib": round(pc, 4),
                }
            )

        midcap_missing = [f for f in MIDCAP_PARAMS if f in missing_factors]
        if midcap_missing:
            mid_sig = "UNRELIABLE / SKIPPED"
        else:
            mid_sig = (
                "CALL (UP)"
                if mid_call > mid_put
                else ("PUT (DOWN)" if mid_put > mid_call else "UNDECIDED")
            )
        mid_margin = abs(mid_call - mid_put)

        banknifty_call, banknifty_put = 0.0, 0.0
        banknifty_details = []
        for f, p in BANKNIFTY_PARAMS.items():
            x = shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            banknifty_call += cc
            banknifty_put += pc
            banknifty_details.append(
                {
                    "factor": f,
                    "shift": round(x, 4),
                    "call_score": round(cs, 4),
                    "put_score": round(ps, 4),
                    "call_contrib": round(cc, 4),
                    "put_contrib": round(pc, 4),
                }
            )

        banknifty_missing = [f for f in BANKNIFTY_PARAMS if f in missing_factors]
        if banknifty_missing:
            banknifty_sig = "UNRELIABLE / SKIPPED"
        else:
            banknifty_sig = (
                "CALL (UP)"
                if banknifty_call > banknifty_put
                else ("PUT (DOWN)" if banknifty_put > banknifty_call else "UNDECIDED")
            )
        banknifty_margin = abs(banknifty_call - banknifty_put)

        sensex_shifts = shifts.copy()
        sensex_call, sensex_put = 0.0, 0.0
        sensex_details = []
        for f, p in SENSEX_PARAMS.items():
            x = sensex_shifts[f]
            a, b = p["neg_range"]
            cs = _compute_score(x, a, b, True)
            ps = _compute_score(x, a, b, False)
            cc = p["call_coeff"] * cs
            pc = p["put_coeff"] * ps
            sensex_call += cc
            sensex_put += pc
            sensex_details.append(
                {
                    "factor": f,
                    "shift": round(x, 4),
                    "call_score": round(cs, 4),
                    "put_score": round(ps, 4),
                    "call_contrib": round(cc, 4),
                    "put_contrib": round(pc, 4),
                }
            )

        if bsesn_call_mul != 1.0 or bsesn_put_mul != 1.0:
            sensex_call *= bsesn_call_mul
            sensex_put *= bsesn_put_mul
            for item in sensex_details:
                item["call_contrib"] = round(item["call_contrib"] * bsesn_call_mul, 4)
                item["put_contrib"] = round(item["put_contrib"] * bsesn_put_mul, 4)

        sensex_missing = [f for f in SENSEX_PARAMS if f in missing_factors]
        if sensex_missing:
            sensex_sig = "UNRELIABLE / SKIPPED"
        else:
            sensex_sig = (
                "CALL (UP)"
                if sensex_call > sensex_put
                else ("PUT (DOWN)" if sensex_put > sensex_call else "UNDECIDED")
            )
        sensex_margin = abs(sensex_call - sensex_put)

        n50_raw_sig = "CALL" if "CALL" in n50_sig else ("PUT" if "PUT" in n50_sig else "UNDECIDED")
        mid_raw_sig = "CALL" if "CALL" in mid_sig else ("PUT" if "PUT" in mid_sig else "UNDECIDED")
        bnk_raw_sig = (
            "CALL"
            if "CALL" in banknifty_sig
            else ("PUT" if "PUT" in banknifty_sig else "UNDECIDED")
        )
        snx_raw_sig = (
            "CALL" if "CALL" in sensex_sig else ("PUT" if "PUT" in sensex_sig else "UNDECIDED")
        )

        n50_conf_raw, n50_low_no_trade = classify_empirical_confidence(
            "Nifty 50", n50_raw_sig, n50_call - n50_put
        )
        mid_conf_raw, mid_low_no_trade = classify_empirical_confidence(
            "Nifty Midcap 50", mid_raw_sig, mid_call - mid_put
        )
        bnk_conf_raw, bnk_low_no_trade = classify_empirical_confidence(
            "Bank Nifty", bnk_raw_sig, banknifty_call - banknifty_put
        )
        snx_conf_raw, snx_low_no_trade = classify_empirical_confidence(
            "SENSEX", snx_raw_sig, sensex_call - sensex_put
        )

        ml_preds = {}
        try:
            from services.same_day_options_predictor.inference import predict_same_day

            ml_res = predict_same_day(as_of_date=predicted_date, use_cache=True)
            if ml_res and "predictions" in ml_res:
                ml_preds = ml_res["predictions"]
        except Exception:
            pass

        n50_ml_dir = ml_preds.get("Nifty 50", {}).get("direction", "UNDECIDED")
        mid_ml_dir = ml_preds.get("Nifty Midcap 50", {}).get("direction", "UNDECIDED")
        bnk_ml_dir = ml_preds.get("Bank Nifty", {}).get("direction", "UNDECIDED")
        snx_ml_dir = ml_preds.get("SENSEX", {}).get("direction", "UNDECIDED")

        n50_disagree = (
            n50_raw_sig in ["CALL", "PUT"]
            and n50_ml_dir in ["CALL", "PUT"]
            and n50_raw_sig != n50_ml_dir
        )
        mid_disagree = (
            mid_raw_sig in ["CALL", "PUT"]
            and mid_ml_dir in ["CALL", "PUT"]
            and mid_raw_sig != mid_ml_dir
        )
        bnk_disagree = (
            bnk_raw_sig in ["CALL", "PUT"]
            and bnk_ml_dir in ["CALL", "PUT"]
            and bnk_raw_sig != bnk_ml_dir
        )
        snx_disagree = (
            snx_raw_sig in ["CALL", "PUT"]
            and snx_ml_dir in ["CALL", "PUT"]
            and snx_raw_sig != snx_ml_dir
        )

        n50_no_trade = (
            n50_low_no_trade
            or n50_disagree
            or (n50_sig == "CALL (UP)" and n50_pos is not None and n50_pos < 0.75)
            or (n50_sig == "PUT (DOWN)" and n50_pos is not None and n50_pos > 0.15)
        )
        mid_no_trade = (
            mid_low_no_trade
            or (mid_sig == "CALL (UP)" and mid_pos is not None and mid_pos < 0.85)
        )
        bnk_no_trade = (
            bnk_low_no_trade
            or (banknifty_sig == "PUT (DOWN)" and bnk_pos is not None and bnk_pos > 0.15)
        )
        snx_no_trade = snx_low_no_trade

        res_dict = {
            "source": "live",
            "current_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "predicted_date": predicted_date,
            "prev_session": t_minus_1_dt,
            "india_market_closed": india_market_closed,
            "us_market_closed": us_market_closed,
            "hk_market_closed": hk_market_closed,
            "factors": {
                "NASDAQ Overnight": {
                    "change": round(nas_shift, 4),
                    "value": round(nc[-1][1], 2) if len(nc) >= 2 else None,
                    "date": nc[-1][0] if len(nc) >= 1 else None,
                },
                "Brent Crude Oil": {
                    "change": round(oil_shift, 4),
                    "value": round(oc[-1][1], 2) if len(oc) >= 2 else None,
                },
                "Hang Seng Overnight": {
                    "change": round(hsi_shift, 4),
                    "open": round(h_op, 2) if h_op else None,
                },
                "US Bond Yields": {
                    "change": round(yld_shift, 4),
                    "value": round(yc[-1][1], 2) if len(yc) >= 2 else None,
                },
                "Iran War Sentiment": {"change": round(sent_shift, 4)},
                "Prev Close Change": {"change": round(prev_close_change, 4)},
                "FII Net Daily Change": {"change": round(fii_shift, 4), "value": round(f_t1, 2)},
                "Regime Change": {"change": round(regime_change_shift, 4)},
            },
            "nse50": {
                "call_pred": round(n50_call, 4),
                "put_pred": round(n50_put, 4),
                "signal": n50_sig,
                "ml_direction": n50_ml_dir,
                "model_agreement": not n50_disagree,
                "confidence": "NO TRADE" if n50_no_trade else n50_conf_raw,
                "margin": round(n50_margin, 4),
                "breakdown": n50_details,
                "warning": (
                    f"Trade suppressed due to DUAL-MODEL DISAGREEMENT (Math={n50_raw_sig} vs ML={n50_ml_dir})."
                    if n50_disagree
                    else (
                        "CALL signal generated but index opened below breakout threshold (Pos < 0.75), exposing trade to resistance rejection risk."
                        if (n50_sig == "CALL (UP)" and n50_pos is not None and n50_pos < 0.75)
                        else (
                            "PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
                            if (n50_sig == "PUT (DOWN)" and n50_pos is not None and n50_pos > 0.15)
                            else (
                                "Trade suppressed due to LOW empirical confidence level."
                                if n50_low_no_trade
                                else None
                            )
                        )
                    )
                ),
            },
            "midcap": {
                "call_pred": round(mid_call, 4),
                "put_pred": round(mid_put, 4),
                "signal": mid_sig,
                "ml_direction": mid_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if mid_no_trade else mid_conf_raw,
                "margin": round(mid_margin, 4),
                "breakdown": mid_details,
                "warning": (
                    "CALL predicted but index opened below breakout threshold (Pos < 0.85), exposing trade to resistance rejection risk."
                    if (mid_sig == "CALL (UP)" and mid_pos is not None and mid_pos < 0.85)
                    else (
                        "VIX >= 16 there could be a bullish reversal."
                        if (
                            vix_t1 is not None
                            and vix_is_fresh
                            and vix_t1 >= 16.0
                            and "PUT" in mid_sig
                            and not mid_no_trade
                        )
                        else (
                            "VIX < 16, there could be bearish reversal."
                            if (
                                vix_t1 is not None
                                and vix_is_fresh
                                and vix_t1 < 16.0
                                and "CALL" in mid_sig
                                and not mid_no_trade
                            )
                            else (
                                "Trade suppressed due to LOW empirical confidence level."
                                if mid_low_no_trade
                                else None
                            )
                        )
                    )
                ),
            },
            "banknifty": {
                "call_pred": round(banknifty_call, 4),
                "put_pred": round(banknifty_put, 4),
                "signal": banknifty_sig,
                "ml_direction": bnk_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if bnk_no_trade else bnk_conf_raw,
                "margin": round(banknifty_margin, 4),
                "breakdown": banknifty_details,
                "warning": (
                    "PUT signal generated but index opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
                    if (
                        banknifty_sig == "PUT (DOWN)" and bnk_pos is not None and bnk_pos > 0.15
                    )
                    else (
                        "Trade suppressed due to LOW empirical confidence level."
                        if bnk_low_no_trade
                        else None
                    )
                ),
            },
            "sensex": {
                "call_pred": round(sensex_call, 4),
                "put_pred": round(sensex_put, 4),
                "signal": sensex_sig,
                "ml_direction": snx_ml_dir,
                "model_agreement": True,
                "confidence": "NO TRADE" if snx_no_trade else snx_conf_raw,
                "margin": round(sensex_margin, 4),
                "breakdown": sensex_details,
                "warning": (
                    "PUT signal generated but SENSEX opened above support zone (Pos > 0.15), exposing trade to support bounce risk."
                    if (
                        sensex_sig == "PUT (DOWN)"
                        and bsesn_pos is not None
                        and bsesn_pos > 0.15
                    )
                    else (
                        "Trade suppressed due to LOW empirical confidence level."
                        if snx_low_no_trade
                        else None
                    )
                ),
            },
        }

        # ── PERSIST TO DB & CSV ──
        try:
            with get_db_context() as db:
                stmt = select(OptionsPrediction).where(
                    OptionsPrediction.predicted_date
                    == datetime.strptime(predicted_date, "%Y-%m-%d").date()
                )
                existing = db.execute(stmt).scalar_one_or_none()
                factors_to_save = res_dict["factors"].copy()
                factors_to_save["india_market_closed"] = india_market_closed
                factors_to_save["us_market_closed"] = us_market_closed
                factors_to_save["hk_market_closed"] = hk_market_closed

                if existing:
                    existing.current_ist = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
                    existing.factors_json = json.dumps(factors_to_save)
                    existing.nse50_json = json.dumps(res_dict["nse50"])
                    existing.midcap_json = json.dumps(res_dict["midcap"])
                    existing.banknifty_json = json.dumps(res_dict["banknifty"])
                    existing.sensex_json = json.dumps(res_dict["sensex"])
                else:
                    new_pred = OptionsPrediction(
                        predicted_date=datetime.strptime(predicted_date, "%Y-%m-%d").date(),
                        current_ist=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                        factors_json=json.dumps(factors_to_save),
                        nse50_json=json.dumps(res_dict["nse50"]),
                        midcap_json=json.dumps(res_dict["midcap"]),
                        banknifty_json=json.dumps(res_dict["banknifty"]),
                        sensex_json=json.dumps(res_dict["sensex"]),
                    )
                    db.add(new_pred)

                try:
                    accuracy_mappings = [
                        {
                            "name": "Nifty 50",
                            "res": res_dict["nse50"],
                            "open": today_open if "today_open" in locals() else None,
                            "prev_close": t_minus_1_cl if "t_minus_1_cl" in locals() else 0.0,
                            "pos": n50_pos if "n50_pos" in locals() else None,
                            "prev_close_shift": (
                                prev_close_change if "prev_close_change" in locals() else 0.0
                            ),
                        },
                        {
                            "name": "Bank Nifty",
                            "res": res_dict["banknifty"],
                            "open": bnk_open if "bnk_open" in locals() else None,
                            "prev_close": bnk_prev_cl if "bnk_prev_cl" in locals() else 0.0,
                            "pos": bnk_pos if "bnk_pos" in locals() else None,
                            "prev_close_shift": (
                                bnk_prev_change if "bnk_prev_change" in locals() else 0.0
                            ),
                        },
                        {
                            "name": "Nifty Midcap 50",
                            "res": res_dict["midcap"],
                            "open": mid_open if "mid_open" in locals() else None,
                            "prev_close": (
                                midcap_closes[-1][1]
                                if (
                                    "midcap_closes" in locals()
                                    and midcap_closes
                                    and len(midcap_closes) >= 1
                                )
                                else 0.0
                            ),
                            "pos": mid_pos if "mid_pos" in locals() else None,
                            "prev_close_shift": (
                                mid_prev_change if "mid_prev_change" in locals() else 0.0
                            ),
                        },
                        {
                            "name": "SENSEX",
                            "res": res_dict["sensex"],
                            "open": bsesn_open if "bsesn_open" in locals() else None,
                            "prev_close": (
                                bsesn_hist_flat.loc[pd.to_datetime(t_minus_1_dt)]["Close"]
                                if (
                                    "bsesn_hist_flat" in locals()
                                    and bsesn_hist_flat is not None
                                    and pd.to_datetime(t_minus_1_dt) in bsesn_hist_flat.index
                                )
                                else 0.0
                            ),
                            "pos": bsesn_pos if "bsesn_pos" in locals() else None,
                            "prev_close_shift": (
                                prev_close_change if "prev_close_change" in locals() else 0.0
                            ),
                        },
                    ]

                    target_date_obj = datetime.strptime(predicted_date, "%Y-%m-%d").date()

                    for item in accuracy_mappings:
                        idx_name = item["name"]
                        res_data = item["res"]
                        if not res_data:
                            continue

                        stmt_acc = select(OptionsPredictionAccuracy).where(
                            OptionsPredictionAccuracy.trade_date == target_date_obj,
                            OptionsPredictionAccuracy.index_name == idx_name,
                        )
                        existing_acc = db.execute(stmt_acc).scalar_one_or_none()

                        margin_val = abs(
                            float(res_data.get("call_pred", 0.0))
                            - float(res_data.get("put_pred", 0.0))
                        )

                        if existing_acc:
                            existing_acc.call_score = round(
                                float(res_data.get("call_pred", 0.0)), 4
                            )
                            existing_acc.put_score = round(float(res_data.get("put_pred", 0.0)), 4)
                            existing_acc.margin = round(float(margin_val), 4)
                            existing_acc.predicted_signal = str(res_data.get("signal", "UNDECIDED"))
                            existing_acc.confidence = str(res_data.get("confidence", "LOW"))
                            existing_acc.no_trade_triggered = bool(
                                res_data.get("confidence") == "NO TRADE"
                            )
                            existing_acc.warning_msg = (
                                str(res_data.get("warning")) if res_data.get("warning") else None
                            )
                            if item["open"] is not None:
                                existing_acc.open_price = round(float(item["open"]), 2)
                            existing_acc.prev_close = round(float(item["prev_close"]), 2)
                            if item["pos"] is not None:
                                existing_acc.pos = round(float(item["pos"]), 4)
                            existing_acc.nasdaq_shift = round(float(nas_shift), 4)
                            existing_acc.us_bond_shift = round(float(yld_shift), 4)
                            existing_acc.crude_oil_shift = round(float(oil_shift), 4)
                            existing_acc.hang_seng_shift = round(float(hsi_shift), 4)
                            existing_acc.iran_sentiment_shift = round(float(sent_shift), 4)
                            existing_acc.prev_close_shift = round(
                                float(item["prev_close_shift"]), 4
                            )
                            existing_acc.fii_net_shift = round(float(fii_shift), 4)
                            existing_acc.india_vix_val = (
                                round(float(vix_t1), 4) if vix_t1 is not None else None
                            )
                            existing_acc.vix_is_fresh = bool(vix_is_fresh)
                        else:
                            new_row = OptionsPredictionAccuracy(
                                trade_date=target_date_obj,
                                index_name=idx_name,
                                call_score=round(float(res_data.get("call_pred", 0.0)), 4),
                                put_score=round(float(res_data.get("put_pred", 0.0)), 4),
                                margin=round(float(margin_val), 4),
                                predicted_signal=str(res_data.get("signal", "UNDECIDED")),
                                confidence=str(res_data.get("confidence", "LOW")),
                                no_trade_triggered=bool(res_data.get("confidence") == "NO TRADE"),
                                warning_msg=(
                                    str(res_data.get("warning"))
                                    if res_data.get("warning")
                                    else None
                                ),
                                open_price=(
                                    round(float(item["open"]), 2)
                                    if item["open"] is not None
                                    else None
                                ),
                                prev_close=round(float(item["prev_close"]), 2),
                                pos=(
                                    round(float(item["pos"]), 4)
                                    if item["pos"] is not None
                                    else None
                                ),
                                nasdaq_shift=round(float(nas_shift), 4),
                                us_bond_shift=round(float(yld_shift), 4),
                                crude_oil_shift=round(float(oil_shift), 4),
                                hang_seng_shift=round(float(hsi_shift), 4),
                                iran_sentiment_shift=round(float(sent_shift), 4),
                                prev_close_shift=round(float(item["prev_close_shift"]), 4),
                                fii_net_shift=round(float(fii_shift), 4),
                                india_vix_val=(
                                    round(float(vix_t1), 4) if vix_t1 is not None else None
                                ),
                                vix_is_fresh=bool(vix_is_fresh),
                            )
                            db.add(new_row)
                except Exception as ex:
                    print(
                        f"Error saving options prediction accuracy in function registry: {ex}"
                    )
        except Exception as db_err:
            print(f"Error in DB saving: {db_err}")

        # ── PERSIST TO LOCAL CSV CACHE ──
        try:
            row_data = {
                "Date": predicted_date,
                "NASDAQ_Close": round(nc[-1][1], 2) if len(nc) >= 2 else 0.0,
                "NASDAQ_PrevClose": round(nc[-2][1], 2) if len(nc) >= 2 else 0.0,
                "NASDAQ_Change": round(nas_shift, 4),
                "CrudeOil_Close": round(oc[-1][1], 2) if len(oc) >= 2 else 0.0,
                "CrudeOil_PrevClose": round(oc[-2][1], 2) if len(oc) >= 2 else 0.0,
                "CrudeOil_Change": round(oil_shift, 4),
                "HangSeng_Open": round(h_op, 2) if h_op else 0.0,
                "HangSeng_PrevClose": round(h_prev_cl, 2) if h_prev_cl else 0.0,
                "HangSeng_Change": round(hsi_shift, 4),
                "USBondYield_Close": round(yc[-1][1], 3) if len(yc) >= 2 else 0.0,
                "USBondYield_PrevClose": round(yc[-2][1], 3) if len(yc) >= 2 else 0.0,
                "USBondYield_Change": round(yld_shift, 4),
                "IranSentiment_Today": round(s_t, 2),
                "IranSentiment_Prev": round(s_t1, 2),
                "IranSentiment_Change": round(sent_shift, 4),
                "NSE50_PrevClose": round(t_minus_1_cl, 2),
                "NSE50_Prev2Close": round(t_minus_2_cl, 2),
                "NSE50_PrevCloseChange": round(prev_close_change, 4),
                "Midcap_PrevClose": (
                    round(midcap_closes[-1][1], 2)
                    if (
                        "midcap_closes" in locals()
                        and midcap_closes
                        and len(midcap_closes) >= 1
                    )
                    else 0.0
                ),
                "Midcap_Prev2Close": (
                    round(midcap_closes[-2][1], 2)
                    if (
                        "midcap_closes" in locals()
                        and midcap_closes
                        and len(midcap_closes) >= 2
                    )
                    else 0.0
                ),
                "Midcap_PrevCloseChange": round(mid_prev_change, 4),
                "RegimeChange_Change": round(regime_change_shift, 4),
                "NSE50_CallPred": round(n50_call, 4),
                "NSE50_PutPred": round(n50_put, 4),
                "NSE50_Signal": n50_sig,
                "Midcap_CallPred": round(mid_call, 4),
                "Midcap_PutPred": round(mid_put, 4),
                "Midcap_Signal": mid_sig,
                "Banknifty_PrevClose": round(bnk_prev_cl, 2),
                "Banknifty_Prev2Close": round(bnk_prev2_cl, 2),
                "Banknifty_PrevCloseChange": round(bnk_prev_change, 4),
                "Banknifty_CallPred": round(banknifty_call, 4),
                "Banknifty_PutPred": round(banknifty_put, 4),
                "Banknifty_Signal": banknifty_sig,
                "FII_Net_Flow": round(f_t1, 2),
                "FII_Net_Change": round(fii_shift, 2),
                "India_Market_Closed": india_market_closed,
                "US_Market_Closed": us_market_closed,
                "HK_Market_Closed": hk_market_closed,
            }
            if os.path.exists(csv_path):
                df_csv = pd.read_csv(csv_path)
                df_csv = df_csv[df_csv["Date"] != predicted_date]
                df_csv = pd.concat([df_csv, pd.DataFrame([row_data])], ignore_index=True)
            else:
                df_csv = pd.DataFrame([row_data])
            df_csv.to_csv(csv_path, index=False)
        except Exception:
            pass

        # ── SHADOW MODE: ML CHALLENGER (PHASE 7) ──
        try:
            from services.same_day_options_predictor.inference import predict_same_day

            ml_predictions = predict_same_day(as_of_date=predicted_date, use_cache=True)
            res_dict["ml_challenger"] = ml_predictions
        except Exception as ml_err:
            print(f"[Shadow Mode] ML challenger inference warning: {ml_err}")

        return res_dict
    except Exception as e:
        return {"error": f"Options prediction failed: {e!s}"}
