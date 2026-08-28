import json
import logging
import urllib.error
import urllib.request
from typing import Any

# Keep track of fallback routing and functions
logger = logging.getLogger(__name__)

import os
import time

# ── Gemini API Configuration ─────────────────────────────────────────────────
from app.config import settings


def get_gemini_api_key() -> str:
    key = settings.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")
    if key:
        return key
    try:
        import streamlit as st

        if hasattr(st, "secrets"):
            key = st.secrets.get("GEMINI_API_KEY") or st.secrets.get("gemini_api_key", "")
            if key:
                return key
    except Exception:
        pass
    return ""


GEMINI_MODEL = "gemini-3.6-flash"
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/" f"{GEMINI_MODEL}:generateContent"
)

INTENTS_LIST = [
    "Stock Recommendation",
    "Stock Research",
    "Market Overview",
    "Price Movement Analysis",
    "Multi-Stock Review",
    "Portfolio Review",
    "Portfolio Comparison",
    "Hybrid Portfolio Request",
    "Meta Portfolio Request",
    "Risk Diagnostics",
    "Automatic N Explanation",
    "Governance Check",
    "Calibration Explanation",
    "Stability Diagnostic",
    "Sector Ranking",
    "Add Portfolio",
    "Delete Portfolio",
    "Rebalance Portfolio",
]

# Cache Gemini availability to avoid repeated network calls
_gemini_cache = {"available": None, "checked_at": 0}
_GEMINI_CHECK_INTERVAL = 300  # re-check every 5 minutes


def _ensure_model():
    """
    Check if the Gemini API key is configured and reachable.
    Uses a lightweight list-models call with caching.
    Returns True if Gemini is available, False otherwise.
    """
    now = time.time()
    api_key = get_gemini_api_key()
    if not api_key:
        logger.info("[LLM] GEMINI_API_KEY not set — using deterministic fallback")
        _gemini_cache["available"] = False
        _gemini_cache["checked_at"] = now
        return False

    if (
        _gemini_cache["available"] is True
        and (now - _gemini_cache["checked_at"]) < _GEMINI_CHECK_INTERVAL
    ):
        return True

    # Quick health check: list models endpoint
    try:
        check_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}"
            f"?key={api_key}"
        )
        req = urllib.request.Request(check_url)
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            if data.get("name"):
                logger.info(f"[LLM] Gemini API available: model={GEMINI_MODEL}")
                _gemini_cache["available"] = True
                _gemini_cache["checked_at"] = now
                return True
    except Exception as e:
        logger.info(f"[LLM] Gemini API not reachable: {e} — using deterministic fallback")

    _gemini_cache["available"] = False
    _gemini_cache["checked_at"] = now
    return False


def _call_gemini(prompt: str, json_format: bool = False, system_prompt: str = "") -> str:
    """Wrapper to make an HTTP request to the Gemini REST API."""
    if not _ensure_model():
        return ""

    api_key = get_gemini_api_key()

    # Build the request payload
    contents = []
    if system_prompt:
        contents.append({"role": "user", "parts": [{"text": system_prompt}]})
        contents.append(
            {
                "role": "model",
                "parts": [{"text": "Understood. I will follow these instructions precisely."}],
            }
        )

    contents.append({"role": "user", "parts": [{"text": prompt}]})

    payload = {
        "contents": contents,
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 4096,
        },
    }

    if json_format:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    url = f"{GEMINI_URL}?key={api_key}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})

    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode())
            candidates = result.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
            return ""
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.readable() else ""
        logger.warning(f"Gemini API error ({e.code}): {body[:200]}")
        return ""
    except Exception as e:
        logger.warning(f"Gemini processing failed: {e}")
        return ""


