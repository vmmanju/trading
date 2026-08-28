import yfinance as yf


def probe_financials(symbol):
    print(f"\n--- {symbol} ---")
    t = yf.Ticker(symbol)

    print("\n[Quarterly Financials Index]")
    print(t.quarterly_financials.index.tolist())

    print("\n[Quarterly Balance Sheet Index]")
    print(t.quarterly_balance_sheet.index.tolist())

    print("\n[Quarterly Cashflow Index]")
    print(t.quarterly_cashflow.index.tolist())


probe_financials("SBIN.NS")
probe_financials("RELIANCE.NS")
