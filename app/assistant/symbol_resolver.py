"""
DB-backed stock symbol resolver for the Portfolio Analyzer Assistant.

Resolves natural-language company names (e.g. "Power India", "Bajaj Finance")
to the correct NSE ticker symbols (e.g. "POWERINDIA.NS", "BAJFINANCE.NS")
using fuzzy matching against the Stock table.

Architecture (resolution cascade):
  1. Exact match: symbol column directly (e.g. "POWERINDIA.NS")
  2. Static alias: curated map of common company names
  3. Compound-word match: collapse spaces/hyphens and match symbol
     (e.g. "Power India" → "POWERINDIA" → POWERINDIA.NS)
  4. DB symbol/name lookup (exact match)
  5. DB prefix search (e.g. "POWER" matches "POWERINDIA.NS")
  6. DB fuzzy substring search on name column
  7. Web search fallback: search the web for the NSE ticker
  8. LLM deduction: ask Ollama to identify the ticker from context
"""

import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)


# ── Well-known company aliases ────────────────────────────────────────────────
# Maps common natural-language names to their NSE ticker.
# This is a static fallback when DB lookup is unavailable.

COMPANY_ALIASES: dict[str, str] = {
    # Multi-word company names that regex can't handle
    "power india": "POWERINDIA.NS",
    "powerindia": "POWERINDIA.NS",
    "abb power": "POWERINDIA.NS",
    "hitachi energy": "POWERINDIA.NS",  # former name
    "hitachi india": "POWERINDIA.NS",
    "hitachi energy india": "POWERINDIA.NS",
    "bajaj finance": "BAJFINANCE.NS",
    "bajaj finserv": "BAJFINSV.NS",
    "bajaj auto": "BAJAJ-AUTO.NS",
    "larsen and toubro": "LT.NS",
    "larsen & toubro": "LT.NS",
    "l&t": "LT.NS",
    "l and t": "LT.NS",
    "tata motors": "TATAMOTORS.NS",
    "tata steel": "TATASTEEL.NS",
    "tata power": "TATAPOWER.NS",
    "tata consumer": "TATACONSUM.NS",
    "tata chemicals": "TATACHEM.NS",
    "tata communications": "TATACOMM.NS",
    "tata elxsi": "TATAELXSI.NS",
    "mahindra and mahindra": "M&M.NS",
    "mahindra & mahindra": "M&M.NS",
    "m and m": "M&M.NS",
    "m&m": "M&M.NS",
    "hdfc bank": "HDFCBANK.NS",
    "hdfc life": "HDFCLIFE.NS",
    "hdfc amc": "HDFCAMC.NS",
    "icici bank": "ICICIBANK.NS",
    "icici prudential": "ICICIPRULI.NS",
    "icici lombard": "ICICIGI.NS",
    "kotak mahindra": "KOTAKBANK.NS",
    "kotak bank": "KOTAKBANK.NS",
    "axis bank": "AXISBANK.NS",
    "state bank": "SBIN.NS",
    "sbi": "SBIN.NS",
    "state bank of india": "SBIN.NS",
    "reliance industries": "RELIANCE.NS",
    "reliance": "RELIANCE.NS",
    "infosys": "INFY.NS",
    "wipro": "WIPRO.NS",
    "hcl tech": "HCLTECH.NS",
    "hcl technologies": "HCLTECH.NS",
    "tech mahindra": "TECHM.NS",
    "sun pharma": "SUNPHARMA.NS",
    "dr reddy": "DRREDDY.NS",
    "dr reddys": "DRREDDY.NS",
    "dr. reddy": "DRREDDY.NS",
    "ultratech cement": "ULTRACEMCO.NS",
    "ultratech": "ULTRACEMCO.NS",
    "asian paints": "ASIANPAINT.NS",
    "maruti suzuki": "MARUTI.NS",
    "maruti": "MARUTI.NS",
    "bharti airtel": "BHARTIARTL.NS",
    "airtel": "BHARTIARTL.NS",
    "hero motocorp": "HEROMOTOCO.NS",
    "hero moto": "HEROMOTOCO.NS",
    "nestle india": "NESTLEIND.NS",
    "nestle": "NESTLEIND.NS",
    "hindustan unilever": "HINDUNILVR.NS",
    "hul": "HINDUNILVR.NS",
    "itc": "ITC.NS",
    "adani ports": "ADANIPORTS.NS",
    "adani enterprises": "ADANIENT.NS",
    "adani green": "ADANIGREEN.NS",
    "adani power": "ADANIPOWER.NS",
    "titan company": "TITAN.NS",
    "titan": "TITAN.NS",
    "divis lab": "DIVISLAB.NS",
    "divis laboratories": "DIVISLAB.NS",
    "grasim": "GRASIM.NS",
    "grasim industries": "GRASIM.NS",
    "bajaj holdings": "BAJAJHLDNG.NS",
    "eicher motors": "EICHERMOT.NS",
    "eicher": "EICHERMOT.NS",
    "indusind bank": "INDUSINDBK.NS",
    "indusind": "INDUSINDBK.NS",
    "cipla": "CIPLA.NS",
    "shriram finance": "SHRIRAMFIN.NS",
    "power grid": "POWERGRID.NS",
    "ntpc": "NTPC.NS",
    "coal india": "COALINDIA.NS",
    "britannia": "BRITANNIA.NS",
    "britannia industries": "BRITANNIA.NS",
    "apollo hospitals": "APOLLOHOSP.NS",
    "apollo": "APOLLOHOSP.NS",
    "sbi life": "SBILIFE.NS",
    "sbi cards": "SBICARD.NS",
    "trent": "TRENT.NS",
    "jsw steel": "JSWSTEEL.NS",
    "jsw energy": "JSWENERGY.NS",
    "havells": "HAVELLS.NS",
    "havells india": "HAVELLS.NS",
    "delhivery": "DELHIVERY.NS",
    "zomato": "ZOMATO.NS",
    "paytm": "PAYTM.NS",
    "one 97": "PAYTM.NS",
    "nykaa": "NYKAA.NS",
    "policybazaar": "POLICYBZR.NS",
    "pidilite": "PIDILITIND.NS",
    "pidilite industries": "PIDILITIND.NS",
    "siemens": "SIEMENS.NS",
    "siemens india": "SIEMENS.NS",
    "abb india": "ABB.NS",
    "abb": "ABB.NS",
}