def llm_route_query(user_query: str) -> tuple[str, str, str, list[str]]:
    """
    Uses Gemini to classify the intent and extract any stock symbols or portfolio names.
    Returns (intent_name, symbol_string, portfolio_name, symbols_list).
    """
    system_prompt = f"""
    You are an intent routing AI for a financial engine analyzing Indian NSE stocks.
    You must classify the user's query into exactly ONE of the following intents:
    {json.dumps(INTENTS_LIST)}
    
    GUIDELINES:
    1. If the user asks for a general or market-wide list of stocks with NO mention of sectors (e.g. 'Recommend 10 stocks', 'Top 5 performers'), use 'Market Overview' intent.
    2. If the user mentions a specific stock/company:
       - Extract the PRIMARY ticker symbol (e.g. 'Reliance' -> 'RELIANCE.NS', 'Larsen and Toubro' -> 'LT.NS', 'TCS' -> 'TCS.NS').
       - Multi-word company names should be collapsed into their NSE ticker:
         * "Power India" or "ABB Power" or "Hitachi India" -> "POWERINDIA.NS"
         * "Bajaj Finance" -> "BAJFINANCE.NS"
         * "Tata Motors" -> "TATAMOTORS.NS"
         * "HDFC Bank" -> "HDFCBANK.NS"
         * "Coal India" -> "COALINDIA.NS"
         * "Power Grid" -> "POWERGRID.NS"
         * "Asian Paints" -> "ASIANPAINT.NS"
         * "Sun Pharma" -> "SUNPHARMA.NS"
         * "State Bank of India" or "SBI" -> "SBIN.NS"
         * "Hindustan Unilever" or "HUL" -> "HINDUNILVR.NS"
       - If you are unsure of the ticker, provide the Most Likely NSE ticker followed by '.NS'.
       - Put the result in the "symbol" field.
    3. If the user provides MULTIPLE stocks or asks to COMPARE multiple stocks (e.g. 'Compare TCS and INFY', 'Review TCS, INFY, SBIN'), use 'Multi-Stock Review' and put them ALL in "symbols".
    4. If the intent is 'Portfolio Review' and they mention a named portfolio, extract it into "portfolio_name".
    5. If the user asks about a SECTOR (e.g. 'Technology', 'Financials', 'Energy', 'Healthcare'), extract the sector name into the "sector" field.
    6. ONLY use 'Portfolio Comparison' if the user explicitly asks to compare "portfolios" or "strategies" (e.g., 'compare my saved portfolios').
    7. If the user asks for a RANKING OF SECTORS, top sectors, or sector performance comparison (e.g. 'Show me top 10 sectors', 'Which sectors are best?', 'List top sectors and stocks from each'), use 'Sector Ranking' intent. This intent ALWAYS overrides 'Market Overview' if the word 'sector' is the primary grouping or focus.
    8. If the user asks to add or create a portfolio, use 'Add Portfolio' and extract 'portfolio_name' and 'symbols'.
    9. If the user asks to delete a portfolio, use 'Delete Portfolio' and extract 'portfolio_name'.
    10. If the user asks to rebalance a portfolio, use 'Rebalance Portfolio' and extract 'portfolio_name'.
    
    Output strictly valid JSON with keys: "intent", "symbol", "portfolio_name", "symbols".
    "symbols" should be an array of strings.
    """

    prompt = f"User Query: {user_query}\n\nReturn the JSON object."

    response = _call_gemini(prompt, json_format=True, system_prompt=system_prompt)
    if not response:
        # Return the 4-tuple shape expected by callers
        return "", "", "", []

    try:
        data = json.loads(response)
        intent = data.get("intent", "")
        symbol = data.get("symbol", "")
        portfolio_name = data.get("portfolio_name", "")
        symbols = data.get("symbols", [])
        sector = data.get("sector", "")

        # Validation mapping
        if intent not in INTENTS_LIST:
            intent = ""
        # Return 4-tuple: (intent, symbol, portfolio_name, symbols)
        return intent, symbol, portfolio_name, symbols
    except Exception:
        return "", "", "", []


def llm_generate_explanation(intent: str, user_query: str, engine_data: dict[str, Any]) -> str:
    """
    Uses Gemini to generate a human-readable explanation based entirely on structured JSON.
    """
    from datetime import date

    current_date = date.today().isoformat()

    system_prompt = f"""
    You are an elite quantitative financial AI assistant.
    CURRENT DATE: {current_date}

    You will be provided with a user's question, and a JSON payload representing the exact computed metrics from the backend engine.
    
    CRITICAL RULES:
    1. DO NOT invent metrics. Use ONLY the data provided in the JSON. DO NOT use internal knowledge for stock metrics.
    2. DO NOT predict guaranteed returns or offer direct financial advice.
    3. Format the response as a clean, concise markdown report using bullet points.
    4. If explaining "why" a score is high or low, explicitly reference the sub-components found in the JSON data.
    5. Be extremely crisp and professional.
    6. Financial Interpretation: 
       - Debt-to-Equity: 0.1 means 10% (Low). 1.0 means 100%.
       - ROE: Provided as a percentage (e.g. 15.5 means 15.5%).
    7. Analysis Date: If the engine's analysis_date is {current_date} or yesterday, it is CURRENT, not in the future.
    """

    prompt = f"User Query: {user_query}\n\nEngine Data JSON:\n```json\n{json.dumps(engine_data, indent=2)}\n```\n\nGenerate the response:"

    response = _call_gemini(prompt, system_prompt=system_prompt)
    return response.strip()


# ── Backward-compatibility aliases ────────────────────────────────────────────
# Other modules import _call_ollama — redirect to _call_gemini transparently.
_call_ollama = _call_gemini
