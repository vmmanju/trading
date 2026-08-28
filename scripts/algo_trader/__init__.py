import json
import os
import sys
import time
from datetime import datetime, timedelta

import requests

from .broker_api import (
    _sec_master_df,
    cancel_broker_orders_for_index,
    cancel_hdfc_order,
    check_broker_position_status,
    find_hdfc_contract,
    get_hdfc_filled_price,
    get_hdfc_option_premium_ltp,
    get_hdfc_order_status,
    get_latest_price,
    load_security_master,
    place_hdfc_order,
    sync_positions_with_broker,
)
from .config import (
    BANKNIFTY_PARAMS,
    MIDCAP_PARAMS,
    NSE50_PARAMS,
    NSE_HOLIDAYS_2026,
    POSITIONS_FILE,
    SENSEX_PARAMS,
    STATE_FILE,
    DualLogger,
    _project_root,
)
from .math_utils import black_scholes, compute_score, get_weekly_expiry
from .orchestrator import (
    _get_fii_dii_data,
    _iran_sentiment,
    execute_entry,
    execute_eod_safety_sweep,
    execute_exit,
    main,
    recalculate_predictions,
    run_dry_test,
)
from .state_store import (
    load_state,
    log_actionable_trade_plan,
    log_closed_positions,
    save_state,
)

# Alias sys.modules so both 'algo_trader' and 'scripts.algo_trader' point to this identical module
this_mod = sys.modules[__name__]
sys.modules["algo_trader"] = this_mod
sys.modules["scripts.algo_trader"] = this_mod

__all__ = [
    "DualLogger",
    "STATE_FILE",
    "POSITIONS_FILE",
    "NSE50_PARAMS",
    "BANKNIFTY_PARAMS",
    "MIDCAP_PARAMS",
    "SENSEX_PARAMS",
    "NSE_HOLIDAYS_2026",
    "black_scholes",
    "get_weekly_expiry",
    "compute_score",
    "load_state",
    "save_state",
    "log_closed_positions",
    "log_actionable_trade_plan",
    "get_latest_price",
    "load_security_master",
    "find_hdfc_contract",
    "get_hdfc_option_premium_ltp",
    "place_hdfc_order",
    "get_hdfc_filled_price",
    "get_hdfc_order_status",
    "check_broker_position_status",
    "sync_positions_with_broker",
    "cancel_hdfc_order",
    "cancel_broker_orders_for_index",
    "_iran_sentiment",
    "_get_fii_dii_data",
    "recalculate_predictions",
    "execute_entry",
    "execute_exit",
    "execute_eod_safety_sweep",
    "run_dry_test",
    "main",
    "_sec_master_df",
    "_project_root",
    "requests",
    "datetime",
    "timedelta",
    "os",
    "sys",
    "time",
    "json",
]