def _load_db_symbols() -> dict[str, str]:
    """
    Load all (symbol, name) pairs from the Stock table.
    Returns a dict: { lowercase_name_or_symbol -> SYMBOL.NS }
    Cached at module level for the process lifetime.
    """
    try:
        from sqlalchemy import select

        from app.database import get_db_context
        from app.models import Stock

        lookup: dict[str, str] = {}
        with get_db_context() as db:
            rows = db.execute(select(Stock.symbol, Stock.name)).all()
            for symbol, name in rows:
                sym = symbol.upper()

                # Index by symbol (without .NS suffix) lowercase
                base = sym.replace(".NS", "").lower()
                lookup[base] = sym

                # Index by full symbol lowercase
                lookup[sym.lower()] = sym

                # Index by company name lowercase (if available)
                if name:
                    lookup[name.strip().lower()] = sym

        logger.info(f"[SymbolResolver] Loaded {len(rows)} stocks from DB")
        return lookup
    except Exception as e:
        logger.warning(f"[SymbolResolver] DB load failed: {e} — using static aliases only")
        return {}


# Module-level cache — populated lazily on first call
_db_cache: dict[str, str] | None = None


def _get_db_lookup() -> dict[str, str]:
    """Return the cached DB lookup dict, loading it once if needed."""
    global _db_cache
    if _db_cache is None:
        _db_cache = _load_db_symbols()
    return _db_cache


def invalidate_cache():
    """Force a refresh of the DB symbol cache (e.g. after new stocks are added)."""
    global _db_cache
    _db_cache = None


# ── Web-search resolved cache (persists across calls within the process) ──────
_web_resolved_cache: dict[str, str] = {}


