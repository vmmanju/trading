
path = "services/portfolio.py"
with open(path, "r", encoding="utf-8") as f:
    c = f.read()

c = c.replace(
    """        if sector:
            df = df[df["sector"].str.contains(sector, case=False, na=False)]
        return df.sort_values("rank").reset_index(drop=True)""",
    """        if sector:
            df = df[df["sector"].str.contains(sector, case=False, na=False)]
        if market:
            if market.upper() == "NSE":
                df = df[df["symbol"].str.endswith(".NS")]
            elif market.upper() == "NASDAQ":
                df = df[~df["symbol"].str.endswith(".NS")]
        return df.sort_values("rank").reset_index(drop=True)""",
)

c = c.replace(
    """        if sector:
            # Case-insensitive partial match for sector
            stmt = stmt.where(Stock.sector.ilike(f"%{sector}%"))

        if selected_symbols:
            # Map symbols -> ids and filter""",
    """        if sector:
            # Case-insensitive partial match for sector
            stmt = stmt.where(Stock.sector.ilike(f"%{sector}%"))

        if market:
            if market.upper() == "NSE":
                stmt = stmt.where(Stock.symbol.like("%.NS"))
            elif market.upper() == "NASDAQ":
                stmt = stmt.where(~Stock.symbol.like("%.NS"))

        if selected_symbols:
            # Map symbols -> ids and filter""",
)

with open(path, "w", encoding="utf-8") as f:
    f.write(c)
