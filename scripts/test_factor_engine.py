import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from services.factor_engine import run_factor_engine


def main():
    print("Testing factor engine on 5 stocks...")
    run_factor_engine(
        selected_symbols=["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS"]
    )


if __name__ == "__main__":
    main()
