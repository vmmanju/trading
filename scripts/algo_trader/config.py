import os
import sys
from pathlib import Path

# Project root resolution
_project_root = Path(__file__).resolve().parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


class DualLogger:
    def __init__(self, log_path="logs/algo_trader_execution.log"):
        self.terminal = sys.stdout
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        self.log = open(log_path, "a", encoding="utf-8")

    def write(self, message):
        self.terminal.write(message)
        self.log.write(message)
        self.log.flush()

    def flush(self):
        self.terminal.flush()
        self.log.flush()


# File paths
STATE_FILE = "data/algo_trader_state.json"
POSITIONS_FILE = "data/algo_trader_positions.json"

# Model Parameters (aligned with baseline.py including GIFT Nifty)
NSE50_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0201, 0.0171), "call_w": 0.2000, "put_w": 0.1000},
    "US Bond Yields": {"range": (-0.0251, 0.0226), "call_w": 0.0000, "put_w": 0.1000},
    "Crude Oil Price": {"range": (-0.1024, 0.1156), "call_w": 0.1000, "put_w": 0.0500},
    "Hang Seng Overnight": {"range": (-0.0197, 0.0132), "call_w": 0.3000, "put_w": 0.1000},
    "GIFT Nifty Overnight": {"range": (-0.0214, 0.0308), "call_w": 0.2500, "put_w": 0.2000},
    "Iran War Sentiment": {"range": (-1.0000, 2.0000), "call_w": 0.0000, "put_w": 0.2000},
    "FII Net Daily Change": {"range": (-2743.76, 6478.17), "call_w": 0.0500, "put_w": 0.2000},
    "Regime Change": {"range": (-0.0233, 0.0221), "call_w": 0.1000, "put_w": 0.0500},
}

BANKNIFTY_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0151, 0.0171), "call_w": 0.1500, "put_w": 0.2500},
    "US Bond Yields": {"range": (-0.0215, 0.0226), "call_w": 0.0000, "put_w": 0.1000},
    "Crude Oil Price": {"range": (-0.1024, 0.1156), "call_w": 0.1000, "put_w": 0.0400},
    "Hang Seng Overnight": {"range": (-0.0197, 0.0087), "call_w": 0.3500, "put_w": 0.1000},
    "GIFT Nifty Overnight": {"range": (-0.0214, 0.0308), "call_w": 0.2500, "put_w": 0.2000},
    "FII Net Daily Change": {"range": (-2213.32, 6478.17), "call_w": 0.0500, "put_w": 0.2600},
    "Regime Change": {"range": (-0.0233, 0.0221), "call_w": 0.1000, "put_w": 0.0500},
}

MIDCAP_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0201, 0.0218), "call_w": 0.1500, "put_w": 0.1000},
    "US Bond Yields": {"range": (-0.0251, 0.0226), "call_w": 0.0000, "put_w": 0.1000},
    "Crude Oil Price": {"range": (-0.0784, 0.1156), "call_w": 0.1500, "put_w": 0.1500},
    "Hang Seng Overnight": {"range": (-0.0100, 0.0146), "call_w": 0.3000, "put_w": 0.4000},
    "GIFT Nifty Overnight": {"range": (-0.0214, 0.0308), "call_w": 0.2000, "put_w": 0.2000},
    "Prev Close Change": {"range": (-0.0326, 0.0172), "call_w": 0.1000, "put_w": 0.0000},
    "Regime Change": {"range": (-0.0233, 0.0221), "call_w": 0.1000, "put_w": 0.0500},
}

SENSEX_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0159, 0.0280), "call_w": 0.1000, "put_w": 0.2500},
    "US Bond Yields": {"range": (-0.0132, 0.0166), "call_w": 0.0000, "put_w": 0.3500},
    "Crude Oil Price": {"range": (-0.0722, 0.1532), "call_w": 0.1000, "put_w": 0.0500},
    "Hang Seng Overnight": {"range": (-0.0197, 0.0132), "call_w": 0.5500, "put_w": 0.1500},
    "GIFT Nifty Overnight": {"range": (-0.0214, 0.0308), "call_w": 0.2500, "put_w": 0.2000},
    "Prev Close Change": {"range": (-0.0326, 0.0395), "call_w": 0.0000, "put_w": 0.0000},
    "FII Net Daily Change": {"range": (-6795.7600, 10883.4800), "call_w": 0.0000, "put_w": 0.0000},
    "Iran War Sentiment": {"range": (0.0000, 0.0000), "call_w": 0.0000, "put_w": 0.0000},
}

FINNIFTY_PARAMS = {
    "NASDAQ Overnight": {"range": (-0.0196, 0.0197), "call_w": 0.0, "put_w": 0.0},
    "US Bond Yields": {"range": (-0.0247, 0.0227), "call_w": 0.0, "put_w": 0.0917},
    "Crude Oil Price": {"range": (-0.0319, 0.0394), "call_w": 0.0, "put_w": 0.0},
    "Hang Seng Overnight": {"range": (-0.0119, 0.0138), "call_w": 0.0, "put_w": 0.0},
    "GIFT Nifty Overnight": {"range": (-0.0087, 0.0094), "call_w": 0.6349, "put_w": 0.5456},
    "FII Net Daily Change": {"range": (-5596.75, 6258.98), "call_w": 0.3651, "put_w": 0.3627},
}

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