def _search_web_for_ticker(company_name: str) -> str | None:
    """
    Search the web for the NSE ticker symbol of a company.

    Strategy:
      1. Fetch Google search results for "{company_name} NSE stock ticker"
      2. Parse .NS symbols from the response HTML
      3. Validate the best candidate against the DB if possible

    Returns: "SYMBOL.NS" or None.
    """
    # Check the process-level cache first
    cache_key = company_name.strip().lower()
    if cache_key in _web_resolved_cache:
        logger.info(f"[WebSearch] Cache hit: '{company_name}' → {_web_resolved_cache[cache_key]}")
        return _web_resolved_cache[cache_key]

    search_query = f"{company_name} NSE stock ticker symbol"
    encoded_q = urllib.parse.quote_plus(search_query)

    # Try multiple search URLs for robustness
    search_urls = [
        f"https://www.google.com/search?q={encoded_q}",
        f"https://search.yahoo.com/search?p={encoded_q}",
    ]

    all_ns_symbols: list[str] = []

    for url in search_urls:
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                html = resp.read().decode("utf-8", errors="replace")

            # Extract all .NS symbols from the page
            ns_matches = re.findall(r"\b([A-Z][A-Z0-9&-]{1,20})\.NS\b", html)
            for m in ns_matches:
                sym = f"{m}.NS"
                if sym not in all_ns_symbols:
                    all_ns_symbols.append(sym)

            # Also look for Yahoo Finance URL patterns: /quote/SYMBOL.NS
            yahoo_matches = re.findall(r"/quote/([A-Z][A-Z0-9&-]{1,20}\.NS)", html)
            for m in yahoo_matches:
                sym = m.upper()
                if sym not in all_ns_symbols:
                    all_ns_symbols.append(sym)

            if all_ns_symbols:
                break  # Got results, no need to try next search engine

        except Exception as e:
            logger.debug(f"[WebSearch] Search failed for '{url}': {e}")
            continue

    if not all_ns_symbols:
        logger.info(f"[WebSearch] No .NS symbols found for '{company_name}'")
        return None

    logger.info(f"[WebSearch] Found candidates for '{company_name}': {all_ns_symbols}")

    # Validate against DB — prefer symbols that exist in our universe
    db_lookup = _get_db_lookup()
    for sym in all_ns_symbols:
        if sym.lower() in db_lookup:
            result = db_lookup[sym.lower()]
            _web_resolved_cache[cache_key] = result
            logger.info(f"[WebSearch] Resolved '{company_name}' → {result} (DB validated)")
            return result

    # If no DB match, return the first candidate (most relevant from search)
    result = all_ns_symbols[0]
    _web_resolved_cache[cache_key] = result
    logger.info(f"[WebSearch] Resolved '{company_name}' → {result} (web only, not in DB)")
    return result


def _llm_deduce_ticker(company_name: str) -> str | None:
    """
    Ask the local Ollama LLM to deduce the NSE ticker for a company name.

    This is a lightweight call that leverages the LLM's training data knowledge
    of Indian stock market company names and their tickers.

    Returns: "SYMBOL.NS" or None.
    """
    cache_key = f"llm:{company_name.strip().lower()}"
    if cache_key in _web_resolved_cache:
        return _web_resolved_cache[cache_key]

    try:
        from app.assistant.llm_engine import _call_ollama

        prompt = f"""What is the NSE (National Stock Exchange of India) ticker symbol for "{company_name}"?

Rules:
- Return ONLY a JSON object with one key: "symbol"
- The symbol must end with .NS
- If you are not sure, return {{"symbol": null}}
- Do NOT explain

Examples:
- "Hitachi India" → {{"symbol": "POWERINDIA.NS"}} (formerly ABB Power Products, now Hitachi Energy India, traded as POWERINDIA.NS)
- "Bajaj Finance" → {{"symbol": "BAJFINANCE.NS"}}
- "Tata Motors" → {{"symbol": "TATAMOTORS.NS"}}
- "Power India" → {{"symbol": "POWERINDIA.NS"}}

Company: "{company_name}"
Output:"""

        response = _call_ollama(prompt, json_format=True)
        if response:
            data = json.loads(response)
            sym = data.get("symbol")
            if sym and isinstance(sym, str) and sym.upper().endswith(".NS"):
                result = sym.upper()
                _web_resolved_cache[cache_key] = result
                logger.info(f"[LLM] Deduced ticker for '{company_name}' → {result}")
                return result
    except Exception as e:
        logger.debug(f"[LLM] Ticker deduction failed for '{company_name}': {e}")

    return None


def resolve_symbol(raw_input: str) -> str | None:
    """
    Resolve a natural-language stock reference to a valid NSE symbol.

    Resolution cascade:
      1. Exact .NS symbol (e.g. "POWERINDIA.NS")
      2. Static alias lookup (e.g. "Power India" → "POWERINDIA.NS")
      3. Compound-word match: collapse spaces/hyphens → check DB
      4. DB symbol/name lookup (exact)
      5. DB prefix search (e.g. "POWER" matches "POWERINDIA.NS")
      6. DB fuzzy substring search on name column
      7. Web search: Google/Yahoo for "{name} NSE stock ticker"
      8. LLM deduction: ask Ollama to identify the ticker

    Returns: "SYMBOL.NS" string, or None if unresolvable.
    """
    if not raw_input or not raw_input.strip():
        return None

    cleaned = raw_input.strip()

    # 1. Already a valid .NS symbol
    ns_match = re.match(r"^([A-Z0-9&-]+\.NS)$", cleaned, re.IGNORECASE)
    if ns_match:
        sym = ns_match.group(1).upper()
        # Validate against DB
        db_lookup = _get_db_lookup()
        if sym.lower() in db_lookup:
            return db_lookup[sym.lower()]
        # DB validation FAILED for this .NS symbol (e.g. LLM hallucinated "POWERI.NS")
        # Strip .NS and continue the resolution cascade with the base name
        base_name = sym.replace(".NS", "")
        logger.warning(f"[SymbolResolver] '{sym}' not found in DB — trying base name '{base_name}'")
        # Try alias lookup on the base name
        if base_name.lower() in COMPANY_ALIASES:
            return COMPANY_ALIASES[base_name.lower()]
        # Try compound/prefix match with the base name
        collapsed = base_name.lower()
        if collapsed in db_lookup:
            return db_lookup[collapsed]
        # Prefix search
        candidates = []
        for key, s in db_lookup.items():
            if key.startswith(collapsed) and len(collapsed) >= 3:
                candidates.append((key, s))
        if len(candidates) == 1:
            return candidates[0][1]
        elif candidates:
            candidates.sort(key=lambda x: len(x[0]))
            return candidates[0][1]
        # If still not found, DON'T return the invalid symbol — return None
        # so the caller can try other resolution methods
        return None

    # 2. Static alias lookup (case-insensitive)
    lower = cleaned.lower()
    if lower in COMPANY_ALIASES:
        return COMPANY_ALIASES[lower]

    # 3. Compound-word match: collapse spaces, hyphens, dots
    collapsed = re.sub(r"[\s\-\.]+", "", lower)
    db_lookup = _get_db_lookup()

    # Check collapsed against DB keys
    if collapsed in db_lookup:
        return db_lookup[collapsed]

    # Check collapsed + ".ns"
    if collapsed + ".ns" in db_lookup:
        return db_lookup[collapsed + ".ns"]

    # 4. Direct DB lookup (exact match on lowercase)
    if lower in db_lookup:
        return db_lookup[lower]

    # 5. Prefix search — find symbols that START with the input
    candidates = []
    for key, sym in db_lookup.items():
        if key.startswith(collapsed) and len(collapsed) >= 3:
            candidates.append((key, sym))
    if len(candidates) == 1:
        return candidates[0][1]
    elif candidates:
        # Pick the shortest key (closest match)
        candidates.sort(key=lambda x: len(x[0]))
        return candidates[0][1]

    # 6. Fuzzy substring search on DB names
    for key, sym in db_lookup.items():
        if len(key) > 3 and lower in key:
            return sym

    # 7. Last resort: uppercase and try with .NS if it exists in DB
    upper = cleaned.upper()
    if not upper.endswith(".NS"):
        ns_candidate = upper + ".NS"
        if ns_candidate.lower() in db_lookup:
            return db_lookup[ns_candidate.lower()]

    # ── Web + LLM fallback (only for inputs ≥ 3 chars, to avoid noise) ──
    if len(cleaned) >= 3:
        # 8. Web search fallback
        web_result = _search_web_for_ticker(cleaned)
        if web_result:
            # Also cache in static aliases for future calls in this process
            COMPANY_ALIASES[lower] = web_result
            return web_result

        # 9. LLM deduction fallback
        llm_result = _llm_deduce_ticker(cleaned)
        if llm_result:
            COMPANY_ALIASES[lower] = llm_result
            return llm_result

    # Final fallback: return uppercase as-is
    return upper


def resolve_symbols(raw_inputs: list[str]) -> list[str]:
    """Resolve a list of raw symbol/name inputs to valid NSE symbols."""
    resolved = []
    for raw in raw_inputs:
        sym = resolve_symbol(raw)
        if sym:
            resolved.append(sym)
        else:
            # Fallback: uppercase + .NS
            fallback = raw.strip().upper()
            resolved.append(fallback)
            logger.warning(
                f"[SymbolResolver] Could not resolve '{raw}' — using fallback '{fallback}'"
            )
    return resolved


def extract_and_resolve_symbols(query: str) -> list[str]:
    """
    Extract stock references from a natural-language query and resolve them.
    Handles multi-word company names, .NS symbols, and ALL-CAPS tickers.

    This is the replacement for _extract_stock_symbols() that uses DB lookup.
    """
    symbols: list[str] = []

    # 1. Explicit .NS symbols (e.g. "POWERINDIA.NS")
    for m in re.findall(r"\b([A-Z0-9&-]+\.NS)\b", query, re.IGNORECASE):
        resolved = resolve_symbol(m)
        if resolved and resolved not in symbols:
            symbols.append(resolved)

    # 2. Static aliases (multi-word company names like "Power India")
    query_lower = query.lower()
    for alias, sym in sorted(COMPANY_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if alias in query_lower and sym not in symbols:
            symbols.append(sym)

    # 3. DB name lookup for multi-word patterns (Title Case)
    #    Filter out phrases starting with common query verbs
    _QUERY_VERBS = {
        "analyze",
        "show",
        "display",
        "list",
        "compare",
        "give",
        "tell",
        "suggest",
        "recommend",
        "explain",
        "check",
        "find",
        "get",
        "what",
        "how",
        "should",
        "does",
        "will",
        "can",
        "review",
        "describe",
    }
    multi_word_patterns = re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", query)
    for phrase in multi_word_patterns:
        # Skip if the phrase starts with a query verb
        first_word = phrase.split()[0].lower()
        if first_word in _QUERY_VERBS:
            # Try the phrase without the verb (e.g. "Analyze Hitachi India" → "Hitachi India")
            stripped = " ".join(phrase.split()[1:])
            if stripped:
                resolved = resolve_symbol(stripped)
                if resolved and resolved not in symbols:
                    symbols.append(resolved)
            continue
        resolved = resolve_symbol(phrase)
        if resolved and resolved not in symbols:
            symbols.append(resolved)

    # 4. ALL-CAPS tokens ≥ 2 chars (e.g. "TCS", "INFY", "POWERINDIA")
    from app.assistant.intent_parser import SYMBOL_STOP_WORDS

    for m in re.findall(r"\b([A-Z][A-Z0-9&-]{1,15})\b", query):
        if m not in SYMBOL_STOP_WORDS and not m.isdigit():
            resolved = resolve_symbol(m)
            if resolved and resolved not in symbols:
                symbols.append(resolved)

    # 5. Title-case single words (e.g. "Reliance", "Infosys")
    for m in re.findall(r"\b([A-Z][a-z]{2,})\b", query):
        if m.upper() not in SYMBOL_STOP_WORDS:
            resolved = resolve_symbol(m)
            db_lookup = _get_db_lookup()
            if resolved and (
                resolved.lower() in db_lookup
                or resolved in COMPANY_ALIASES.values()
                or resolved.upper().endswith(".NS")
            ):
                if resolved not in symbols:
                    symbols.append(resolved)

    # 6. Any single words ≥ 2 chars (case-insensitive) against DB and aliases
    for m in re.findall(r"\b([a-zA-Z0-9&-]{2,})\b", query):
        if m.upper() not in SYMBOL_STOP_WORDS and not m.isdigit():
            resolved = resolve_symbol(m)
            db_lookup = _get_db_lookup()
            if resolved and (
                resolved.lower() in db_lookup
                or resolved in COMPANY_ALIASES.values()
                or resolved.upper().endswith(".NS")
            ):
                if resolved not in symbols:
                    symbols.append(resolved)

    return symbols
